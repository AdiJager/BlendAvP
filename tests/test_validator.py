"""Validator rules, reporting, and scene-scope tests."""


from tests.tests_functions_library import (
    _ReportRecorder,
    _clear_scene,
    _cubes_at,
    _ensure_alt_properties,
    _ensure_link_properties,
    _ensure_surface_properties,
    _make_cube,
    _new_cube_mesh,
    _register_test_classes,
    _unregister_test_classes,
    bpy,
    load_operators,
    load_package_module,
    struct,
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
    operators = load_operators()

    if not hasattr(bpy.types.Object, "rif_module_door"):
        bpy.types.Object.rif_module_door = bpy.props.BoolProperty(default=False)

    at_zero, away, door = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (8.0, 0.0, 0.0)])
    door.rif_module_door = True
    bpy.context.view_layer.update()

    problems = operators._origin_problems(bpy.context, [at_zero, away, door])
    text = " ".join(problems)
    assert away.name in text, problems
    assert at_zero.name not in text, problems
    assert door.name not in text, problems
    print("    modul z originem poza zerem zgloszony; zero i drzwi pomijane")


@test(order=9)
def test_a_door_morph_target_is_not_warned_about_its_pivot():
    """The mesh child the builder uses as SHPMORPH keeps its own pivot."""
    _ensure_alt_properties()
    operators = load_operators()
    if not hasattr(bpy.types.Object, "rif_module_door"):
        bpy.types.Object.rif_module_door = bpy.props.BoolProperty(default=False)

    _zero, _away, door, leaf = _cubes_at(
        [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (8.0, 0.0, 0.0), (12.0, 0.0, 0.0)])
    door.rif_module_door = True
    leaf.parent = door
    bpy.context.view_layer.update()
    assert leaf.matrix_world.translation.length > 1e-6

    problems = operators._origin_problems(bpy.context, [door, leaf])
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
    link = first.rif_module_links.add()
    link.target_name = second.name
    link = first.rif_module_links.add()
    link.target_name = "Room_That_Was_Deleted"

    objs = operators._gather_meshes(bpy.context, False)
    hierarchy = operators._build_hierarchy(objs, "OUTLINER")
    problems = operators._visibility_link_problems(bpy.context, objs, hierarchy)
    assert any("Room_That_Was_Deleted" in problem for problem in problems), problems
    # The link that does resolve must not be reported, and neither must the module on
    # the far side of it: `_visibility_links` makes the pair symmetric.
    assert not any(second.name in problem for problem in problems), problems
    print(f"    zgloszono {len(problems)} problem(ow), m.in. martwy link")


@test(order=117)
def test_virtual_switch_rules_are_reported():
    """Starts On in Wait mode can never fire, and a lever that is also a switch is doubled.

    A volume sends only `I_request_on` (`bh_binsw.c:327`) and a switch that starts on
    ignores it (`:547-548`), so the first combination is a dead trigger. The second writes
    strategy 52 on the object and strategy 68 again as a VIOBJECT of its own.
    """
    _ensure_surface_properties()
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        dead, doubled = _cubes_at([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
        dead.name = "DeadVolume"
        doubled.name = "DoubledSwitch"
        for obj, kind in ((dead, placeables.KIND_AREA_SWITCH),
                          (doubled, placeables.KIND_MULTI_SWITCH)):
            obj[placeables.PLACEABLE_PROP] = kind
            obj.rif_placeable.kind = kind
        dead.rif_placeable.switch_mode = "1"
        dead.rif_placeable.switch_rest_on = True
        doubled.rif_placed_switch = True

        operators = load_operators()
        problems = operators._virtual_switch_problems(bpy.context, [dead, doubled])
        text = " | ".join(problems)
        assert "starts on while in Wait mode" in text, text
        assert "exported twice" in text, text

        # Turning the rest state off clears the first one.
        dead.rif_placeable.switch_rest_on = False
        rest = operators._virtual_switch_problems(bpy.context, [dead])
        assert not rest, rest
        print("    dwie reguly: Wait + Starts On, oraz dwoja strategia")
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)


@test(order=152)
def test_validator_reports_a_single_module_level():
    """One module matters only when something has to spawn in it.

    The engine will not create an NPC while the generator's module is visible,
    and with a single module everything is always visible -- so the caveat is
    real, but only when the scene holds a generator. A lone module is otherwise
    a level the engine loads and draws, so warning on it said "this is wrong"
    about a block-out that is merely unfinished.
    """
    operators = load_operators()
    _make_cube("Only")

    problems = operators._module_layout_problems(
        bpy.context, list(bpy.context.scene.objects), None)
    assert not problems, f"a lone module with no generator: {problems}"
    print("    sam modul, bez generatora: brak ostrzezen")


@test(order=153)
def test_validator_reports_single_module_with_a_generator():
    """The spawn caveat appears once a generator exists to be blocked."""
    operators = load_operators()
    _make_cube("Only")
    # The marker is what `_has_generators` looks for; setting it directly keeps
    # the test about the validator rather than about a menu entry's name.
    placeables = load_package_module("placeables")
    bpy.data.objects["Only"][placeables.PLACEABLE_PROP] = placeables.KIND_NPC

    problems = operators._module_layout_problems(
        bpy.context, list(bpy.context.scene.objects), None)
    assert problems, "a one-module level with a generator must be reported"
    assert "one module" in problems[0].lower(), problems[0]
    print(f"    walidator: {problems[0][:90]}")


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


@test(order=178)
def test_a_simple_object_is_not_asked_for_links():
    """Linking is a module rule; a placed object has no visibility list at all.

    The link validators ran over every mesh, so a Simple Object with no Links
    list was told it "is drawn only while the player stands inside it" -- a rule
    that means nothing for an object that has no MODULEDT.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    operators = load_operators()

    module, _spare = _cubes_at([(0.0, 0.0, 0.0), (8.0, 0.0, 0.0)])
    simple = bpy.data.objects.new("Simple", _new_cube_mesh("SimpleMesh"))
    bpy.context.collection.objects.link(simple)
    simple.rif_object_type = placeables.OBJECT_TYPE_SIMPLE
    bpy.context.view_layer.update()

    hierarchy = {}
    problems = operators._visibility_link_problems(
        bpy.context, [module, simple], hierarchy)
    complaints = [text for text in problems if "Simple" in text]
    assert not complaints, complaints

    # The module itself is still expected to be linked, so the rule is alive.
    assert any(module.name in text for text in problems), problems
    print("    Simple Object pominiety, modul nadal sprawdzany")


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


@test(order=180)
def test_a_negative_scale_is_reported_before_the_export():
    """A mirrored object is reported, because nothing in the file can fix it.

    The winding has to stay as Blender has it or the renderer culls the faces
    from the wrong side, and the stored normal is the engine's collision plane --
    a mirrored mesh cannot satisfy both. The author is asked to apply the scale
    instead, and the object's panel says so as soon as it is selected.
    """
    _ensure_alt_properties()
    operators = load_operators()

    first, second = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0)])
    first.scale = (-1.0, 1.0, 1.0)
    # Two flipped axes make a rotation, not a mirror, so this one stays quiet.
    second.scale = (-1.0, -1.0, 1.0)
    bpy.context.view_layer.update()

    problems = operators._negative_scale_problems(bpy.context, [first, second])
    assert len(problems) == 1, problems
    assert repr(first.name) in problems[0], problems[0]
    assert "-1.00" in problems[0], problems[0]
    print("    zgloszony 1 z 2 (dwie ujemne osie to obrot)")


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


@test(order=197)
def test_fmv_case_check_only_looks_at_the_open_scene():
    """The FMV case check inspects the open scene's materials only.

    A .blend carries the texture gallery and the shape gallery as scenes of
    their own, using the unpacked library materials whose paths spell `fmvs`
    in lower case. Those screens are not part of the level, so the validator
    must not report them; a flagged material the open scene does use is still
    reported.
    """
    from rif.texture_library import RIM_PATH_PROP

    operators = load_operators()
    _clear_scene()

    open_material = bpy.data.materials.new("OpenFmv")
    open_material[RIM_PATH_PROP] = "graphics\\fmvs\\open.RIM"
    open_mesh = bpy.data.meshes.new("OpenFmvMesh")
    open_object = bpy.data.objects.new("OpenFmvObject", open_mesh)
    bpy.context.scene.collection.objects.link(open_object)
    open_mesh.materials.append(open_material)

    other_scene = bpy.data.scenes.new("FmvOtherScene")
    other_material = bpy.data.materials.new("OtherFmv")
    other_material[RIM_PATH_PROP] = "graphics\\fmvs\\other.RIM"
    other_mesh = bpy.data.meshes.new("OtherFmvMesh")
    other_object = bpy.data.objects.new("OtherFmvObject", other_mesh)
    other_scene.collection.objects.link(other_object)
    other_mesh.materials.append(other_material)
    bpy.context.view_layer.update()
    try:
        problems = operators._fmv_case_problems(bpy.context)
        text = " ".join(problems)
        assert "open.RIM" in text, problems
        assert "other.RIM" not in text, problems
        assert len(problems) == 1, problems
    finally:
        bpy.data.scenes.remove(other_scene)
        bpy.data.objects.remove(other_object, do_unlink=True)
        bpy.data.objects.remove(open_object, do_unlink=True)
        for material in (open_material, other_material):
            bpy.data.materials.remove(material)
        for mesh in (open_mesh, other_mesh):
            bpy.data.meshes.remove(mesh)
    print("    FMV: tylko materialy z otwartej sceny")


@test(order=198)
def test_message_and_switch_checks_only_look_at_the_open_scene():
    """Film numbers and virtual switches are judged on the open scene alone.

    A .blend also holds the texture gallery and the shape gallery as scenes of
    their own, with messages and switches that are not the level. Those must
    not be reported while another scene is open.
    """
    placeables = load_package_module("placeables")
    operators = load_operators()
    registered = _register_test_classes(
        placeables.RIF_SwitchTarget, placeables.RIF_PlaceableSettings)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(
        type=placeables.RIF_PlaceableSettings)
    import importlib

    # The validator's `from . import placeables` is the package copy, a
    # different module object from the top-level one loaded above.
    package_placeables = importlib.import_module(
        operators.__package__ + ".placeables")
    saved_films = list(package_placeables.FILM_NUMBERS)
    package_placeables.FILM_NUMBERS[:] = [1, 2]
    _clear_scene()
    scene = bpy.context.scene
    other_scene = bpy.data.scenes.new("ScopeOther")

    def placeable(name, kind, parent_scene):
        """Create one empty of `kind` in `parent_scene` and return it."""
        obj = bpy.data.objects.new(name, None)
        parent_scene.collection.objects.link(obj)
        obj[placeables.PLACEABLE_PROP] = kind
        obj.rif_placeable.kind = kind
        return obj

    try:
        level_message = placeable("LevelMessage", placeables.KIND_MESSAGE, scene)
        level_message.rif_placeable.film = 7
        other_message = placeable("OtherMessage", placeables.KIND_MESSAGE,
                                  other_scene)
        other_message.rif_placeable.film = 9

        level_switch = placeable("LevelSwitch", placeables.KIND_AREA_SWITCH, scene)
        level_switch.rif_placeable.switch_mode = "1"
        level_switch.rif_placeable.switch_rest_on = True
        other_switch = placeable("OtherSwitch", placeables.KIND_AREA_SWITCH,
                                 other_scene)
        other_switch.rif_placeable.switch_mode = "1"
        other_switch.rif_placeable.switch_rest_on = True

        problems = operators._film_number_problems(bpy.context)
        text = " ".join(problems)
        assert "LevelMessage" in text and "film 7" in text, problems
        assert "OtherMessage" not in text, problems

        switches = operators._virtual_switch_problems(bpy.context)
        text = " ".join(switches)
        assert "LevelSwitch" in text, switches
        assert "OtherSwitch" not in text, switches
    finally:
        package_placeables.FILM_NUMBERS[:] = saved_films
        for obj in list(scene.objects):
            if obj.name in ("LevelMessage", "LevelSwitch"):
                bpy.data.objects.remove(obj, do_unlink=True)
        for obj in list(other_scene.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.scenes.remove(other_scene)
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)
    print("    film i virtual switch: tylko otwarta scena")


@test(order=199)
def test_message_text_only_does_not_need_a_film():
    """A message with Film Number None may use any text number.

    The engine still calls the film starter with the text number, but it returns
    at once when FMVs/message<N>.smk is missing (smacker.c:273-281) and the line
    prints. Validate Level must not treat that text-only message as a missing
    film. It does report a chosen Film Number whose file is missing, and a text
    number that also has a film (one field carries both, so the film would play
    with the line).
    """
    import importlib

    placeables = load_package_module("placeables")
    operators = load_operators()
    registered = _register_test_classes(
        placeables.RIF_SwitchTarget, placeables.RIF_PlaceableSettings)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(
        type=placeables.RIF_PlaceableSettings)
    package_placeables = importlib.import_module(
        operators.__package__ + ".placeables")
    saved_films = list(package_placeables.FILM_NUMBERS)
    package_placeables.FILM_NUMBERS[:] = [25, 100]
    try:
        _clear_scene()
        message = bpy.data.objects.new("TextOnly", None)
        bpy.context.collection.objects.link(message)
        message[placeables.PLACEABLE_PROP] = placeables.KIND_MESSAGE
        message.rif_placeable.kind = placeables.KIND_MESSAGE
        message.rif_placeable.film = 0
        message.rif_placeable.message_string = 48
        assert not operators._film_number_problems(bpy.context), \
            "a text-only message must not be checked against the film list"

        message.rif_placeable.film = 999
        problems = operators._film_number_problems(bpy.context)
        assert problems and "film 999" in problems[0], problems

        message.rif_placeable.film = 0
        message.rif_placeable.message_string = 25   # this number also has a film
        problems = operators._film_number_problems(bpy.context)
        assert problems and "Film Number None" in problems[0], problems
        print("    text-only bez filmu: brak warningu; numer tekstu z filmem ostrzega")
    finally:
        package_placeables.FILM_NUMBERS[:] = saved_films
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)


@test(order=200)
def test_message_text_preview_uses_the_language_table():
    """The Message panel's preview is entry n of the game's language.txt.

    The catalogue is the cached one the film names already use, keyed by number
    (1-based, the same number message_string holds).  No game directory means
    no preview, and an unknown number shows nothing rather than raising.
    """
    placeables = load_package_module("placeables")
    assert placeables._message_text("", 48) is None
    saved = placeables._scan_film_names
    try:
        placeables._scan_film_names = lambda game_directory: {
            48: "Genshd1 - COM: You made it marine, let's get this APC prepped and moving."}
        assert placeables._message_text("game", 48) == \
            "Genshd1 - COM: You made it marine, let's get this APC prepped and moving."
        assert placeables._message_text("game", 49) is None
    finally:
        placeables._scan_film_names = saved
    print("    podglad Message: wpis numeru z language.txt, cache")


@test(order=201)
def test_link_switch_links_come_from_the_switches_that_target_it():
    """A Link Switch's linked switches are the switches whose target it is.

    Retail wires the gate the other way round: each condition switch sends its
    target at the Link Switch, and the 61 record's LinkedSwitches is exactly
    that set (all 121 retail gates agree, with no gate waiting for a switch that
    never targets it). The list is derived from the scene, so a rename keeps
    the link; only Area, Multi and Link Switches and Levers count, and the
    request code on the row is ignored. Multi and Area switches carry no links.
    """
    import struct

    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    if not hasattr(bpy.types.Object, "rif_switch_target"):
        bpy.types.Object.rif_switch_target = bpy.props.PointerProperty(
            type=bpy.types.Object)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        gate, gate2, sensor, multi, lever, lamp = _cubes_at([
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0),
            (3.0, 0.0, 0.0), (4.0, 0.0, 0.0), (5.0, 0.0, 0.0)])
        for obj, name in zip((gate, gate2, sensor, multi, lever, lamp),
                             ("Gate", "Gate2", "Sensor", "Multi", "Lever",
                              "Lamp")):
            obj.name = name
        for obj, kind in ((gate, placeables.KIND_LINK_SWITCH),
                          (gate2, placeables.KIND_LINK_SWITCH),
                          (sensor, placeables.KIND_AREA_SWITCH),
                          (multi, placeables.KIND_MULTI_SWITCH)):
            obj[placeables.PLACEABLE_PROP] = kind
            obj.rif_placeable.kind = kind
        lever.rif_placed_switch = True
        lever.rif_switch_target = gate
        gate.rif_placeable.switch_targets.add().target_name = "Lamp"
        gate.rif_placeable.switch_targets[0].target_request = "3"
        gate.rif_placeable.switch_targets.add().target_name = "Sensor"
        # An "off" request code still makes the switch a condition.
        sensor.rif_placeable.switch_targets.add().target_name = "Gate"
        sensor.rif_placeable.switch_targets[0].target_request = "0"
        multi.rif_placeable.switch_targets.add().target_name = "Gate"
        gate2.rif_placeable.switch_targets.add().target_name = "Gate"

        operators = load_operators()
        trigger = load_package_module("rif.chunks.trigger")
        objs = operators._gather_meshes(bpy.context, False)
        names = [other.name for other, _kind in
                 placeables.switch_contributors(gate, bpy.context)]
        assert names == ["Gate2", "Lever", "Multi", "Sensor"], names
        switches, problems = operators._collect_link_switches(
            bpy.context, objs, "Bugout")
        collected = next(spec for spec in switches if spec.name == "Gate")
        assert any("row 2" in text for text in problems), problems
        assert collected.links == [
            trigger.virtual_object_id("Gate2"),
            trigger.object_id("Bugout", "Lever"),
            trigger.virtual_object_id("Multi"),
            trigger.virtual_object_id("Sensor"),
        ], collected.links
        assert collected.target.request == 3, collected.target.request
        assert collected.target.target_id == trigger.object_id("Bugout", "Lamp")
        payload = collected.chunk().children[1].payload()
        assert len(payload) == 52 + 8 * 4, len(payload)   # 84 with four links
        assert payload[36:44] == collected.target.target_id
        assert struct.unpack_from("<i", payload, 44)[0] == 3
        assert struct.unpack_from("<i", payload, 48)[0] == 4
        assert payload[52:60] == collected.links[0]

        # Renaming a condition switch keeps it in the list (the id follows).
        sensor.name = "Sensor2"
        switches, _p = operators._collect_link_switches(
            bpy.context, objs, "Bugout")
        renamed = next(spec for spec in switches if spec.name == "Gate")
        assert renamed.links[-1] == trigger.virtual_object_id("Sensor2"), \
            renamed.links

        # Multi and Area switches write NumLinks = 0.
        area_switches, _p = operators._collect_area_switches(
            bpy.context, objs, "Bugout")
        multi_switches, _p = operators._collect_multi_switches(
            bpy.context, objs, "Bugout")
        for spec in list(area_switches) + list(multi_switches):
            body = spec.chunk().children[1].payload()
            count = struct.unpack_from("<i", body, 36)[0]
            assert struct.unpack_from("<i", body, 40 + 12 * count)[0] == 0, \
                spec.name
            assert not hasattr(spec, "links"), spec.name

        # A gate whose target is itself is reported, and so is the extra row.
        gate.rif_placeable.switch_targets[0].target_name = "Gate"
        text = " ".join(operators._virtual_switch_problems(bpy.context))
        assert "sends its target to itself" in text, text
        assert "one target only" in text, text
        print("    Link Switch: linki z obiektow celujacych w bramke; "
              "rename dziala; walidator")
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)


@test(order=202)
def test_switch_target_to_a_sound_uses_md5_of_its_name():
    """A placed sound's id is md5(snd_name), not md5(level + name).

    `Sound_Object_Chunk::CalculateID` (`SNDCHUNK.CPP:116-125`) hashes only
    `snd_name` and zeroes the eighth byte, and switch targets are matched by
    that eight-byte id (`FindSBWithName`, `STRATDEF.C:273-308`). Writing an
    object id kept the sound from stopping: 223 retail switch targets across 29
    levels equal a sound's md5(snd_name).
    """
    import hashlib

    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        multi, sound = _cubes_at([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
        multi.name = "Multi Switch.Fan.001"
        sound.name = "Sound.Fan1"
        multi[placeables.PLACEABLE_PROP] = placeables.KIND_MULTI_SWITCH
        multi.rif_placeable.kind = placeables.KIND_MULTI_SWITCH
        sound[placeables.PLACEABLE_PROP] = placeables.KIND_SOUND
        entry = multi.rif_placeable.switch_targets.add()
        entry.target_name = "Sound.Fan1"
        entry.target_request = "0"

        operators = load_operators()
        trigger = load_package_module("rif.chunks.trigger")
        expected = bytearray(hashlib.md5(b"Sound.Fan1").digest())
        expected[7] = 0
        assert trigger.sound_id("Sound.Fan1") == bytes(expected[:8]), \
            trigger.sound_id("Sound.Fan1").hex()
        assert trigger.target_id("Bugout", "Sound.Fan1", "SOUND") == \
            trigger.sound_id("Sound.Fan1")
        assert trigger.sound_id("Sound.Fan1") != trigger.object_id(
            "Bugout", "Sound.Fan1"), "a sound id must not carry the level name"

        objs = operators._gather_meshes(bpy.context, False)
        switches, problems = operators._collect_multi_switches(
            bpy.context, objs, "Bugout")
        assert not problems, problems
        spec = next(s for s in switches if s.name == "Multi Switch.Fan.001")
        assert spec.targets[0].target_id == trigger.sound_id("Sound.Fan1"), \
            spec.targets[0].target_id.hex()
        assert spec.targets[0].request == 0
        print("    cel dzwieku = md5(snd_name), nie md5(poziom+nazwa)")
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)


@test(order=203)
def test_mission_objective_flags_follow_objective_possible():
    """The goal's flags: Visible stays on, Possible is the bit the panel controls.

    MissionFlag_Visible (0x1) is an internal state of the old mission-profile
    system with no in-game effect, so the panel no longer offers it -- the writer
    keeps it set. The Possible box owns MissionFlag_CurrentlyPossible (0x2):
    flags 3 when the goal can be completed, 1 when a switch must send MakePossible
    first. The record stays the 56-byte one.
    """
    objective = load_package_module("rif.chunks.objective")
    assert objective.OBJECTIVE_FLAG_VISIBLE == 0x1
    assert objective.OBJECTIVE_FLAG_POSSIBLE == 0x2
    assert objective.DEFAULT_OBJECTIVE_FLAGS == 3

    for possible, expected in ((True, 3), (False, 1)):
        flags = objective.OBJECTIVE_FLAG_VISIBLE
        if possible:
            flags |= objective.OBJECTIVE_FLAG_POSSIBLE
        chunk = objective.MissionObjectiveStrategyChunk(0, 0, 0, flags=flags)
        payload = chunk.payload()
        assert len(payload) == objective.OBJECTIVE_BYTES, len(payload)
        assert struct.unpack_from("<i", payload, 32)[0] == expected, expected

    for flags in (3, 1):
        record = objective.MissionObjective("Goal", (0, 0, 0), flags=flags).chunk()
        strategy = record.children[1]
        assert struct.unpack_from("<i", strategy.payload(), 32)[0] == flags
    print("    Possible on -> flags 3, off -> flags 1")


@test(order=204)
def test_mission_objective_collector_reads_objective_possible():
    """The collector writes flags from the Possible box; the old fields keep going.

    A fresh goal has Possible on and writes flags 3 -- the same bytes the old
    fixed flags gave, so an old scene exports identically. Clearing it writes 1.
    Complete Text is no longer drawn (the goal ends the level in the same frame)
    but the stored property is still written, so old scenes do not lose it.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        _clear_scene()
        goal = bpy.data.objects.new("Goal", None)
        bpy.context.collection.objects.link(goal)
        goal[placeables.PLACEABLE_PROP] = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.kind = placeables.KIND_MISSION_OBJECTIVE
        assert goal.rif_placeable.objective_possible is True

        operators = load_operators()
        objective, problems = operators._collect_mission_objective(bpy.context, [])
        assert not problems, problems
        payload = objective.chunk().children[1].payload()
        assert struct.unpack_from("<i", payload, 32)[0] == 3

        goal.rif_placeable.objective_complete = 48
        objective, problems = operators._collect_mission_objective(bpy.context, [])
        payload = objective.chunk().children[1].payload()
        assert struct.unpack_from("<i", payload, 24)[0] == 48, \
            "the hidden Complete Text property must still be written"
        goal.rif_placeable.objective_complete = 0

        goal.rif_placeable.objective_possible = False
        objective, problems = operators._collect_mission_objective(bpy.context, [])
        payload = objective.chunk().children[1].payload()
        assert struct.unpack_from("<i", payload, 32)[0] == 1
        print("    collector: Possible on -> 3, off -> 1")
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)


@test(order=205)
def test_mission_objective_possible_off_needs_a_makepossible_switch():
    """A goal that starts not possible is ignored until a switch sends MakePossible.

    The only way out is a request carrying the code bit (`on, code 6` = 13, or
    `on, code 2` = 5), or a lever whose Extra Info has bit 2. Validate Level now
    says so when no switch in the scene does it.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        _clear_scene()
        goal = bpy.data.objects.new("Goal", None)
        bpy.context.collection.objects.link(goal)
        goal[placeables.PLACEABLE_PROP] = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.kind = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.objective_possible = False
        operators = load_operators()
        problems = operators._mission_objective_problems(bpy.context)
        assert problems and "Goal" in problems[0] and "MakePossible" in problems[0], \
            problems

        switch = bpy.data.objects.new("Gate", None)
        bpy.context.collection.objects.link(switch)
        switch[placeables.PLACEABLE_PROP] = placeables.KIND_MULTI_SWITCH
        switch.rif_placeable.kind = placeables.KIND_MULTI_SWITCH
        row = switch.rif_placeable.switch_targets.add()
        row.target_name = "Goal"
        row.target_request = "1"
        problems = operators._mission_objective_problems(bpy.context)
        assert problems, "a plain on cannot make the goal possible"
        row.target_request = "3"
        assert operators._mission_objective_problems(bpy.context), \
            "MakeVisible alone does not make it possible"
        row.target_request = "12"
        assert operators._mission_objective_problems(bpy.context), \
            "an off request is ignored by the objective"
        row.target_request = "13"
        assert not operators._mission_objective_problems(bpy.context)
        row.target_request = "5"
        assert not operators._mission_objective_problems(bpy.context)

        row.target_request = "1"
        lever = bpy.data.objects.new("Lever", None)
        bpy.context.collection.objects.link(lever)
        lever.rif_placed_switch = True
        lever.rif_switch_target = goal
        lever.rif_switch_extra = 0
        assert operators._mission_objective_problems(bpy.context)
        lever.rif_switch_extra = 2
        assert not operators._mission_objective_problems(bpy.context)
        lever.rif_switch_press_state = False
        lever.rif_switch_off_none = True
        assert operators._mission_objective_problems(bpy.context), \
            "a lever that only ever sends off never makes the goal possible"
        print("    Possible off: only MakePossible (5, 13 or a lever) clears the warning")
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)


@test(order=206)
def test_mission_objective_complete_text_is_not_reported():
    """Complete Text is valid now; the old statistics-screen warning is gone."""
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        _clear_scene()
        goal = bpy.data.objects.new("Goal", None)
        bpy.context.collection.objects.link(goal)
        goal[placeables.PLACEABLE_PROP] = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.kind = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.objective_complete = 48
        operators = load_operators()
        assert not operators._mission_objective_problems(bpy.context), \
            "Complete Text must no longer be reported"
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)
