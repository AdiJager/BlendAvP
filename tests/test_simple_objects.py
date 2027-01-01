"""Simple objects, strategies, destruction, tracks, fans, and particles."""


from tests.tests_functions_library import (
    SkipTest,
    _clear_scene,
    _cubes_at,
    _ensure_fragment_sound_property,
    _ensure_module_stub_properties,
    _ensure_surface_properties,
    _ensure_track_properties,
    _ensure_trigger_properties,
    _fan_wind_direction,
    _make_cube,
    _new_cube_mesh,
    _read_i32,
    _register_test_classes,
    _shape_rifs_folder,
    _strategy_fields,
    _unregister_test_classes,
    bpy,
    build_rif_level,
    load_operators,
    load_package_module,
    meters_to_rif,
    os,
    struct,
    test,
)


@test(order=96)
def test_fragment_pieces_still_build_after_the_animated_split():
    """A fragmenting object exports its pieces, and its geometry is not split.

    The fragment path reads the geometry through the same helper as the animated shapes,
    so the extra return value broke it once already. Its pieces must also keep their own
    polygon list: the engine cuts them up itself, and an animated material on a piece has
    nowhere to play.
    """
    _ensure_module_stub_properties()
    parent, piece = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    parent.rif_fragments = True
    piece.parent = parent

    builder = load_package_module("rif.builder")
    chunk = builder._fragments_for(parent)
    assert chunk is not None, "a fragmenting object produced no SHPFRAGS"
    print("    SHPFRAGS zbudowane")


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


@test(order=99)
def test_a_level_with_no_sound_choice_keeps_the_engine_explosion():
    """With "none" chosen, the exported level carries no FRGSOUND at all.

    That is the fallback: `Bh_debri.c:676-679` plays `SID_EXPLOSION` when the shape has no
    fragment sound, and plays nothing when a chunk names a file it cannot load.
    """
    _ensure_trigger_properties()
    _ensure_module_stub_properties()
    sounds = load_package_module("sounds")
    parent, piece = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    parent.rif_fragments = True
    piece.parent = parent
    if hasattr(parent, "rif_fragment_sound"):
        parent.rif_fragment_sound = sounds.NONE_CHOICE

    data = build_rif_level([parent], "lvl")
    assert b"SHPFRAGS" in data, "the pieces were not written at all"
    assert b"FRGSOUND" not in data, "a sound chunk was written for the none choice"
    print("    brak FRGSOUND, gra zagra SID_EXPLOSION")


@test(order=100)
def test_a_plain_module_carries_no_simple_strategy():
    """A module is architecture: only a door, a track or a video screen gets a strategy.

    Writing a SimpleStrategy on every module shadowed the door's own strategy, so the
    loader never registered a single door in the level.
    """
    builder = load_package_module("rif.builder")

    class _Stub:
        """A module with nothing switched on."""

        rif_placed_light = False
        rif_placed_switch = False
        rif_pickup = False
        rif_module_plat_lift = False
        rif_module_fan = False
        rif_track_enabled = False
        rif_trigger_on_destroy = False
        rif_trigger_on_pickup = False
        rif_destructible = False
        rif_trigger_explosion = "0"
        rif_video_screen = False
        rif_trigger_target = None
        rif_switch_target = None

    assert builder._placed_object_strategy(_Stub(), placed=False) is None, \
        "a plain module should carry no strategy"

    class _Screen(_Stub):
        """A video screen needs its strategy even as a module."""

        rif_video_screen = True

    assert builder._placed_object_strategy(_Screen(), placed=False) is not None, \
        "a video screen needs its strategy even as a module"
    print("    modul bez strategii, ekran z strategia")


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


@test(order=103)
def test_destructible_integrity_is_clamped_to_twenty():
    """Above 20 the engine marks the object indestructible, so 50 hits must not be written.

    `PVISIBLE.C:1144` reads an integrity above 20 as `Indestructable = Yes`, which is the
    opposite of what the Destructible checkbox asks for; a crate set to 50 hits never broke.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")

    obj = _make_cube()
    obj.rif_destructible = True
    obj.rif_integrity = 50
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 20, f"50 hits exported as {integrity}"

    obj.rif_integrity = 3
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 3, integrity

    obj.rif_integrity = 0
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 0, f"zero should mean one hit, got {integrity}"

    obj.rif_integrity = 20
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 20, integrity
    print("    0 i 20 zapisane bez zmian, 50 -> 20")


@test(order=104)
def test_plain_object_is_static_and_indestructible():
    """A placed object with no options is written as type 0 with integrity 21.

    Without the chunk the engine takes `add_default_object`, which is furniture with
    mass 5 and two hit points -- so the object could be shot across the room and broken.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    chunk = builder._trigger_strategy(obj)
    assert chunk is not None, "a plain object still produces no strategy"
    strategy_type, type_id, mass, integrity = _strategy_fields(chunk)
    assert strategy_type == 62, strategy_type
    assert type_id == 0, f"type {type_id} is not IOT_Static"
    assert mass == 0, f"mass {mass} would let physics move it"
    assert integrity == 21, f"integrity {integrity} is not above 20 (indestructible)"
    print(f"    type={type_id} mass={mass} integrity={integrity}")


@test(order=105)
def test_destructible_object_keeps_its_hit_count():
    """Destructible keeps the author's integrity and a normal mass."""
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_destructible = True
    obj.rif_integrity = 3
    chunk = builder._trigger_strategy(obj)
    _strategy_type, type_id, mass, integrity = _strategy_fields(chunk)
    assert type_id == 0, type_id
    assert mass != 0, "a destructible object should keep a mass"
    assert integrity == 3, f"integrity {integrity} lost the author's hit count"
    print(f"    mass={mass} integrity={integrity}")


@test(order=106)
def test_fragment_sound_chunk_matches_the_engine_layout():
    """FRGSOUND is five ints then a padded name (`fragchnk.cpp:226-254`).

    `chunk_size` is 32 + ((len + 4) & ~3), so the payload is 20 + that much. Retail's own
    numbers are the defaults: 5 m of full volume, silence by 40 m, volume 127, pitch 0.
    """
    fragments = load_package_module("rif.chunks.fragments")
    chunk = fragments.FragmentSoundChunk("litebreak.wav")
    payload = chunk.payload()
    name_length = (len("litebreak.wav") + 4) & ~3
    assert len(payload) == 20 + name_length, len(payload)
    inner, outer, volume, pitch, pad = _read_i32(payload, 0), _read_i32(payload, 4), \
        _read_i32(payload, 8), _read_i32(payload, 12), _read_i32(payload, 16)
    assert (inner, outer, volume, pitch, pad) == (5000, 40000, 127, 0, 0), \
        (inner, outer, volume, pitch, pad)
    assert payload[20:].split(b"\x00")[0] == b"litebreak.wav", payload[20:]
    print(f"    FRGSOUND {len(payload)} B")


@test(order=107)
def test_fragments_carry_a_sound_when_one_is_given():
    """A SHPFRAGS chunk carries its FRGSOUND after the pieces.

    The field is a list over the game's sound library, so the test reaches the writer
    directly: what matters is that the chunk lands inside `SHPFRAGS`, which is where
    `chnkload.cpp:940` looks for it.
    """
    fragments = load_package_module("rif.chunks.fragments")
    sound = fragments.FragmentSoundChunk("chairbreak.wav")
    chunk = fragments.build_fragments_chunk([], sound=sound)
    payload = chunk.payload()
    assert b"FRGSOUND" in payload, "the sound chunk is missing"
    at = payload.index(b"FRGSOUND") + 12
    name = payload[at + 20:].split(b"\x00")[0]
    assert name == b"chairbreak.wav", name
    print(f"    dzwiek w SHPFRAGS: {name.decode('latin-1')}")


@test(order=108)
def test_the_empty_sound_choice_writes_nothing():
    """The list's empty entry means "no sound", not a file called __none__.

    An EnumProperty always holds something, so the writer has to compare against
    `sounds.NONE_CHOICE`; without that the engine would look for a file by that name,
    fail to load it, and play nothing at all instead of its own explosion.
    """
    _ensure_trigger_properties()
    _ensure_module_stub_properties()
    sounds = load_package_module("sounds")
    parent, piece = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    parent.rif_fragments = True
    piece.parent = parent

    builder = load_package_module("rif.builder")
    if hasattr(parent, "rif_fragment_sound"):
        parent.rif_fragment_sound = sounds.NONE_CHOICE
    payload = builder._fragments_for(parent).payload()
    assert b"FRGSOUND" not in payload, "the empty choice still wrote a sound chunk"


@test(order=112)
def test_object_mass_comes_from_the_field():
    """A destructible object's mass is the artist's number, and 0 keeps it still.

    `SimpleStrategy.mass` becomes `DynPtr->Mass` (`PVISIBLE.C:1167`), so this is what
    decides whether a shot shifts the object. Retail uses 50 for most things and
    1000-2000 for furniture.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_destructible = True

    obj.rif_object_mass = 1500
    _strategy_type, _type_id, mass, _integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert mass == 1500, mass

    obj.rif_object_mass = 0
    _strategy_type, _type_id, mass, _integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert mass == 0, "mass 0 should leave a breakable object where it stands"
    print("    1500 g i 0 g zapisane")


@test(order=113)
def test_a_lamp_breaks_in_one_hit_or_not_at_all():
    """The lamp's two states: integrity 0 (one hit) or 21 (indestructible).

    `add_placed_light` keeps only `integrity & 0xff`, and the loader reads 0 as "die
    immediately" and anything above 20 as indestructible, so a hit count would be a
    setting with no middle ground worth showing.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_placed_light = True

    _strategy_type, type_id, mass, integrity = _strategy_fields(
        builder._placed_light_strategy(obj))
    assert integrity == 0, f"a breakable lamp should break in one hit, got {integrity}"
    assert mass == 50, mass

    obj.rif_light_indestructible = True
    _strategy_type, type_id, mass, integrity = _strategy_fields(
        builder._placed_light_strategy(obj))
    assert integrity == 21, f"indestructible should write 21, got {integrity}"
    print("    jedno trafienie (0) i niezniszczalna (21)")


@test(order=114)
def test_lamp_can_show_its_off_colour_instead_of_going_dark():
    """Switch a lamp off and it goes dark; SwapColourBright makes it the Off Color.

    `SendRequestToPlacedLight` sets LightBright to zero on a standard off request
    (`bh_light.c:692-707`), and only the flag uses the down colour instead
    (`:956-967`). The Off Color is otherwise only where a fade or a strobe ends.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_placed_light = True
    obj.rif_light_colour = (1.0, 0.0, 0.0)
    obj.rif_light_off_colour = (0.0, 1.0, 0.0)

    chunk = builder._placed_light_for(obj)
    assert chunk.flags & 0x1, hex(chunk.flags)          # On at Start
    assert not chunk.flags & 0x2, hex(chunk.flags)      # dark, as before
    assert chunk.down_colour == 0x00FF00, hex(chunk.down_colour)

    obj.rif_light_swap_colour = True
    chunk = builder._placed_light_for(obj)
    assert chunk.flags & 0x2, hex(chunk.flags)
    print("    SwapColourBright: off pokazuje Off Color zamiast gasnac")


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


@test(order=154)
def test_shape_reader_reads_the_models_fragments():
    """A retail model arrives with its pieces and with its break sound.

    `Pulse.RIF` ships eight pieces over 248 vertices and the wav
    `WeaponDestruct_01.wav` -- the same numbers the level files carry, because a
    level keeps no copy of its own. Reading only the parent is what made a pickup
    break with the engine's generic explosion and leave nothing behind.
    """
    folder = _shape_rifs_folder()
    if folder is None:
        raise SkipTest("shape_rifs is not installed")
    import os

    shape_reader = load_package_module("rif.shape_reader")
    shapes = shape_reader.read_shapes(os.path.join(folder, "Pulse.RIF"))
    assert shapes, "Pulse.RIF holds no usable shape"
    shape = shapes[0]
    pieces = shape.fragments
    assert len(pieces) == 8, f"expected 8 pieces, got {len(pieces)}"
    verts = sum(len(piece.shape.vertices) for piece in pieces)
    assert verts == 248, f"expected 248 piece vertices, got {verts}"
    assert shape.fragment_sound == "WeaponDestruct_01.wav", shape.fragment_sound
    assert all(piece.copies >= 1 for piece in pieces), "a piece has no copy"
    # The shape carries its own tag in SHPHEAD1; leaving it empty made shapes
    # indistinguishable in every listing.
    assert shape.name == "pulse rifle", shape.name
    print(f"    8 kawalkow, 248 wierzcholkow, {shape.fragment_sound}")


@test(order=155)
def test_model_without_fragments_reports_none():
    """An ammo crate has no SHPFRAGS, and the reader says so instead of guessing.

    Retail's ammo models mostly ship no fragment table, so the pickup has to fall
    back to the engine's own explosion -- the same thing the shipped level does.
    """
    folder = _shape_rifs_folder()
    if folder is None:
        raise SkipTest("shape_rifs is not installed")
    import os

    shape_reader = load_package_module("rif.shape_reader")
    shapes = shape_reader.read_shapes(os.path.join(folder, "Pulam.RIF"))
    assert shapes, "Pulam.RIF holds no usable shape"
    assert shapes[0].fragments == [], "an ammo crate grew fragments"
    assert shapes[0].fragment_sound == "", shapes[0].fragment_sound


@test(order=156)
def test_fragment_sound_prefers_the_name_the_model_carried():
    """The imported wav wins over the list, which may not even offer that name.

    The list is built from the scene's Sound Directory, so a retail wav can be
    missing from it; an enum cannot hold an identifier it was never given, which
    is why the model's own name travels in a plain string.
    """
    _ensure_module_stub_properties()
    _ensure_fragment_sound_property()
    builder = load_package_module("rif.builder")
    parent = _cubes_at([(0.0, 0.0, 0.0)])[0]
    parent.rif_fragment_sound = "__none__"
    parent.rif_fragment_sound_wav = "WeaponDestruct_01.wav"
    chunk = builder._fragment_sound_for(parent)
    assert chunk is not None, "the carried wav was dropped"
    assert b"WeaponDestruct_01.wav" in chunk.payload(), chunk.payload()
    print("    nazwa z pliku wygrywa z lista")


@test(order=157)
def test_fragment_sound_falls_back_to_the_chosen_one():
    """With no name from the model, the sound the author picked is written.

    A plain stand-in is used rather than a Blender object: the enum registered by
    the add-on only offers what the game's own library contains, and the builder
    reads the field with `getattr` either way.
    """
    builder = load_package_module("rif.builder")

    class Stand_in:
        pass

    parent = Stand_in()
    parent.rif_fragment_sound = "MedpackDestruct.wav"
    parent.rif_fragment_sound_wav = ""
    chunk = builder._fragment_sound_for(parent)
    assert chunk is not None, "the chosen sound was dropped"
    assert b"MedpackDestruct.wav" in chunk.payload(), chunk.payload()
    parent.rif_fragment_sound = "__none__"
    assert builder._fragment_sound_for(parent) is None, "an empty choice wrote a sound"


@test(order=158)
def test_placed_object_exports_the_fragments_of_its_children():
    """A pickup's pieces reach the level file as SHPFRAGS, sound included.

    A placed object takes a different path through the builder than a module, and
    that path wrote the shape alone: the pieces existed in Blender and never
    reached the file, so the engine had nothing to shatter.
    """
    _ensure_module_stub_properties()
    _ensure_fragment_sound_property()
    _clear_scene()
    parent = bpy.data.objects.new("Pulse", _new_cube_mesh("PulseMesh"))
    bpy.context.collection.objects.link(parent)
    parent.rif_fragments = True
    parent.rif_fragment_sound_wav = "WeaponDestruct_01.wav"
    piece = bpy.data.objects.new("Pulse piece 1", _new_cube_mesh("PieceMesh"))
    bpy.context.collection.objects.link(piece)
    piece.parent = parent
    piece.location = (0.1, 0.0, 0.0)

    spec = {
        "mesh": parent.data,
        "object": parent,
        "name": "Pulse",
        "location": (meters_to_rif(1.0), 0, 0),
        "orientation": (0.0, 0.0, 0.0, 1.0),
        "strategy": {"type_id": 2, "sub_type": 0,
                     "integrity": 0x80000002, "mass": 50, "flags": 1},
    }
    data = build_rif_level([], "lvl", placed_objects=[spec])
    assert b"SHPFRAGS" in data, "the placed object's pieces were not written"
    assert b"WeaponDestruct_01.wav" in data, "the break sound was not written"
    print("    SHPFRAGS i FRGSOUND trafily do pliku poziomu")


@test(order=159)
def test_placed_object_without_an_object_still_exports_its_shape():
    """An entry that names no Blender object exports the shape alone, as before."""
    _ensure_module_stub_properties()
    _clear_scene()
    mesh = _new_cube_mesh("LoneMesh")
    spec = {
        "mesh": mesh,
        "name": "Lone",
        "location": (0, 0, 0),
        "orientation": (0.0, 0.0, 0.0, 1.0),
        "strategy": {"type_id": 2, "sub_type": 0,
                     "integrity": 0x80000002, "mass": 50, "flags": 1},
    }
    data = build_rif_level([], "lvl", placed_objects=[spec])
    assert b"RBOBJECT" in data, "the placed object is missing"
    assert b"SHPFRAGS" not in data, "fragments appeared without children"


@test(order=164)
def test_track_quaternions_are_floats_and_the_fan_blows_along_plus_y():
    """A fan's track stores float quats and its wind follows the axle.

    `ChunkQuat` is four floats and the loader copies it raw, so the old 16.16
    ints read as denormal noise and every track lost its orientation. The wind
    is the axis of the rotation between two sections, taken as a world vector;
    with a step about the axle it lands on the fan's local +Y, which Blender
    calls forward.
    """
    _ensure_track_properties()
    _ensure_module_stub_properties()
    builder = load_package_module("rif.builder")
    fan = _cubes_at([(0.0, 0.0, 0.0)])[0]
    fan.rif_module_fan = True
    fan.rif_track_enabled = True
    fan.rif_track_sections = 3
    fan.rif_track_turn_degrees = 120.0

    chunk = builder._track_for(fan)
    payload = chunk.payload()
    count = struct.unpack_from("<i", payload, 0)[0]
    assert count == 3, count
    flags = struct.unpack_from("<i", payload, 4 + 76 * count)[0]
    assert flags & 0x80000000, hex(flags & 0xFFFFFFFF)   # quats already sorted
    assert flags & 0x3 == 0x3, hex(flags & 0xFFFFFFFF)    # loop + play at start

    for index in range(count):
        base = 4 + 76 * index
        start = struct.unpack_from("<4f", payload, base)
        end = struct.unpack_from("<4f", payload, base + 16)
        assert abs(sum(v * v for v in start) - 1.0) < 1e-4, start
        assert abs(sum(v * v for v in end) - 1.0) < 1e-4, end
        direction = _fan_wind_direction(start, end)
        assert direction == (0.0, 0.0, 1.0), direction

    # Turning the object has to turn the wind with it: that is what "local +Y"
    # means, and retail does it (`Genshd1 fan01` blows along its own axle).
    fan.rotation_euler = (0.0, 0.0, 1.5707963267948966)
    bpy.context.view_layer.update()
    turned = builder._track_for(fan).payload()
    start = struct.unpack_from("<4f", turned, 4)
    end = struct.unpack_from("<4f", turned, 4 + 16)
    turned_direction = _fan_wind_direction(start, end)
    assert turned_direction != (0.0, 0.0, 1.0), \
        "the wind ignored the object's rotation"
    # A quarter turn about Blender's Z (RIF Y) puts the axle on the X line. The
    # engine reads the axis of the turn with its own fixed-point arithmetic and
    # can land on either sign of it, so only the line is asserted here.
    assert abs(turned_direction[0]) > 0.99, turned_direction
    print("    floaty, 3 sekcje, wiatr +Z; po obrocie o 90 st. wiatr (1,0,0)")


@test(order=165)
def test_track_end_point_rotation_sets_the_final_orientation():
    """A turned End Point aims the track: the object arrives in that rotation.

    The marker used to be read for its position only, so an author who rotated
    it saw nothing happen. For a fan the turn is split over its sections, which
    is how a fan is aimed by eye; for everything else the section simply ends in
    the marker's orientation.
    """
    import math

    _ensure_track_properties()
    _ensure_module_stub_properties()
    builder = load_package_module("rif.builder")
    fan, marker, lift = _cubes_at([(0.0, 0.0, 0.0), (3.0, 0.0, 0.0),
                                   (-3.0, 0.0, 0.0)])
    marker.rotation_euler = (0.0, 0.0, math.radians(180.0))
    bpy.context.view_layer.update()

    fan.rif_module_fan = True
    fan.rif_track_enabled = True
    fan.rif_track_sections = 3
    fan.rif_track_end = marker

    track = load_package_module("rif.chunks.track")
    expected = track.conjugate(track.quaternion_payload(marker.matrix_world))
    payload = builder._track_for(fan).payload()
    count = struct.unpack_from("<i", payload, 0)[0]
    assert count == 3, count
    last = struct.unpack_from("<4f", payload, 4 + 76 * (count - 1) + 16)
    # The last section ends where the marker points.
    difference = max(abs(a - b) for a, b in zip(last, expected))
    assert difference < 1e-3, (last, expected)

    # A lift has no spin: its single section just ends turned.
    lift.rif_track_enabled = True
    lift.rif_track_end = marker
    lift_payload = builder._track_for(lift).payload()
    lift_end = struct.unpack_from("<4f", lift_payload, 4 + 16)
    difference = max(abs(a - b) for a, b in zip(lift_end, expected))
    assert difference < 1e-3, (lift_end, expected)
    print("    koniec trasy ustawia orientacje, fan dzieli obrot na sekcje")


@test(order=166)
def test_turning_a_fan_on_gives_it_the_track_it_requires():
    """A fan cannot exist without a track, so enabling one enables the other.

    `add_fan` asserts on a missing track (`Objsetup.cpp:1159`), which makes a
    fan without one a level that will not load. The panel used to hide the
    blades fields behind that same switch, so the one control a fan needs was
    invisible until the author found it.
    """
    placeables = load_package_module("placeables")

    class Stand_in:
        pass

    fan = Stand_in()
    fan.rif_module_fan = True
    fan.rif_track_enabled = False
    placeables._fan_enables_its_track(fan, None)
    assert fan.rif_track_enabled is True

    tracking = Stand_in()
    tracking.rif_module_fan = True
    tracking.rif_track_enabled = True
    placeables._fan_enables_its_track(tracking, None)
    assert tracking.rif_track_enabled is True

    plain = Stand_in()
    plain.rif_module_fan = False
    plain.rif_track_enabled = False
    placeables._fan_enables_its_track(plain, None)
    assert plain.rif_track_enabled is False
    print("    Fan wlacza track, zwykly obiekt nie")


@test(order=167)
def test_end_point_is_not_reported_as_an_unexported_object():
    """A track's End Point is a marker, so it must not count as a skipped kind.

    It is read by the moving object's track (`rif_track_end`) and never becomes a
    chunk of its own. Missing from the "handled elsewhere" list, it made every
    level with a track warn about an object that was working exactly as intended.
    """
    import inspect as inspect_module

    operators = load_operators()
    source = inspect_module.getsource(operators._collect_spawns)
    assert "placeables.KIND_TRACK_END" in source, \
        "the End Point is not in the handled-elsewhere list"
    # It has to sit in that tuple, near the other handled kinds, and not in some
    # unrelated branch of the same function.
    marker = source.find("KIND_PARTICLE_GENERATOR")
    window = source[max(0, marker - 900):marker + 200]
    assert "KIND_TRACK_END" in window, window[-300:]
    print("    End Point nie jest zglaszany jako niewyeksportowany")


@test(order=168)
def test_a_negative_fan_strength_draws_things_in():
    """The strength keeps its sign: negative is the same push the other way.

    The loader keeps the magnitude and flips the wind direction when the
    strength is negative (`Objsetup.cpp:1196-1203`), so suction is a signed
    number and not a second field -- 37 of retail's 95 fans are written that way,
    and 16 more have zero strength and only spin.
    """
    _ensure_track_properties()
    builder = load_package_module("rif.builder")
    fan = _cubes_at([(0.0, 0.0, 0.0)])[0]
    fan.rif_module_fan = True

    fan.rif_fan_strength = -0.5
    drawn = struct.unpack_from(
        "<i", builder._build_fan_strategy_chunk(fan).payload(), 28)[0]
    assert drawn == -50, drawn

    fan.rif_fan_strength = 0.5
    blown = struct.unpack_from(
        "<i", builder._build_fan_strategy_chunk(fan).payload(), 28)[0]
    assert blown == 50, blown

    fan.rif_fan_strength = 0.0
    still = struct.unpack_from(
        "<i", builder._build_fan_strategy_chunk(fan).payload(), 28)[0]
    assert still == 0, still
    print("    -0.5 -> -50, 0.5 -> 50, 0 -> 0")


@test(order=169)
def test_pargenda_puts_the_inactive_flag_right_after_type():
    """The engine reads PARGENDA flags right after type, not after the two spares.

    `AVP_Particle_Generator_Data_Chunk`'s loader reads type, flags, the four shorts,
    the two spares (`AVPCHUNK.CPP:827-844`); the header struct lists the shorts first.
    The writer followed the struct, so `time` and `probability` landed where the engine
    reads `flags`: a silent pair (0, 0) read as active, and the Bugout Fan emitters
    fired from level load instead of waiting for the switch.
    """
    particle = load_package_module("rif.chunks.particle")
    trigger = load_package_module("rif.chunks.trigger")

    off = particle.ParticleGenerator(
        name="Sparks.Fan.001", position=(1000, 2000, 3000),
        particle_type=particle.PARGEN_TYPE_SPARK, frequency_seconds=2.0,
        probability=80, quantity=0, speed_metres=0.0, active=False)
    payload = off.chunk().data.payload()
    ptype, flags = struct.unpack_from("<2i", payload, 0)
    time_t, prob, speed, qty = struct.unpack_from("<4H", payload, 8)
    spare1, spare2 = struct.unpack_from("<2i", payload, 16)
    assert ptype == particle.PARGEN_TYPE_SPARK, ptype
    assert flags == particle.PARGEN_FLAG_INACTIVE, flags
    assert (time_t, prob, speed, qty) == (20, 80, 0, 0), (time_t, prob, speed, qty)
    assert (spare1, spare2) == (0, 0), (spare1, spare2)
    assert payload[24:32] == trigger.virtual_object_id("Sparks.Fan.001")
    assert payload[68:].split(b"\x00")[0] == b"Sparks.Fan.001"

    on = particle.ParticleGenerator(
        name="Steam.Fan.001", position=(0, 0, 0),
        particle_type=particle.PARGEN_TYPE_STEAM, quantity=50,
        speed_metres=4.0, active=True)
    payload = on.chunk().data.payload()
    ptype, flags = struct.unpack_from("<2i", payload, 0)
    time_t, prob, speed, qty = struct.unpack_from("<4H", payload, 8)
    assert (ptype, flags) == (particle.PARGEN_TYPE_STEAM, 0), (ptype, flags)
    assert (time_t, prob, speed, qty) == (0, 0, 400, 50), (time_t, prob, speed, qty)
    print("    PARGENDA: typ, flags, czas, szansa, szybkosc, ilosc")


@test(order=170)
def test_particle_presets_carry_the_retail_sound():
    """Each emitter type ships with the sound combination retail uses most.

    Sparks are a one-shot crackle at 5/15 m, steam a loop with no pitch shift,
    smoke the same loop pitched down to 63 and -640, fire a low roar out to
    30 m. The applier itself is exercised by the preset operators, which need
    the game's sound directory -- this pins the table they read.
    """
    placeables = load_package_module("placeables")
    expected = {
        "0": ("sparks.wav", 5.0, 15.0, 127, 0, False),
        "1": ("edsteam.wav", 5.555, 16.666, 127, 0, True),
        "2": ("edsteam.wav", 5.0, 20.0, 63, -640, True),
        "3": ("fireroar.wav", 5.0, 30.0, 127, 0, True),
    }
    for kind, values in expected.items():
        entry = placeables.PARGEN_DEFAULTS[kind]
        found = (entry["sound"], entry["inner"], entry["outer"],
                 entry["volume"], entry["pitch"], entry["loop"])
        assert found == values, (kind, found)
    print("    4 presety: sparks/edsteam/edsteam/fireroar z wartosciami retail")

    """INDSOUND has held `max_volume` and `pitch` all along; the panel did not.

    `Indexed_Sound_Chunk::fill_data_block` (`SNDCHUNK.CPP:288-300`) writes the
    index, the padded name, then inner, outer, volume, pitch, flags and the
    extra array, and the engine copies both values into its sound table
    (`Projload.cpp:501-502`). Retail tunes emitter sounds per emitter, which is
    why the two fields belong in the panel.
    """
    particle = load_package_module("rif.chunks.particle")
    emitter = particle.ParticleGenerator(
        name="Steam", position=(0, 0, 0), sound_name="steamrelease01.wav",
        sound_inner_mm=1250, sound_outer_mm=18750, sound_volume=50,
        sound_pitch=384, sound_loop=True)

    chunk = emitter.chunk()
    assert chunk.sound is not None, "the emitter lost its sound"
    payload = chunk.sound.payload()
    index = struct.unpack_from("<i", payload, 0)[0]
    name = payload[4:].split(b"\x00")[0].decode("latin-1")
    position = 4 + ((len(name) + 4) & ~3)
    inner, outer, volume, pitch, flags = struct.unpack_from(
        "<5i", payload, position)
    assert index == 0, index
    assert name == "steamrelease01.wav", name
    assert (inner, outer) == (1250, 18750), (inner, outer)
    assert volume == 50, volume
    assert pitch == 384, pitch
    assert flags & 1, "the loop flag must survive"
    print("    INDSOUND: volume 50, pitch 384, 1250/18750 mm")

    """Three slots, one chunk each, and only the loop is flagged as a loop.

    `setup_track_sound` sorts the chunks by `index` (`Objsetup.cpp:174-185`):
    0 loops while the track moves, 1 plays at the start, 2 at the end. The
    layout is `OBCHUNK.CPP:1318-1347`: six integers, then the padded name.
    """
    builder = load_package_module("rif.builder")

    # The slot names are enum properties, and their items come from the game's
    # sound library, which a factory-startup run does not have. The builder only
    # reads attributes, so a stand-in carries them just as well.
    class Stand_in:
        pass

    fan = Stand_in()
    fan.rif_track_enabled = True
    fan.rif_track_sound_start = "lift_start.wav"
    fan.rif_track_sound_loop = "FAN1.WAV"
    fan.rif_track_sound_end = "lift_end.wav"
    fan.rif_track_sound_volume = 127
    fan.rif_track_sound_inner = 0.5   # half of Outer Range (10 m) = 5 m
    fan.rif_track_sound_outer = 10.0

    chunks = builder._track_sounds_for(fan)
    assert len(chunks) == 3, len(chunks)
    by_index = {}
    for chunk in chunks:
        payload = chunk.payload()
        inner, outer, volume, pitch, flags, index = struct.unpack_from(
            "<6i", payload, 0)
        name = payload[24:].split(b"\x00")[0].decode("latin-1")
        by_index[index] = (inner, outer, volume, pitch, flags, name)
    assert set(by_index) == {0, 1, 2}, by_index
    loop = by_index[0]
    assert loop[5] == "FAN1.WAV", loop
    assert loop[4] & 1, "the loop sound must carry the loop flag"
    assert not by_index[1][4] & 1, "a start sound never loops"
    assert not by_index[2][4] & 1, "an end sound never loops"
    assert loop[:4] == (5000, 10000, 127, 0), loop[:4]

    # No name, no chunk: an empty slot must stay out of the file.
    fan.rif_track_sound_start = ""
    assert len(builder._track_sounds_for(fan)) == 2
    print("    3 sloty: index 0/1/2, petla tylko na 0, 5000/10000 mm, 127")

    """Track plus destruction is strategy 80, not a SimpleObject.

    `TrackDestructStrategy` (`Strachnk.hpp:795-805`) is a track with an
    `integrity`, a `target_request` and a `targetID`: the object drives its track
    and can be shot until it breaks. Retail's six moving props are exactly this
    -- a rolling barrel, a locker door (five hits), a flywheel, dropships.
    """
    _ensure_track_properties()
    _ensure_module_stub_properties()
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    box = _cubes_at([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
    moving, target = box
    moving.rif_track_enabled = True
    moving.rif_destructible = True
    moving.rif_integrity = 5
    moving.rif_trigger_on_destroy = True
    moving.rif_trigger_target = target
    moving.rif_trigger_state = True

    chunk = builder._placed_object_strategy(moving)
    payload = chunk.payload()
    assert len(payload) == 48, len(payload)
    assert struct.unpack_from("<i", payload, 8)[0] == 80
    assert struct.unpack_from("<i", payload, 32)[0] == 5, "integrity"
    assert struct.unpack_from("<i", payload, 36)[0] == 1, "target request"
    assert struct.unpack_from("<Q", payload, 40)[0] != 0, "target id"

    # Without any destruction setting the same object is a plain track.
    moving.rif_destructible = False
    moving.rif_trigger_on_destroy = False
    plain = builder._placed_object_strategy(moving).payload()
    assert struct.unpack_from("<i", plain, 8)[0] == 72, "should be StratTrack"
    print("    ruchomy + niszczalny = 80, sam track = 72")


@test(order=171)
def test_particle_inner_is_a_fraction_of_outer():
    """The emitter's Inner is a 0..1 fraction of Outer, like the Sound object.

    The chunk still holds two millimetre distances, so the conversion has to
    happen on export. Clamping matters for scenes saved while Inner was a
    metre distance: without it such a value would push the full-volume radius
    past Outer.
    """
    operators = load_operators()

    class Settings:
        pass

    settings = Settings()
    settings.particle_sound_outer = 20.0
    settings.particle_sound_inner = 0.25
    assert operators._particle_sound_mm(settings) == (5000, 20000)

    settings.particle_sound_outer = 18.75
    settings.particle_sound_inner = 0.0
    assert operators._particle_sound_mm(settings) == (0, 18750)

    settings.particle_sound_inner = 1.0
    assert operators._particle_sound_mm(settings) == (18750, 18750)

    settings.particle_sound_inner = 5.0
    assert operators._particle_sound_mm(settings) == (18750, 18750)

    placeables = load_package_module("placeables")
    for kind, chosen in placeables.PARGEN_DEFAULTS.items():
        settings.particle_sound_outer = chosen["outer"]
        settings.particle_sound_inner = chosen["inner"] / chosen["outer"]
        assert operators._particle_sound_mm(settings)[0] == int(
            round(chosen["inner"] * 1000.0)), kind
    print("    Inner 0..1 x Outer -> mm; stare metry sa przycinane")
