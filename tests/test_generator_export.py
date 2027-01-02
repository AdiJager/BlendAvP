"""Generator names, weights, and export chunk tests."""


from tests.tests_functions_library import (
    NPC_FLAGS,
    _all_chunk_payloads,
    _chunk_payload,
    _find_chunk,
    _make_cube,
    build_rif_level,
    load_package_module,
    struct,
    test,
)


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
