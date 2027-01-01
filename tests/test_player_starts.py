"""Player start export and provenance tests."""


from tests.tests_functions_library import (
    MP_SPAWN_FLAGS,
    _clear_scene,
    _find_chunk,
    _make_cube,
    _read_i32,
    bpy,
    build_rif_level,
    load_operators,
    load_package_module,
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
