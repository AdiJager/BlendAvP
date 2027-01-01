"""ADJMDLEP adjacency, entry points, contact, and grazing tests."""


from tests.tests_functions_library import (
    _adjmdlep_entries,
    _all_chunk_payloads,
    _cubes_at,
    _vmdarray_peers,
    bpy,
    build_rif_level,
    struct,
    test,
)


@test(order=135)
def test_adjmdlep_links_modules_that_share_a_wall():
    """Abutting modules become neighbours, with an entry point on the seam.

    `ADJMDLEP` is the AI graph, separate from visibility. Without it NPCs have
    no path anywhere, which is the second half of why generators produced
    nothing: the chunk used to be written empty.
    """
    # Unit cubes at 0 and 1 m: their boxes meet at x = 0.5 m.
    first, second = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    data = build_rif_level([first, second], "lvl")
    entries = _adjmdlep_entries(data)
    assert len(entries) == 2, entries
    for index, listed in enumerate(entries):
        peers = [peer for peer, _flags, _point in listed]
        other = 1 - index
        assert other in peers, f"module {index} did not link to {other}: {listed}"
    # The point is a place in the world and must land INSIDE the peer. The loader
    # subtracts the peer's position from it (`Projload.cpp:2604`), so writing it
    # already relative takes that away twice.
    # Two unit cubes centred 1 m apart abut at x = 500 mm, and a point exactly
    # on that plane is in the wall: an NPC sent there walks into masonry and
    # stops, which is what happened before the clamp existed.
    peer, flags, point = entries[0][0]
    assert peer == 1, entries[0]
    assert flags == 0, f"a plain link carries no flags, got {flags}"
    # Arrival is 100 mm inside cube B, whose origin is at (1000, 0, 0) mm. The
    # margin is IntEng's: step 7 of `FUN_00402ae0` puts the coordinate 100 beyond
    # the main module's innermost point on the side the peer lies, and that value
    # is what 95 % of the stock entry points agree with.
    assert point == (600, 0, 0), point  # cube B spans 500..1500 mm in x
    print(f"    przybycie do B: {point} mm (wewnatrz bryly B)")


@test(order=136)
def test_a_creature_arrives_in_a_module_far_from_its_own_origin():
    """The arrival is right wherever the mesh stands from its object's origin.

    Does what the loader does (`Projload.cpp:2604`: point minus the module's
    place) and what a creature does with the result (plus the place again), for
    a shaft modelled 137 m away from its origin beside an ordinary room.
    """
    for middle, away in (((100.0, 0.0, 0.0), 137.0), ((100.0, 0.0, 0.0), 0.0),
                         ((0.0, 0.0, 0.0), 137.0)):
        room, shaft = _cubes_at([(middle[0] - 1.0, 0.0, 0.0),
                                 (middle[0] - away, 0.0, 0.0)])
        for vertex in shaft.data.vertices:
            vertex.co.x += away
        bpy.context.view_layer.update()
        data = build_rif_level([room, shaft], "lvl")
        places = [struct.unpack_from("<3i", payload, 20)
                  for payload in _all_chunk_payloads(data, "OBJHEAD1")]
        (peer, _flags, point), = _adjmdlep_entries(data)[0]
        loaded = [p - q for p, q in zip(point, places[peer])]
        arrival = [p + q for p, q in zip(loaded, places[peer])]
        # 100 mm past the wall between them, as for any other module.
        wanted = middle[0] * 1000 - 400
        print(f"    module at {middle[0]:.0f} m, mesh {away:.0f} m from its "
              f"origin: arrives at x = {arrival[0]}")
        assert arrival == [wanted, 0, 0], (middle, away, arrival)


@test(order=137)
def test_a_way_straight_up_is_for_aliens_only():
    """Modules above each other get flag 0x8, modules side by side do not.

    The loader reads it as `alien_only` (`Projload.cpp:2452`). Without it a
    marine or predator is sent up the shaft.
    """
    low, beside, above = _cubes_at(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)])
    entries = _adjmdlep_entries(build_rif_level([low, beside, above], "lvl"))
    flags = {(index, peer): value for index, listed in enumerate(entries)
             for peer, value, _point in listed}
    print(f"    {flags}")
    assert flags[0, 1] == flags[1, 0] == 0, flags
    assert flags[0, 2] == flags[2, 0] == 0x8, flags


@test(order=138)
def test_adjmdlep_leaves_out_what_is_not_a_module():
    """A pickup in a room is no neighbour: entry points lead to modules only.

    The loader skips an entry that names no module (`Projload.cpp:2425-2427`),
    so such an entry does nothing in the game and has no place in the file.
    """
    # Two rooms that share a wall, and a small box inside the first one, as a
    # mapper places a pickup.
    first, second, pickup = _cubes_at(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 0.0)])
    pickup.scale = (0.2, 0.2, 0.2)
    pickup.rif_object_type = "SIMPLE_OBJECT"
    bpy.context.view_layer.update()
    data = build_rif_level([first, second, pickup], "lvl")
    entries = _adjmdlep_entries(data)
    # The pickup carries no list of its own, and neither room lists it.
    peers = [[peer for peer, _flags, _point in listed] for listed in entries]
    assert peers == [[1], [0]], peers
    # Nor is it drawn from a room when the builder is handed a tree in which
    # it is that room's child: a placed object has no parent in the file.
    data = build_rif_level([first, second, pickup], "lvl",
                           hierarchy={pickup.name: first.name,
                                      second.name: first.name})
    assert _vmdarray_peers(data) == [[1], [0]], _vmdarray_peers(data)


@test(order=141)
def test_entry_point_lands_inside_the_peer():
    """The algorithm puts the point a margin inside the module being entered.

    A port of IntEng's `FUN_00402ae0`, validated against the stock levels: flags
    agree on 99 to 100 % of their entry points and the point itself on 95 to 97 %
    of the levels that carry no AI groups.
    """
    from rif.entry_points import EntryModule, compute_entry_point

    # Two 1 m cubes centred on x = 0 and x = 2000 mm, so they do NOT touch: the
    # gap has to be reported rather than turned into a link.
    left = EntryModule(place=(0, 0, 0), min_extent=(-500, -500, -500),
                       max_extent=(500, 500, 500))
    right = EntryModule(place=(2000, 0, 0), min_extent=(-500, -500, -500),
                        max_extent=(500, 500, 500))
    apart = compute_entry_point(left, right, floor_below=0.0)
    assert apart.warned_no_touch, "a 1000 mm gap is not a passage"

    # Abutting: they share the plane at x = 500 mm.
    near = EntryModule(place=(1000, 0, 0), min_extent=(-500, -500, -500),
                       max_extent=(500, 500, 500))
    touching = compute_entry_point(left, near, floor_below=0.0)
    assert not touching.warned_no_touch, "the cubes abut, so they touch"
    assert touching.axis == 0, f"the way through is x, got {touching.axis}"
    assert touching.point == (600, 0, 0), touching.point
    assert not touching.failed_to_place, "the point must land in the peer"

    # A point already marked as set by hand is left alone.
    kept = compute_entry_point(left, near, flags_in=0x1, point_in=(7, 8, 9),
                               floor_below=0.0)
    assert kept.point == (7, 8, 9), kept.point
    assert kept.flags & 0x1, "the flag survives"


@test(order=142)
def test_adjmdlep_ignores_geometry_that_only_grazes():
    """Edge and corner contacts are not passages.

    Two modules that touch along a line share no walkable opening, and linking
    them would let an NPC path through a wall.
    """
    # Offset diagonally: the boxes then meet along one axis only.
    first, corner = _cubes_at([(0.0, 0.0, 0.0), (1.0, 1.0, 0.0)])
    data = build_rif_level([first, corner], "lvl")
    for index, listed in enumerate(_adjmdlep_entries(data)):
        assert not listed, (
            f"module {index} linked across a corner contact: {listed}")

    # A module far away must not link either.
    near, far = _cubes_at([(0.0, 0.0, 0.0), (20.0, 0.0, 0.0)])
    data = build_rif_level([near, far], "lvl")
    for entries in _adjmdlep_entries(data):
        assert not entries, entries
