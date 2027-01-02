"""Validator tests for module structure, pivots, starts, links, and scale."""


from tests.tests_functions_library import (
    _ReportRecorder,
    _cubes_at,
    _ensure_alt_properties,
    _ensure_link_properties,
    _ensure_module_stub_properties,
    _make_cube,
    _new_cube_mesh,
    _new_quad_mesh,
    _set_placeable,
    bpy,
    load_operators,
    load_validator,
    load_validator_module,
    load_package_module,
    test,
)


@test(order=8)
def test_a_module_whose_origin_is_not_at_zero_is_reported():
    """A module's origin has to be the world origin, or the export can change.

    Millimetre rounding is relative to the object origin, so moving a module's
    pivot relocates its vertices by up to a millimetre in the file -- enough to
    flip the quad planarity threshold and the auto-link box test. Doors keep
    their own origin because the leaf pivots on it.
    """
    _ensure_alt_properties()
    objects = load_validator_module("checks.objects")

    if not hasattr(bpy.types.Object, "rif_module_door"):
        bpy.types.Object.rif_module_door = bpy.props.BoolProperty(default=False)

    at_zero, away, door = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (8.0, 0.0, 0.0)])
    door.rif_module_door = True
    bpy.context.view_layer.update()

    problems = objects._origin_problems(bpy.context, [at_zero, away, door])
    text = " ".join(problems)
    assert away.name in text, problems
    assert at_zero.name not in text, problems
    assert door.name not in text, problems
    print("    modul z originem poza zerem zgloszony; zero i drzwi pomijane")


@test(order=9)
def test_a_door_morph_target_is_not_warned_about_its_pivot():
    """The mesh child the builder uses as SHPMORPH keeps its own pivot."""
    _ensure_alt_properties()
    objects = load_validator_module("checks.objects")
    if not hasattr(bpy.types.Object, "rif_module_door"):
        bpy.types.Object.rif_module_door = bpy.props.BoolProperty(default=False)

    _zero, _away, door, leaf = _cubes_at(
        [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (8.0, 0.0, 0.0), (12.0, 0.0, 0.0)])
    door.rif_module_door = True
    leaf.parent = door
    bpy.context.view_layer.update()
    assert leaf.matrix_world.translation.length > 1e-6

    problems = objects._origin_problems(bpy.context, [door, leaf])
    text = " ".join(problems)
    assert leaf.name not in text, problems


@test(order=90)
def test_missing_player_start_is_reported():
    """A level with no way in must be reported, not exported in silence.

    The old "Safe Spawn" toggle placed the start automatically and said nothing,
    so a level whose geometry it mis-measured looked fine until it was played.
    """
    operators = load_operators()
    recorder = _ReportRecorder()

    # No start and no multiplayer spawn: this is the case worth warning about.
    operators._report_player_start(recorder, None, [])
    assert recorder.warnings(), "a level with no way in must warn"
    message = recorder.warnings()[0]
    assert "world origin" in message, message

    # A start exists: nothing to say.
    recorder = _ReportRecorder()
    operators._report_player_start(recorder, (0.0, 0.0, 0.0), [])
    assert not recorder.reports, recorder.reports

    # Multiplayer spawns are a legitimate way in, so this is information only.
    # The spec carries the marker kind, which is what `_collect_spawns` puts
    # there; the flags alone were a second source of truth that drifted.
    placeables = load_package_module("placeables")
    recorder = _ReportRecorder()
    operators._report_player_start(
        recorder, None,
        [{"kind": placeables.KIND_PLAYER_START_MP, "flags": 0x48002801}])
    assert not recorder.warnings(), \
        "multiplayer spawns must not be reported as a problem"
    assert recorder.reports, "it should still be mentioned"


@test(order=94)
def test_visibility_link_to_a_missing_module_is_reported():
    """A Links entry naming a module that is gone is an error, not a silent drop.

    `_visibility_links` keeps only names that still match an exported module
    (`operators.py:2838`), so a renamed or deleted module costs the author a room that
    never draws from its neighbour. The validator has to be the thing that says so.
    """
    first, second = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    second.rif_ai_master = ""   # no cluster: this test is about visibility
    _ensure_link_properties()
    operators = load_operators()
    modules = load_validator_module("checks.modules")
    link = first.rif_module_links.add()
    link.target_name = second.name
    link = first.rif_module_links.add()
    link.target_name = "Room_That_Was_Deleted"

    objs = operators._gather_meshes(bpy.context, False)
    hierarchy = operators._build_hierarchy(objs, "OUTLINER")
    problems = modules._visibility_link_problems(bpy.context, objs, hierarchy)
    assert any("Room_That_Was_Deleted" in problem for problem in problems), problems
    # The link that does resolve must not be reported, and neither must the module on
    # the far side of it: `_visibility_links` makes the pair symmetric.
    assert not any(second.name in problem for problem in problems), problems
    print(f"    zgloszono {len(problems)} problem(ow), m.in. martwy link")


@test(order=152)
def test_validator_reports_a_single_module_level():
    """One module matters only when something has to spawn in it.

    The engine will not create an NPC while the generator's module is visible,
    and with a single module everything is always visible -- so the caveat is
    real, but only when the scene holds a generator. A lone module is otherwise
    a level the engine loads and draws, so warning on it said "this is wrong"
    about a block-out that is merely unfinished.
    """
    modules = load_validator_module("checks.modules")
    _make_cube("Only")

    problems = modules._module_layout_problems(
        bpy.context, list(bpy.context.scene.objects), None)
    assert not problems, f"a lone module with no generator: {problems}"
    print("    sam modul, bez generatora: brak ostrzezen")


@test(order=153)
def test_validator_reports_single_module_with_a_generator():
    """The spawn caveat appears once a generator exists to be blocked."""
    modules = load_validator_module("checks.modules")
    _make_cube("Only")
    # The marker is what `_has_generators` looks for; setting it directly keeps
    # the test about the validator rather than about a menu entry's name.
    placeables = load_package_module("placeables")
    _set_placeable(bpy.data.objects["Only"], placeables.KIND_NPC, placeables,
                   with_settings=False)

    problems = modules._module_layout_problems(
        bpy.context, list(bpy.context.scene.objects), None)
    assert problems, "a one-module level with a generator must be reported"
    assert "one module" in problems[0].lower(), problems[0]
    print(f"    walidator: {problems[0][:90]}")


@test(order=178)
def test_a_simple_object_is_not_asked_for_links():
    """Linking is a module rule; a placed object has no visibility list at all.

    The link validators ran over every mesh, so a Simple Object with no Links
    list was told it "is drawn only while the player stands inside it" -- a rule
    that means nothing for an object that has no MODULEDT.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    modules = load_validator_module("checks.modules")

    module, _spare = _cubes_at([(0.0, 0.0, 0.0), (8.0, 0.0, 0.0)])
    simple = bpy.data.objects.new("Simple", _new_cube_mesh("SimpleMesh"))
    bpy.context.collection.objects.link(simple)
    simple.rif_object_type = placeables.OBJECT_TYPE_SIMPLE
    bpy.context.view_layer.update()

    hierarchy = {}
    problems = modules._visibility_link_problems(
        bpy.context, [module, simple], hierarchy)
    complaints = [text for text in problems if "Simple" in text]
    assert not complaints, complaints

    # The module itself is still expected to be linked, so the rule is alive.
    assert any(module.name in text for text in problems), problems
    print("    Simple Object pominiety, modul nadal sprawdzany")


@test(order=180)
def test_a_negative_scale_is_reported_before_the_export():
    """A mirrored object is reported, because nothing in the file can fix it.

    The winding has to stay as Blender has it or the renderer culls the faces
    from the wrong side, and the stored normal is the engine's collision plane --
    a mirrored mesh cannot satisfy both. The author is asked to apply the scale
    instead, and the object's panel says so as soon as it is selected.
    """
    _ensure_alt_properties()
    objects = load_validator_module("checks.objects")

    first, second = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0)])
    first.scale = (-1.0, 1.0, 1.0)
    # Two flipped axes make a rotation, not a mirror, so this one stays quiet.
    second.scale = (-1.0, -1.0, 1.0)
    bpy.context.view_layer.update()

    problems = objects._negative_scale_problems(bpy.context, [first, second])
    assert len(problems) == 1, problems
    assert repr(first.name) in problems[0], problems[0]
    assert "-1.00" in problems[0], problems[0]
    print("    zgloszony 1 z 2 (dwie ujemne osie to obrot)")


@test(order=207)
def test_validator_registry_lists_every_rule():
    """Every executable problem rule is registered exactly once.

    The two internal helpers (`_duplicate_location_problems`,
    `_scene_materials`) are deliberately not registry entries.
    """
    orchestrator = load_validator_module("orchestrator")
    checks = orchestrator.CHECKS
    names = [check.name for check in checks]
    assert len(names) == len(set(names)), names

    expected_rules = {
        "_module_layout_problems",
        "_visibility_link_problems",
        "_ai_cluster_problems",
        "_waypoint_layout_problems",
        "_path_layout_problems",
        "_door_layout_problems",
        "_origin_problems",
        "_negative_scale_problems",
        "_uv_problems",
        "_texture_anim_problems",
        "_integrity_problems",
        "_fan_problems",
        "_track_destruct_problems",
        "_alt_location_problems",
        "_sound_layout_problems",
        "_fragment_sound_problems",
        "_track_sound_problems",
        "_virtual_switch_problems",
        "_mission_objective_problems",
        "_message_trigger_problems",
        "_film_number_problems",
        "_fmv_case_problems",
        "_fmv_screen_problems",
        "_budget_layout_problems",
    }
    registered_rules = {name for name in names if name.startswith("_")}
    assert registered_rules == expected_rules, registered_rules ^ expected_rules
    assert {"player_start", "skipped_objects", "world"} <= set(names)
    assert "_duplicate_location_problems" not in names
    assert "_scene_materials" not in names
    print(f"    rejestr: {len(checks)} wpisów, wszystkie reguły obecne")


@test(order=208)
def test_layout_registry_matches_export_warnings():
    """The layout subset is wired to the same messages as export warnings."""
    operators = load_operators()
    orchestrator = load_validator_module("orchestrator")
    checks = orchestrator.CHECKS
    layout_names = {check.name for check in checks if check.in_layout}
    validate_names = {check.name for check in checks if check.in_validate}
    assert layout_names == {
        "_module_layout_problems",
        "_sound_layout_problems",
        "_waypoint_layout_problems",
        "_path_layout_problems",
        "_budget_layout_problems",
        "_door_layout_problems",
    }, layout_names
    assert "_door_layout_problems" in validate_names
    assert {"player_start", "skipped_objects", "world"} <= validate_names

    _ensure_module_stub_properties()
    door = _make_cube("Door")
    door.rif_module_door = True
    bpy.context.view_layer.update()
    recorder = _ReportRecorder()
    operators._report_layout(recorder, bpy.context, [door], None, {})
    export_warnings = recorder.warnings()
    new_issues = orchestrator.collect_layout_issues(
        bpy.context, [door], None, {})
    assert new_issues == export_warnings, (new_issues, export_warnings)
    assert any("no child mesh" in text for text in new_issues), new_issues
    print("    rejestr layout zgodny z eksportem; drzwi także w Validate")


@test(order=209)
def test_a_door_module_without_a_child_mesh_is_reported():
    """A door ticked on the module with no leaf never moves."""
    doors = load_validator_module("checks.doors")
    _ensure_module_stub_properties()
    door = _make_cube("Door")
    door.rif_module_door = True
    bpy.context.view_layer.update()

    problems = doors._door_layout_problems(bpy.context)
    assert len(problems) == 1, problems
    assert "Door 'Door' has no child mesh" in problems[0], problems[0]
    assert "SHPMORPH" in problems[0], problems[0]
    print("    brak dziecka: zgłoszony problem SHPMORPH")


@test(order=210)
def test_a_door_leaf_without_faces_is_reported():
    """A leaf with vertices but no polygons would write an empty sub-shape."""
    doors = load_validator_module("checks.doors")
    _ensure_module_stub_properties()
    module, leaf = _cubes_at([(0.0, 0.0, 0.0), (0.0, 0.0, 2.0)])
    leaf_mesh = bpy.data.meshes.new("LeafWithoutFaces")
    leaf_mesh.from_pydata(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0),
         (0.0, 0.0, 1.0), (1.0, 0.0, 1.0), (1.0, 1.0, 1.0), (0.0, 1.0, 1.0)],
        [], [])
    leaf_mesh.update()
    leaf.data = leaf_mesh
    leaf.parent = module
    module.name = "DoorModule"
    module.rif_module_door = True
    bpy.context.view_layer.update()

    problems = doors._door_layout_problems(bpy.context)
    assert len(problems) == 1, problems
    assert "has no faces" in problems[0], problems[0]
    assert "DoorModule" in problems[0], problems[0]
    print("    liść bez ścian: zgłoszony problem pustej sub-shape")


@test(order=211)
def test_a_door_leaf_with_a_different_vertex_count_is_reported():
    """The engine blends the shapes vertex for vertex, so counts must match."""
    doors = load_validator_module("checks.doors")
    _ensure_module_stub_properties()
    module = _make_cube("DoorModule")
    leaf = bpy.data.objects.new("DoorLeaf", _new_quad_mesh("DoorLeafMesh"))
    bpy.context.collection.objects.link(leaf)
    leaf.parent = module
    module.rif_module_door = True
    bpy.context.view_layer.update()

    problems = doors._door_layout_problems(bpy.context)
    assert len(problems) == 1, problems
    assert "4 vertices but the module has 8" in problems[0], problems[0]
    assert "no morph is written" in problems[0], problems[0]
    print("    niezgodna liczba wierzchołków: 4 vs 8")


@test(order=212)
def test_a_door_flag_on_the_leaf_instead_of_the_module_is_reported():
    """A tick on the child names the mistake rather than claiming no child."""
    doors = load_validator_module("checks.doors")
    _ensure_module_stub_properties()
    parent, child = _cubes_at([(0.0, 0.0, 0.0), (0.0, 0.0, 2.0)])
    child.parent = parent
    child.rif_module_door = True
    bpy.context.view_layer.update()

    problems = doors._door_layout_problems(bpy.context)
    assert len(problems) == 1, problems
    assert "is ticked as a door but is a child of" in problems[0], problems[0]
    assert "Cube0" in problems[0], problems[0]
    print("    flaga na liściu: wskazana właściwa przyczyna")


@test(order=213)
def test_validate_level_reports_a_bad_door():
    """Validate Level reaches the door rule, not only export warnings."""
    _ensure_module_stub_properties()
    operators = load_operators()
    door = _make_cube("Door")
    door.rif_module_door = True
    bpy.context.view_layer.update()

    recorder = _ReportRecorder()
    result = operators.RIF_OT_validate_level.execute(recorder, bpy.context)
    assert result == {"FINISHED"}, result
    warnings = recorder.warnings()
    assert any(
        "no child mesh" in text and "SHPMORPH" in text for text in warnings
    ), warnings
    print("    Validate Level zgłasza drzwi bez dziecka")


@test(order=214)
def test_validator_tests_do_not_use_operator_rule_aliases():
    """Validator tests import from the package, not operator re-exports."""
    import ast
    from pathlib import Path

    validator = load_validator()
    assert "RIF_OT_validate_level" not in validator.__all__
    assert not hasattr(validator, "RIF_OT_validate_level")
    aliases = {name for name in validator.__all__ if name.startswith("_")}
    aliases.update({
        "_is_module",
        "_module_meshes",
        "_world_box",
    })
    tests_dir = Path(__file__).resolve().parent
    offenders = []
    for path in sorted(tests_dir.glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Attribute):
                continue
            owner = node.value
            if (isinstance(owner, ast.Name) and owner.id == "operators"
                    and node.attr in aliases):
                offenders.append(f"{path.name}:{node.lineno}: {node.attr}")
    assert not offenders, offenders
    print("    testy reguł importują pakiet; brak aliasów z operators.py")


@test(order=215)
def test_validator_operator_is_a_thin_ui_adapter():
    """The Blender command lives in operators; rules stay in the validator."""
    operators = load_operators()
    validator = load_validator()
    assert operators.RIF_OT_validate_level.__module__ == operators.__name__
    assert not hasattr(validator, "RIF_OT_validate_level")
    rules = {name for name in validator.__all__ if name.startswith("_")}
    leaked = sorted(name for name in rules if hasattr(operators, name))
    assert not leaked, leaked
    print("    operator Validate w operators.py; reguły poza operators.py")
