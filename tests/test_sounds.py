"""Fragment, emitter, track sound, and sound target ID tests."""


from tests.tests_functions_library import (
    _cubes_at,
    _ensure_fragment_sound_property,
    _ensure_module_stub_properties,
    _ensure_track_properties,
    _ensure_trigger_properties,
    _read_i32,
    _register_test_classes,
    _unregister_test_classes,
    bpy,
    build_rif_level,
    load_operators,
    load_package_module,
    struct,
    test,
)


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
