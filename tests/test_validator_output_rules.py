"""Validator tests for UVs, per-problem reporting, and alt-location duplicates."""


from tests.tests_functions_library import (
    _cubes_at,
    _ensure_alt_properties,
    bpy,
    load_operators,
    load_package_module,
    test,
)


@test(order=172)
def test_a_mesh_without_uvs_is_reported():
    """A mesh with no UV layer is named, because its texture is projected flat.

    The projection is deliberate -- a surface with something on it beats an
    untextured one -- but it never matches Blender, and the difference only shows
    up in game. A mesh whose whole UV layer is one point is reported too: that
    draws a single texel.
    """
    _ensure_alt_properties()
    operators = load_operators()

    # A primitive cube ships with a UV map, so the unmapped one is built by hand.
    def quad(name):
        """Return a one-quad object with no UV layer at all."""
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                          (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)], [], [(0, 1, 2, 3)])
        mesh.update()
        created = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(created)
        return created

    plain = quad("Plain")
    mapped = quad("Mapped")
    mapped.data.uv_layers.new(name="UVMap")
    layer = mapped.data.uv_layers.active
    for index, entry in enumerate(layer.data):
        entry.uv = (0.25 * (index % 3), 0.5 * (index % 2))
    bpy.context.view_layer.update()

    problems = operators._uv_problems(bpy.context, [plain, mapped])
    text = " ".join(problems)
    assert plain.name in text, problems
    assert mapped.name not in text, problems
    print("    brak UV zgloszony, warstwa UV pominiety")

    # A marker's mesh is a handle, not a model: an Area Switch is a trigger
    # volume and is never drawn, so it needs no mapping.
    placeables = load_package_module("placeables")
    switch = quad("Area Switch")
    _ensure_alt_properties()
    switch[placeables.PLACEABLE_PROP] = placeables.KIND_AREA_SWITCH
    bpy.context.view_layer.update()
    problems = operators._uv_problems(bpy.context, [switch])
    text = " ".join(problems)
    assert switch.name not in text, problems
    print("    znacznik (Area Switch) pominiety")

    # Now collapse the mapping: every corner of every polygon is the same point.
    for entry in layer.data:
        entry.uv = (0.5, 0.5)
    bpy.context.view_layer.update()
    problems = operators._uv_problems(bpy.context, [plain, mapped])
    text = " ".join(problems)
    assert "one texel" in text, problems
    assert mapped.name in text, problems
    print("    zwiniete UV zgloszone")


@test(order=179)
def test_the_validator_reports_each_problem_separately():
    """Validate Level sends one report per problem, not one joined line.

    Blender keeps a history in the Info editor, and a joined message is cut at
    500 characters -- so in a long list the last problems were the ones lost.
    """
    _ensure_alt_properties()
    operators = load_operators()

    first, second = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0)])
    first.scale = (-1.0, 1.0, 1.0)
    second.scale = (-1.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    for obj in (first, second):
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)

    captured = []

    class Stand_in:
        """Stands in for the operator: it only has to be able to report."""

        def report(self, levels, message):
            """Record one report."""
            captured.append((tuple(levels), message))

    # The class is imported by `load_operators` but not registered here, so the
    # operator is driven directly, with a stand-in that collects its reports.
    operators.RIF_OT_validate_level.execute(Stand_in(), bpy.context)

    warnings = [text for levels, text in captured if "WARNING" in levels]
    assert len(warnings) >= 2, captured
    assert all(" | " not in text for text in warnings), warnings
    assert any(first.name in text for text in warnings), warnings
    assert any(second.name in text for text in warnings), warnings
    print(f"    {len(warnings)} ostrzezen, kazde osobno")


@test(order=186)
def test_alt_location_markers_are_not_reported_as_unexported():
    """A marker is read by its parent, so it is not an object the export skipped.

    Same trap the End Point had: missing from the "handled elsewhere" list, every
    level with a marker warned about it.
    """
    import inspect as inspect_module

    operators = load_operators()
    source = inspect_module.getsource(operators._collect_spawns)
    assert "placeables.KIND_ALT_LOCATION" in source, \
        "the Alternate Location marker is not in the handled-elsewhere list"
    print("    marker nie jest zglaszany jako niewyeksportowany")


@test(order=187)
def test_two_markers_in_one_place_are_reported():
    """A duplicate place is a warning, not an error: two outcomes collapse.

    The engine picks an entry by index, so two entries at one spot make the roll
    land in the same place twice and the list looks longer than it behaves.
    Retail has 11 such pairs across its 399 chunks -- the level still loads -- so
    the validator warns instead of refusing.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    operators = load_operators()
    owner = _cubes_at([(0.0, 0.0, 0.0)])[0]
    owner.rif_object_type = "SIMPLE_OBJECT"

    for name, offset in (("Alt 1", (3.0, 0.0, 0.0)),
                         ("Alt 2", (3.0, 0.0, 0.0)),
                         ("Alt 3", (9.0, 0.0, 0.0))):
        marker = bpy.data.objects.new(name, None)
        marker[placeables.PLACEABLE_PROP] = placeables.KIND_ALT_LOCATION
        bpy.context.collection.objects.link(marker)
        marker.parent = owner
        marker.matrix_parent_inverse.identity()
        marker.location = offset
    bpy.context.view_layer.update()

    problems = operators._alt_location_problems(bpy.context, [owner])
    duplicates = [text for text in problems if "same place" in text]
    assert len(duplicates) == 1, problems
    assert "'Alt 1'" in duplicates[0] and "'Alt 2'" in duplicates[0], duplicates[0]
    print("    duplikat zgloszony:", duplicates[0][:60])

    # Moving one of them apart clears the warning.
    bpy.data.objects["Alt 2"].location = (3.0, 0.0, 4.0)
    bpy.context.view_layer.update()
    problems = operators._alt_location_problems(bpy.context, [owner])
    assert not [text for text in problems if "same place" in text], problems
    print("    po rozsunieciu: brak ostrzezenia")
