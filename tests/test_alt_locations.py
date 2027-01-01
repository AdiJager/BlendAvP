"""Alternate location chunk and availability tests."""


from tests.tests_functions_library import (
    _chunk_payload,
    _cubes_at,
    _ensure_alt_properties,
    bpy,
    build_rif_level,
    load_package_module,
    struct,
    test,
)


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
