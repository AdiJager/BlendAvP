"""Validator tests for open-scene scope and message text."""


from tests.tests_functions_library import (
    _clear_scene,
    _register_test_classes,
    _unregister_test_classes,
    bpy,
    load_operators,
    load_package_module,
    test,
)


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
