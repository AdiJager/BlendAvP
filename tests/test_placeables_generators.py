"""Player starts, placeables, generators, and alternate locations."""


from tests.tests_functions_library import (
    MP_SPAWN_FLAGS,
    NPC_FLAGS,
    _all_chunk_payloads,
    _chunk_payload,
    _clear_scene,
    _cubes_at,
    _ensure_alt_properties,
    _find_chunk,
    _make_cube,
    _read_i32,
    bpy,
    build_rif_level,
    load_operators,
    load_package_module,
    struct,
    test,
)


@test(order=70)
def test_player_spawn_reaches_the_file():
    """A spawn spec becomes an AVPGENER inside REBENVDT > SPECLOBJ."""
    obj = _make_cube()
    spawn = {"location": (1000, 2000, 3000), "name": "gen1",
             "orientation": 0, "type": 0, "flags": MP_SPAWN_FLAGS}
    data = build_rif_level([obj], "lvl", spawns=[spawn])
    idx, size = _find_chunk(data, "AVPGENER")
    assert idx > 0, "AVPGENER missing when a spawn is given"
    # Location is already in RIF millimetres and must be written verbatim:
    # converting it again here is the bug that once put every light at 0,0,0.
    assert _read_i32(data, idx + 12) == 1000, "x not written verbatim"
    assert _read_i32(data, idx + 16) == 2000, "y not written verbatim"
    assert _read_i32(data, idx + 20) == 3000, "z not written verbatim"
    # Payload layout: 0 location, 12 orientation, 16 type, 20 flags, 24 the four
    # bytes, 28 name. The chunk header adds 12, so flags sit at idx + 32.
    assert _read_i32(data, idx + 28) == 0, "type should be 0 for a spawn"
    assert _read_i32(data, idx + 32) == MP_SPAWN_FLAGS, "flags changed"
    # Payload is round_up_to_4(29 + len(name)): 36 for a four-character name,
    # plus the 12-byte header. The name is padded, not truncated.
    assert size == 48, f"chunk size should be 48, got {size}"


@test(order=71)
def test_spawn_orientation_is_masked_to_twelve_bits():
    """Only 12 bits of orientation survive, as the engine loads them."""
    obj = _make_cube()
    data = build_rif_level(
        [obj], "lvl",
        spawns=[{"location": (0, 0, 0), "name": "g", "orientation": 4096 + 17,
                 "type": 0, "flags": MP_SPAWN_FLAGS}])
    idx, _size = _find_chunk(data, "AVPGENER")
    assert _read_i32(data, idx + 24) == 17, "orientation was not masked"


@test(order=72)
def test_generator_names_are_made_unique():
    """Duplicate names would cross-link AVPGENEX, so they must be fixed.

    The engine matches a generator's extra data by comparing this string, so two
    identical names would attach the wrong settings — or none.
    """
    obj = _make_cube()
    spawns = [{"location": (0, 0, 0), "name": "same", "orientation": 0,
               "type": 1, "flags": NPC_FLAGS},
              {"location": (0, 0, 0), "name": "same", "orientation": 0,
               "type": 1, "flags": NPC_FLAGS}]
    data = build_rif_level([obj], "lvl", spawns=spawns)
    names = []
    for payload in _all_chunk_payloads(data, "AVPGENER"):
        names.append(payload[28:].split(b"\x00")[0])
    assert len(names) == 2, names
    assert len(set(names)) == 2, f"names are not unique: {names}"


@test(order=73)
def test_global_generator_written_for_npc_generators():
    """GLOGENDC appears, directly under REBENVDT, whenever NPCs can spawn.

    It is not decoration: every retail level with non-zero alien weights also
    carries this chunk, and without a budget the engine has nothing to spawn.
    """
    obj = _make_cube()
    npc = {"location": (0, 0, 0), "name": "gen1", "orientation": 0,
           "type": 1, "flags": NPC_FLAGS}
    data = build_rif_level([obj], "lvl", spawns=[npc])
    idx, size = _find_chunk(data, "GLOGENDC")
    assert idx > 0, "GLOGENDC missing for a level with an NPC generator"
    assert size == 40, f"GLOGENDC size should be 40 (12+28), got {size}"


@test(order=74)
def test_player_spawns_alone_need_no_global_generator():
    """A level of nothing but player spawns must not gain a GLOGENDC.

    The engine places players itself, so a budget would be dead weight — and
    adding one silently would make the exporter's own test files differ from
    what the user placed.
    """
    obj = _make_cube()
    spawn = {"location": (0, 0, 0), "name": "gen1", "orientation": 0,
             "type": 0, "flags": MP_SPAWN_FLAGS}
    data = build_rif_level([obj], "lvl", spawns=[spawn])
    assert _find_chunk(data, "AVPGENER")[0] > 0, "the spawn itself is missing"
    assert _find_chunk(data, "GLOGENDC")[0] < 0, \
        "player spawns must not force a GLOGENDC"


@test(order=75)
def test_global_generator_defaults_match_retail():
    """The default budget is the commonest retail combination."""
    obj = _make_cube()
    npc = {"location": (0, 0, 0), "name": "gen1", "orientation": 0,
           "type": 1, "flags": NPC_FLAGS}
    data = build_rif_level([obj], "lvl", spawns=[npc])
    idx, _size = _find_chunk(data, "GLOGENDC")
    fields = [_read_i32(data, idx + 12 + 4 * i) for i in range(7)]
    enemy, max_npcs, per_minute, accel, hive, spare1, spare2 = fields
    assert enemy == 0, f"default should be aliens, got {enemy}"
    assert max_npcs == 25, f"MaxNPCSOnLevel default is {max_npcs}"
    assert per_minute == 4, f"NPCSPerMinute default is {per_minute}"
    assert accel == 2, f"NPCAcceleration default is {accel}"
    assert hive == 32000, f"HiveStateChangeTime default is {hive}"
    assert (spare1, spare2) == (0, 0), "spares must stay zero"


@test(order=76)
def test_global_generator_can_be_suppressed_and_overridden():
    """`False` omits the chunk; a dict overrides individual fields."""
    obj = _make_cube()
    npc = {"location": (0, 0, 0), "name": "gen1", "orientation": 0,
           "type": 1, "flags": NPC_FLAGS}

    data = build_rif_level([obj], "lvl", spawns=[npc],
                           global_generator=False)
    assert _find_chunk(data, "GLOGENDC")[0] < 0, \
        "an explicit False must suppress the chunk"

    data = build_rif_level([obj], "lvl", spawns=[npc],
                           global_generator={"max_npcs": 40,
                                             "enemy_generated": 1})
    idx, _size = _find_chunk(data, "GLOGENDC")
    assert _read_i32(data, idx + 12) == 1, "enemy_generated override ignored"
    assert _read_i32(data, idx + 16) == 40, "max_npcs override ignored"


@test(order=82)
def test_generator_weights_reach_the_file():
    """A weighted generator gains AVPGENEX > AVPGENNM + GENEXSET.

    The mixed generator was inert in game because ADVANCEDGENERATOR was set but
    the extended settings were never written. This checks the whole chain: the
    extra chunk exists, it sits beside its generator in SPECLOBJ, its name
    matches, and the weights land in the right slots.
    """
    obj = _make_cube()
    spec = {"location": (0, 0, 0), "name": "mixed", "orientation": 0,
            "type": 0, "flags": 0x08003801,
            "weights": {"Alien_Wt": 3, "PredAlien_Wt": 1,
                        "Praetorian_Wt": 0}}
    data = build_rif_level([obj], "lvl", spawns=[spec])

    idx, size = _find_chunk(data, "AVPGENEX")
    assert idx > 0, "AVPGENEX missing for a generator with weights"
    # 12 header + [12 + 8 name] + [12 + 84 settings]. `_find_chunk` reports the
    # whole chunk, so the AVPGENEX header is included; the payload alone is 116.
    assert size == 128, f"AVPGENEX should be 128 bytes for 'mixed', got {size}"

    payload = _chunk_payload(data, "GENEXSET")
    assert payload is not None, "GENEXSET missing inside AVPGENEX"
    # Header: 2x i32, 4x u8, 2x i32 = 20 bytes, then data_size and 15 weights.
    assert len(payload) == 84, f"GENEXSET must be 84 bytes, got {len(payload)}"
    rate, increase = struct.unpack_from("<2i", payload, 0)
    assert (rate, increase) == (0, 0), (rate, increase)
    limit = payload[8]
    assert limit == 0, limit
    data_size = struct.unpack_from("<i", payload, 20)[0]
    assert data_size == 64, f"weights.data_size must be 64, got {data_size}"
    weights = struct.unpack_from("<15i", payload, 24)
    assert weights[11] == 3, f"Alien_Wt should be 3, got {weights[11]}"
    assert weights[12] == 1, f"PredAlien_Wt should be 1, got {weights[12]}"
    assert weights[13] == 0, f"Praetorian_Wt should be 0, got {weights[13]}"
    assert sum(weights) == 4, "the weights must sum to the roll total"

    names = _chunk_payload(data, "AVPGENNM")
    assert names is not None, "AVPGENNM missing"
    assert names.split(b"\x00")[0] == b"mixed", \
        "the name chunk must match the generator, or the engine links nothing"


@test(order=83)
def test_extra_chunk_follows_a_deduplicated_name():
    """AVPGENEX must carry the name actually written, not the requested one.

    The engine links extra data by string comparison, so a generator renamed to
    avoid a collision needs its settings renamed with it. Otherwise the two
    halves disagree and the weights are silently dropped.
    """
    obj = _make_cube()
    spawns = [{"location": (0, 0, 0), "name": "same", "orientation": 0,
               "type": 0, "flags": 0x08003801,
               "weights": {"Alien_Wt": 1}},
              {"location": (0, 0, 0), "name": "same", "orientation": 0,
               "type": 0, "flags": 0x08003801,
               "weights": {"Alien_Wt": 2}}]
    data = build_rif_level([obj], "lvl", spawns=spawns)

    generator_names = []
    for payload in _all_chunk_payloads(data, "AVPGENER"):
        generator_names.append(payload[28:].split(b"\x00")[0])
    extra_names = []
    for payload in _all_chunk_payloads(data, "AVPGENNM"):
        extra_names.append(payload.split(b"\x00")[0])
    assert len(generator_names) == 2, generator_names
    assert len(extra_names) == 2, extra_names
    assert sorted(generator_names) == sorted(extra_names), (
        f"generators {generator_names} and their extra data {extra_names} "
        "do not line up")


@test(order=84)
def test_plain_generator_gets_no_extra_chunk():
    """A fixed NPC generator must not gain an AVPGENEX.

    Retail writes 614 of its 1064 fixed-NPC generators as a bare AVPGENER, and
    the drone that worked in game was exactly that. Adding settings would set
    ADVANCEDGENERATOR and change which code path the engine takes.
    """
    obj = _make_cube()
    npc = {"location": (0, 0, 0), "name": "drone", "orientation": 0,
           "type": 1, "flags": 0x00003801}
    data = build_rif_level([obj], "lvl", spawns=[npc])
    assert _find_chunk(data, "AVPGENER")[0] > 0, "the generator is missing"
    assert _find_chunk(data, "AVPGENEX")[0] < 0, \
        "a fixed-NPC generator must stay a bare AVPGENER"
    assert _find_chunk(data, "GENEXSET")[0] < 0, \
        "a fixed-NPC generator must carry no weights"


@test(order=85)
def test_zero_weight_generator_still_writes_settings():
    """All-zero weights are a real setup, not an omission.

    They mean "use the level's default creature", and the engine can only reach
    that fallback if the extended settings chunk exists. Dropping it when the
    total is zero would break the Default Enemy Generator.
    """
    obj = _make_cube()
    spec = {"location": (0, 0, 0), "name": "default", "orientation": 0,
            "type": 0, "flags": 0x08003801,
            "weights": {"Alien_Wt": 0, "PredAlien_Wt": 0,
                        "Praetorian_Wt": 0}}
    data = build_rif_level([obj], "lvl", spawns=[spec])
    assert _find_chunk(data, "AVPGENEX")[0] > 0, \
        "the extra chunk is required even with no weights"
    payload = _chunk_payload(data, "GENEXSET")
    assert payload is not None, "GENEXSET missing"
    weights = struct.unpack_from("<15i", payload, 24)
    assert sum(weights) == 0, weights


@test(order=86)
def test_no_default_enemy_generator_entry():
    """The menu has one spawning generator, not two.

    `Default Enemy Generator` existed only as "a generator with no weights": the
    engine still honours that (`Objsetup.cpp:3105` falls back to GLOGENDC's
    creature when every weight is zero), but two menu entries that differ by a
    table the engine treats as optional made the choice look bigger than it is.
    A Mixed generator with all zeros is the same object.
    """
    placeables = load_package_module("placeables")
    kinds = {spec.kind for spec in placeables.PLACEABLES
             if spec.category == placeables.CAT_GENERATOR}
    assert placeables.KIND_DEFAULT_ENEMY not in kinds, (
        "the Default Enemy Generator entry is still in the menu")
    assert placeables.KIND_WEIGHTED in kinds, "the spawning generator went missing"


@test(order=87)
def test_global_generator_panel_fields_reach_the_chunk():
    """The placed marker's budget fields must be what lands in GLOGENDC.

    The panel used to show a static note with no fields at all, so the level's
    NPC cap and rate could not be set from Blender even though the chunk
    supports them.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    # The group carries a collection of switch targets, and Blender will not
    # build it unless the target group is registered first.
    bpy.utils.register_class(placeables.RIF_SwitchTarget)
    bpy.utils.register_class(group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    holder = None
    try:
        # The cube comes first: `_make_cube` clears the scene, which would take
        # the marker with it.
        cube = _make_cube()
        holder = bpy.data.objects.new("GlobalGen", None)
        bpy.context.collection.objects.link(holder)
        # Both must be set: the marker property is what the collector finds the
        # object by, the group field is what it reads. The menu operator sets
        # both together, so a divergence here would be a test artefact.
        holder[placeables.PLACEABLE_PROP] = placeables.KIND_GLOBAL_GENERATOR
        holder.rif_placeable.kind = placeables.KIND_GLOBAL_GENERATOR
        holder.rif_placeable.max_npcs = 7
        holder.rif_placeable.npcs_per_minute = 30
        holder.rif_placeable.npc_acceleration = 5
        holder.rif_placeable.hive_state_change_time = 1000
        holder.rif_placeable.enemy_kind = "marines"

        # The operator reads the marker off the scene, so it must be the active
        # object for `_collect_global_generator` to find the settings.
        bpy.context.view_layer.objects.active = holder
        operators = load_operators()
        overrides = operators._collect_global_generator(bpy.context)
        assert overrides is not None, "the marker was not collected"
        assert overrides["max_npcs"] == 7, overrides
        assert overrides["npcs_per_minute"] == 30, overrides
        assert overrides["enemy_generated"] == 1, \
            "marines must map to EnemyGenerated = 1"

        cube = _make_cube()
        data = build_rif_level([cube], "lvl", spawns=[{
            "location": (0, 0, 0), "name": "gen1", "orientation": 0,
            "type": 1, "flags": NPC_FLAGS}],
            global_generator=overrides)
        idx, _size = _find_chunk(data, "GLOGENDC")
        assert idx > 0, "GLOGENDC missing"
        fields = [_read_i32(data, idx + 12 + 4 * i) for i in range(7)]
        assert fields[0] == 1, f"enemy_generated is {fields[0]}, expected 1"
        assert fields[1] == 7, f"MaxNPCSOnLevel is {fields[1]}, expected 7"
        assert fields[2] == 30, f"NPCSPerMinute is {fields[2]}, expected 30"
        assert fields[4] == 1000, f"HiveStateChangeTime is {fields[4]}"
    finally:
        try:
            if holder is not None:
                bpy.data.objects.remove(holder, do_unlink=True)
        except (ReferenceError, RuntimeError):
            pass
        del bpy.types.Object.rif_placeable
        bpy.utils.unregister_class(group)
        bpy.utils.unregister_class(placeables.RIF_SwitchTarget)


@test(order=89)
def test_player_start_comes_only_from_a_placed_object():
    """The spawn must come from a Player Start object, and from nothing else.

    Three settings used to describe this one point, resolved in an order where
    the default shadowed the coordinate fields. The check that matters is that
    removing them left exactly one source.
    """
    operators = load_operators()
    placeables = load_package_module("placeables")

    _clear_scene()
    assert operators._resolve_player_start(bpy.context) is None, \
        "an empty scene must yield no player start"

    marker = bpy.data.objects.new("PlayerStart", None)
    bpy.context.collection.objects.link(marker)
    marker[operators.MARKER_PROP] = operators.PLAYER_START_MARKER
    marker.location = (1.5, 2.5, 3.5)
    # The resolver reads matrix_world, which background mode does not recompute
    # on its own, so without this it sees the position from before the line
    # above. Every other test that reads a world transform does the same.
    bpy.context.view_layer.update()
    found = operators._resolve_player_start(bpy.context)
    assert found == (1.5, 2.5, 3.5), found
    assert placeables.PLAYER_START_MARKER == operators.PLAYER_START_MARKER, \
        "the marker string must agree between the menu and the exporter"


@test(order=184)
def test_an_alternate_location_chunk_holds_its_places():
    """ALTLOCAT is a header and 36 bytes per place, with the orientation as floats.

    `Object_Alternate_Locations_Chunk::fill_data_block` (`OBCHUNK.CPP:1389`)
    writes the group, a spare, the count, then records of a millimetre position,
    a float quaternion and two spares. The orientation is the conjugate of the
    rotation, as everywhere in the file.
    """
    alt = load_package_module("rif.chunks.alt_locations")
    chunk = alt.AlternateLocationsChunk(
        group=7,
        locations=[((1000, 2000, 3000), (0.0, 0.0, 0.0, 1.0)),
                   ((-4000, 500, 6000), (0.0, 0.0, 1.0, 0.0))])

    payload = chunk.payload()
    assert len(payload) == 12 + 36 * 2, len(payload)
    group, spare2, count = struct.unpack_from("<3i", payload, 0)
    assert (group, spare2, count) == (7, 0, 2), (group, spare2, count)
    position = struct.unpack_from("<3i", payload, 12)
    orientation = struct.unpack_from("<4f", payload, 24)
    spare = struct.unpack_from("<2i", payload, 40)
    assert position == (1000, 2000, 3000), position
    assert orientation == (0.0, 0.0, 0.0, 1.0), orientation
    assert spare == (0, 0), spare
    second = struct.unpack_from("<3i", payload, 12 + 36)
    assert second == (-4000, 500, 6000), second
    print("    ALTLOCAT: 12 + 36 x 2, pozycja i quat float")


@test(order=185)
def test_two_markers_write_altlocat_under_the_placed_object():
    """Two marker children become an ALTLOCAT child of the object, numbered in order.

    The chunk belongs to the object: `add_newsimpleobject` looks it up there
    (`Objsetup.cpp:2181`). A single marker writes nothing, because the engine
    returns before reading a list shorter than two (`:358`), and the marker's
    own position is what reaches the file -- the object's is replaced at load.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    owner = _cubes_at([(0.0, 0.0, 0.0)])[0]
    owner.rif_object_type = "SIMPLE_OBJECT"
    owner.rif_alt_group = 2

    # Names decide the order, and the second one is deliberately "Alt 10": a
    # plain string sort would put it before "Alt 2" and the roll would index a
    # list the author did not see in that order.
    for x, name in ((4.0, "Alt 2"), (-6.0, "Alt 10")):
        marker = bpy.data.objects.new(name, None)
        marker[placeables.PLACEABLE_PROP] = placeables.KIND_ALT_LOCATION
        bpy.context.collection.objects.link(marker)
        marker.parent = owner
        marker.matrix_parent_inverse.identity()
        marker.location = (x, 1.0, 0.5)
    bpy.context.view_layer.update()

    data = build_rif_level([owner], "lvl")
    payload = _chunk_payload(data, "ALTLOCAT")
    assert payload, "the object did not write ALTLOCAT"
    group, spare2, count = struct.unpack_from("<3i", payload, 0)
    assert (group, spare2, count) == (2, 0, 2), (group, spare2, count)
    # Blender (x, y, z) becomes RIF (x, -z, y) in millimetres.
    first = struct.unpack_from("<3i", payload, 12)
    second = struct.unpack_from("<3i", payload, 12 + 36)
    assert first == (4000, -500, 1000), first
    assert second == (-6000, -500, 1000), second
    print(f"    2 lokalizacje: {first} i {second}")

    # One marker is written as nothing at all: the engine ignores such a list.
    bpy.data.objects.remove(bpy.data.objects["Alt 2"], do_unlink=True)
    bpy.context.view_layer.update()
    assert not _chunk_payload(build_rif_level([owner], "lvl"), "ALTLOCAT"), \
        "a single location must not write a chunk"
    print("    1 lokalizacja: brak chunku")


@test(order=188)
def test_alt_locations_are_offered_only_where_they_work():
    """The panel promises the list only for the behaviours that read it.

    `add_fan`, `add_newsimpleobject` and the rest take separate paths, and only
    some pass the chunk on (`Objsetup.cpp:2083-3823`). A fan or a tracked object
    would drop the list silently, so it is not offered there.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")

    plain = _cubes_at([(0.0, 0.0, 0.0)])[0]
    plain.rif_object_type = "SIMPLE_OBJECT"
    assert placeables.alt_locations_supported(plain), "a plain object lost its list"

    plain.rif_module_fan = True
    assert not placeables.alt_locations_supported(plain), "a fan offered the list"
    plain.rif_module_fan = False

    plain.rif_track_enabled = True
    assert not placeables.alt_locations_supported(plain), \
        "a tracked object offered the list"
    plain.rif_track_enabled = False

    plain.rif_module_plat_lift = True
    assert not placeables.alt_locations_supported(plain), "a lift offered the list"
    print("    zwykly obiekt: tak; fan, track, winda: nie")
