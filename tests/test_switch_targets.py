"""Switch target IDs, collectors, and lever timing tests."""


from tests.tests_functions_library import (
    _cubes_at,
    _ensure_surface_properties,
    _make_cube,
    _register_test_classes,
    _unregister_test_classes,
    bpy,
    load_operators,
    load_package_module,
    test,
)


@test(order=97)
def test_switch_target_uses_the_object_id():
    """A target carries MD5(level + name), not the virtual-object id.

    `Object_Chunk::CalculateID` (`OBCHUNK.CPP:394-425`) glues the level's RIFFNAME to the
    object's name and zeroes the eighth byte. Getting this wrong makes every switch point at
    an id no object has, so the request is delivered to nobody.
    """
    import hashlib

    trigger = load_package_module("rif.chunks.trigger")
    expected = bytearray(hashlib.md5(b"BugoutLamp").digest()[:8])
    expected[7] = 0
    actual = trigger.object_id("Bugout", "Lamp")
    assert actual == bytes(expected), actual.hex()
    assert actual != trigger.virtual_object_id("Lamp"), \
        "the target still uses the virtual-object id"
    print(f"    id = {actual.hex()}")


@test(order=98)
def test_area_switch_can_target_a_lamp():
    """A lamp is addressable and the switch stores the lamp's own id.

    Retail switches drive lamps 872 times, so a lamp must be in the addressable set; an
    exporter that only offered kill volumes and other switches could not express the
    commonest trigger in the game.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        switch, lamp = _cubes_at([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
        switch.name = "AreaSwitch"
        lamp.name = "Lamp"
        switch[placeables.PLACEABLE_PROP] = placeables.KIND_AREA_SWITCH
        switch.rif_placeable.kind = placeables.KIND_AREA_SWITCH
        entry = switch.rif_placeable.switch_targets.add()
        entry.target_name = "Lamp"
        entry.target_request = "1"

        operators = load_operators()
        objs = operators._gather_meshes(bpy.context, False)
        switches, problems = operators._collect_area_switches(bpy.context, objs,
                                                             "Bugout")
        assert not problems, problems
        assert switches, "the area switch was not collected"
        trigger = load_package_module("rif.chunks.trigger")
        stored = switches[0].targets[0].target_id
        assert stored == trigger.object_id("Bugout", "Lamp"), stored.hex()
        print(f"    cel = {stored.hex()}")
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)


@test(order=101)
def test_a_virtual_target_keeps_its_virtual_id():
    """A message is a VIOBJECT, so a switch aimed at it uses the virtual hash.

    Everything else -- a lamp, a door, a module -- is identified by the level name glued to
    the object name, which is why one rule for both sent the message trigger nowhere.
    """
    trigger = load_package_module("rif.chunks.trigger")

    assert (trigger.target_id("Bugout", "Play_FMV", "MESSAGE")
            == trigger.virtual_object_id("Play_FMV"))
    assert (trigger.target_id("Bugout", "Lamp.011", None)
            == trigger.object_id("Bugout", "Lamp.011"))
    assert (trigger.target_id("Bugout", "AreaSwitch", "AREA_SWITCH")
            == trigger.virtual_object_id("AreaSwitch"))
    assert (trigger.target_id("Bugout", "Steam.Fan.001", "PARTICLE_GENERATOR")
            == trigger.virtual_object_id("Steam.Fan.001"))
    print("    wiadomosc, przelacznik i emiter po wirtualnym, lampa po obiektowym")


@test(order=102)
def test_both_switch_collectors_resolve_their_targets():
    """An area switch and a multi switch each find a lamp, and a message by its own id.

    Retail switches drive lamps 872 times, so a lamp has to be addressable; a message is a
    VIOBJECT and carries the virtual id. Both collectors share one addressable map, which is
    what a `set` in one of them used to break.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    registered = _register_test_classes(placeables.RIF_SwitchTarget, group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        lamp, area, multi, message = _cubes_at([
            (0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (4.0, 0.0, 0.0), (6.0, 0.0, 0.0)])
        lamp.name = "Lamp"
        area.name = "AreaSwitch"
        multi.name = "MultiSwitch"
        message.name = "Play_FMV"
        for obj, kind, target in ((area, placeables.KIND_AREA_SWITCH, "Lamp"),
                                  (multi, placeables.KIND_MULTI_SWITCH, "Lamp"),
                                  (multi, placeables.KIND_MULTI_SWITCH,
                                   "Play_FMV")):
            obj[placeables.PLACEABLE_PROP] = kind
            obj.rif_placeable.kind = kind
            entry = obj.rif_placeable.switch_targets.add()
            entry.target_name = target
            entry.target_request = "1"
        message[placeables.PLACEABLE_PROP] = placeables.KIND_MESSAGE

        operators = load_operators()
        trigger = load_package_module("rif.chunks.trigger")
        objs = operators._gather_meshes(bpy.context, False)
        area_switches, area_problems = operators._collect_area_switches(
            bpy.context, objs, "Bugout")
        multi_switches, multi_problems = operators._collect_multi_switches(
            bpy.context, objs, "Bugout")
        assert not area_problems, area_problems
        assert not multi_problems, multi_problems
        assert area_switches[0].targets[0].target_id == \
            trigger.object_id("Bugout", "Lamp")
        ids = [target.target_id for target in multi_switches[0].targets]
        assert ids[0] == trigger.object_id("Bugout", "Lamp"), ids[0].hex()
        assert ids[1] == trigger.virtual_object_id("Play_FMV"), ids[1].hex()
        print("    przelaczniki: lampa po obiektowym, wiadomosc po wirtualnym")
    finally:
        del bpy.types.Object.rif_placeable
        _unregister_test_classes(registered)


@test(order=115)
def test_lever_time_is_written_as_fixed_point_seconds():
    """Five seconds is 327680 in the chunk, not 5000.

    The engine counts `Time` in 65536ths of a second (`bh_binsw.c:682` subtracts
    `NormalFrameTime` from it), and retail's non-zero values are whole seconds. Writing
    milliseconds through unchanged made every delay 65 536 times too short.
    """
    _ensure_surface_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_placed_switch = True
    obj.rif_switch_mode = "4"
    obj.rif_switch_time = 5.0

    chunk = builder._bin_switch_strategy(obj)
    assert chunk is not None, "a lever needs its strategy"
    assert chunk.time == 327680, f"5.0 s wrote {chunk.time}"

    obj.rif_switch_time = 0.25
    assert builder._bin_switch_strategy(obj).time == 16384
    obj.rif_switch_time = 0.0
    assert builder._bin_switch_strategy(obj).time == 0
    print("    5 s -> 327680, 0.25 s -> 16384, 0 s -> 0")


@test(order=116)
def test_a_stale_autoexec_lever_is_written_as_time_delay():
    """The lever's list stops at four modes, and an older .blend holding a 5 writes 4.

    The engine maps 5 to 4 and starts the timer at load (`BH_BINSW.C:210-215`), so writing
    4 is the same behaviour without an identifier the panel cannot show. Retail uses
    autoexec only on the invisible Multi and Area switches, where a timer makes sense.
    """
    _ensure_surface_properties()
    payload = bpy.types.Object.bl_rna.properties.get("rif_switch_mode")
    if payload is not None and payload.type == "ENUM":
        used = [item.identifier for item in payload.enum_items]
        assert "5" not in used, f"the lever still offers autoexec: {used}"
        assert used == ["1", "2", "0", "4"], used

    class _Lever:
        """A lever carrying the value a pre-split .blend could hold."""

        rif_placed_switch = True
        rif_switch_mode = "5"
        rif_switch_time = 2.0
        rif_switch_security = 0
        rif_switch_starts_on = False
        rif_switch_off_same = False
        rif_switch_off_none = False
        rif_switch_press_state = False
        rif_switch_extra = 0
        rif_switch_target = None

    builder = load_package_module("rif.builder")
    chunk = builder._bin_switch_strategy(_Lever())
    assert chunk.mode == 4, f"a stale autoexec wrote mode {chunk.mode}"
    assert chunk.time == 131072, chunk.time

    _Lever.rif_switch_mode = "1"
    _Lever.rif_switch_time = 3.0
    chunk = builder._bin_switch_strategy(_Lever())
    assert chunk.mode == 1, chunk.mode
    assert chunk.time == 196608, chunk.time
    print("    dzwignia: 1, 2, 0, 4; stary 5 -> 4")
