"""Modules, visibility links, AI clusters, waypoints, and navigation."""


from tests.tests_functions_library import (
    Matrix,
    Vector,
    _adjmdlep_entries,
    _all_chunk_payloads,
    _cubes_at,
    _ensure_ai_master_property,
    _ensure_alt_properties,
    _ensure_anim_properties,
    _ensure_link_properties,
    _ensure_module_stub_properties,
    _make_cubes,
    _module_world_boxes,
    _vmdarray_peers,
    _waypoint_marker,
    bpy,
    build_rif_level,
    load_operators,
    load_package_module,
    struct,
    test,
)


@test(order=129)
def test_ai_cluster_master_is_a_name_and_a_dead_name_is_reported():
    """The master is stored by name, and a name that matches no module is an error.

    A name is what makes the field cheap -- the pointer's dropdown listed every object
    in the .blend and hung the viewport -- and a dead name is what it costs: the loader
    drops such a slave without a word, so the validator has to say it.
    """
    _ensure_module_stub_properties()
    first, second = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    operators = load_operators()

    second.rif_ai_master = first.name
    objs = operators._gather_meshes(bpy.context, False)
    problems = operators._ai_cluster_problems(bpy.context, objs)
    assert not problems, f"a valid cluster reported problems: {problems}"

    second.rif_ai_master = "Module_That_Was_Deleted"
    problems = operators._ai_cluster_problems(bpy.context, objs)
    assert any("Module_That_Was_Deleted" in problem for problem in problems), problems
    print(f"    martwa nazwa zgloszona: {problems[0][:60]}...")


@test(order=130)
def test_ai_master_chunk_is_a_flag():
    """The head of a cluster carries a payload-less AIMODMAS.

    `AI_Module_Master_Chunk::size_chunk()` returns 12 -- the header alone
    (`wpchunk.cpp:398-410`) -- so anything in the payload would be a made-up field.
    """
    member, head = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    member.rif_ai_master = head.name
    data = build_rif_level([member, head], "lvl")
    masters = _all_chunk_payloads(data, "AIMODMAS")
    assert len(masters) == 1, masters
    assert masters[0] == b"", f"AIMODMAS payload should be empty: {masters[0]!r}"
    print("    AIMODMAS: 12 B, pusty payload")


@test(order=131)
def test_ai_slave_names_the_master_index():
    """AIMODSLA holds the master's `index_num`, which is its place in the module list.

    The slave is first here, so an implementation that wrote its own index -- or the
    slave's position -- would write 0 and be caught.
    """
    member, head = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    member.rif_ai_master = head.name
    data = build_rif_level([member, head], "lvl")
    slaves = _all_chunk_payloads(data, "AIMODSLA")
    assert len(slaves) == 1, slaves
    assert len(slaves[0]) == 4, f"AIMODSLA payload is one int: {slaves[0]!r}"
    index = struct.unpack_from("<i", slaves[0], 0)[0]
    # The head was exported second, so its index_num is 1.
    assert index == 1, f"AIMODSLA should name the head at index 1, got {index}"
    print(f"    AIMODSLA nazywa mastera o indeksie {index}")


@test(order=132)
def test_ai_cluster_drops_entry_points_inside_it():
    """Two modules of one cluster get no entry point between them.

    The loader throws such an entry away (`Projload.cpp:2431`), so writing it would be
    bytes that can never be read. A third module outside the cluster must still be
    linked, or the filter would have been too eager.
    """
    # `outside` sits on the head's other face, so it touches the head and not the
    # member: a side-facing pair would touch neither, and an edge-on one may not
    # count as shared volume at all.
    first, second, outside = _cubes_at(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)])
    _ensure_ai_master_property()
    _ensure_anim_properties()
    _ensure_module_stub_properties()
    _ensure_link_properties()
    second.rif_ai_master = first.name
    data = build_rif_level([first, second, outside], "lvl")
    entries = _adjmdlep_entries(data)
    assert len(entries) == 3, entries
    by_module = {index: [peer for peer, _f, _p in listed]
                 for index, listed in enumerate(entries)}
    # 0 and 1 are one node: neither names the other, and the head still names 2.
    assert 1 not in by_module[0], f"entry point inside the cluster: {by_module}"
    assert 0 not in by_module[1], f"entry point inside the cluster: {by_module}"
    assert 2 in by_module[0], by_module
    print(f"    wpisy: {by_module}")


@test(order=133)
def test_ai_cluster_merges_waypoints_on_the_master():
    """The waypoints of both members end up in the master's chunk, and only there.

    A slave's own `WAYPOINT` is read and discarded (`Projload.cpp:2410`), which is how
    navigation disappears without a trace. Retail agrees: none of its 1711 slaves
    carries one, and 279 of its 285 masters do.
    """
    first, second = _cubes_at([(0.0, 0.0, 0.0), (1.2, 0.0, 0.0)])
    second.rif_ai_master = first.name
    _waypoint_marker("WP_A", (0.0, 0.0, 0.0))
    _waypoint_marker("WP_B", (1.2, 0.0, 0.0))
    operators = load_operators()
    specs, _orphaned, _rotated = operators._collect_waypoints(
        bpy.context, [first, second])
    assert set(specs) == {0}, f"only the head should own a chunk: {set(specs)}"
    assert len(specs[0]) == 2, f"both waypoints belong to the head: {specs[0]}"
    # The graph is rebuilt over the merged boxes, so both records exist and no link
    # points outside the list.
    for low, high, centre, flags, links in specs[0]:
        assert len(low) == 3 and len(high) == 3 and len(centre) == 3
        assert flags & 0x80000000, "the centre comes from the author"
        for index, _link_flags in links:
            assert 0 <= index < 2, f"link points outside the merged list: {index}"
    print(f"    master ma {len(specs[0])} waypointy, slav nie ma chunka")


@test(order=134)
def test_ai_cluster_refuses_a_slave_as_master():
    """A chain is reported, because the engine would drop the second link silently."""
    first, second, third = _cubes_at(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
    second.rif_ai_master = first.name
    third.rif_ai_master = second.name     # second is already a slave
    operators = load_operators()
    problems = operators._ai_cluster_problems(bpy.context, [first, second, third])
    assert any("itself a slave" in problem for problem in problems), problems
    print(f"    zgloszono: {problems[0][:60]}...")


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


@test(order=139)
def test_vmdarray_leaves_out_what_is_not_a_module():
    """A Simple Object is never in a module's list of drawn modules.

    Whatever the Link Mode: parented to the module, named in its Links list, or
    the nearest thing it touches. The loader skips an entry that names no
    module (`Projload.cpp:2336-2338`).
    """
    operators = load_operators()
    # "the crate alone": a Links list that names nothing but the crate. The
    # module then links to nothing, and the crate is not its parent either.
    for case in ("OUTLINER", "LIST", "AUTO", "the crate alone"):
        mode = "LIST" if case == "the crate alone" else case
        first, second, crate = _cubes_at(
            [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 0.0)])
        crate.scale = (0.2, 0.2, 0.2)
        crate.rif_object_type = "SIMPLE_OBJECT"
        _ensure_link_properties()
        if case == "OUTLINER":
            second.parent = first
            crate.parent = first
        elif case == "LIST":
            # The crate comes first in the list, the room second.
            for module, names in ((first, (crate.name, second.name)),
                                  (second, (first.name,))):
                for name in names:
                    module.rif_module_links.add().target_name = name
        elif case == "the crate alone":
            first.rif_module_links.add().target_name = crate.name
        bpy.context.view_layer.update()
        objs = operators._gather_meshes(bpy.context, False)
        assert objs == [first, second, crate], [obj.name for obj in objs]
        hierarchy = operators._build_hierarchy(objs, mode)
        if case == "LIST":
            # A module's parent is the first name in its list that is a module.
            assert hierarchy == {first.name: second.name,
                                 second.name: first.name}, hierarchy
        elif case == "the crate alone":
            assert hierarchy is None, hierarchy
        # The links themselves name modules only, which is what the validator
        # reads: a module linked to nothing but a crate is linked to nothing.
        visibility = operators._visibility_links(objs, mode)
        assert crate.name not in visibility, (case, visibility)
        assert not any(crate.name in linked
                       for linked in visibility.values()), (case, visibility)
        data = build_rif_level(
            objs, "lvl", hierarchy=hierarchy, visibility=visibility)
        peers = _vmdarray_peers(data)
        wanted = [[], []] if case == "the crate alone" else [[1], [0]]
        assert peers == wanted, (case, peers)


@test(order=140)
def test_auto_links_a_module_to_a_module_past_a_crate():
    """Under Auto a crate standing in a room does not take a real room's place.

    Auto gives each module one partner: the nearest thing before it in the
    export's order that it touches. A Simple Object inside the module is nearer
    than the room next door, and with it as the partner the two rooms were not
    linked at all, so neither was drawn from the other.
    """
    operators = load_operators()
    first, second, crate = _cubes_at(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    crate.scale = (0.2, 0.2, 0.2)
    crate.rif_object_type = "SIMPLE_OBJECT"
    # The export goes by name: the crate comes before the room it stands in.
    first.name, crate.name, second.name = "A", "Acrate", "B"
    bpy.context.view_layer.update()
    objs = operators._gather_meshes(bpy.context, False)
    assert objs == [first, crate, second], [obj.name for obj in objs]
    data = build_rif_level(
        objs, "lvl",
        hierarchy=operators._build_hierarchy(objs, "AUTO"),
        visibility=operators._visibility_links(objs, "AUTO"))
    # The two modules are objects 0 and 2, and each draws the other.
    assert _vmdarray_peers(data) == [[2], [0]], _vmdarray_peers(data)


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


@test(order=143)
def test_vmdarray_follows_the_outliner_hierarchy():
    """Parenting in the Outliner is the visibility graph.

    A module sees its parent and its children, and never itself.
    """
    objs = _make_cubes(3)
    data = build_rif_level(objs, "lvl", hierarchy={"Cube0": "Cube1",
                                                   "Cube2": "Cube1"})
    peers = _vmdarray_peers(data)
    assert len(peers) == 3, peers
    assert sorted(peers[0]) == [1], f"Cube0: {peers[0]}"
    assert sorted(peers[1]) == [0, 2], f"Cube1: {peers[1]}"
    assert sorted(peers[2]) == [1], f"Cube2: {peers[2]}"
    print(f"    hierarchia -> widocznosc: {peers}")


@test(order=144)
def test_module_never_lists_itself():
    """No module may list itself, which is what every retail module does.

    Across all 63 retail levels and 12,805 modules, not one lists itself. Our
    exporter used to put self first, and a module marked visible that way never
    receives a map, so it silently stops drawing. The engine marks the player's
    module on its own (MODULE.C:132).
    """
    objs = _make_cubes(3)
    data = build_rif_level(objs, "lvl", hierarchy={"Cube0": "Cube1",
                                                   "Cube2": "Cube1"})
    for index, listed in enumerate(_vmdarray_peers(data)):
        assert index not in listed, (
            f"module {index} lists itself: {listed}")


@test(order=145)
def test_unlinked_module_lists_nothing():
    """A module outside the tree sees nothing and renders only from inside.

    That is how a generator space stays out of sight, and it matches retail:
    the list holds other visible modules, never the module's own index.
    """
    objs = _make_cubes(3)
    data = build_rif_level(objs, "lvl", hierarchy={"Cube0": "Cube1"})
    peers = _vmdarray_peers(data)
    assert peers[2] == [], f"an unlinked module lists nothing: {peers[2]}"
    for index in (0, 1):
        assert 2 not in peers[index], (
            f"module {index} must not list the unlinked module: {peers[index]}")
    print(f"    modul niepodpiety nie wymienia nikogo: {peers}")


@test(order=146)
def test_no_hierarchy_leaves_every_module_with_no_list():
    """Without parenting no module names any other, so each draws alone.

    Exporting warns about it, because a level that used to draw in full would
    silently turn into single-room rendering.
    """
    objs = _make_cubes(3)
    data = build_rif_level(objs, "lvl")
    for index, listed in enumerate(_vmdarray_peers(data)):
        assert listed == [], (index, listed)


@test(order=147)
def test_parenting_does_not_move_modules():
    """The Outliner tree links visibility; it must not relocate geometry.

    Parenting changes an object's matrix_local, which is relative to its
    parent. Writing that as the module's world position puts the module
    somewhere else entirely, which is how Origin to Geometry on a parented
    object produced overlapping modules. Positions must come from
    matrix_world, so the exported boxes are identical with and without the
    tree.
    """
    objs = _make_cubes(3)
    positions = [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (4.0, 0.0, 0.0)]
    for obj, location in zip(objs, positions):
        obj.location = location
    bpy.context.view_layer.update()

    flat = _module_world_boxes(build_rif_level(objs, "lvl"))
    linked = _module_world_boxes(build_rif_level(
        objs, "lvl", hierarchy={"Cube0": "Cube1", "Cube2": "Cube1"}))
    assert flat == linked, (
        f"parenting moved geometry:\n  bez drzewa: {flat}\n  z drzewem : {linked}")


@test(order=148)
def test_parented_module_export_keeps_its_world_position():
    """A child object is placed by its world transform, not its local one.

    The parent sits away from the origin, so a module that used the local
    transform would land next to its parent instead of where it belongs.
    """
    parent, child = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0)])
    child.parent = parent
    bpy.context.view_layer.update()

    boxes = _module_world_boxes(build_rif_level([parent, child], "lvl"))
    # Cubes are 1 m across, so the child spans 3500..4500 mm in x.
    child_low = boxes[1][1]
    assert child_low[0] == 3500, (
        f"child must stay at its world position, got {child_low}")
    print(f"    dziecko na {boxes[1][0]} (swiat), nie przy rodzicielu")


@test(order=149)
def test_offcentre_mesh_is_recentred_into_the_retail_frame():
    """Geometry is stored around the origin, with the position in location.

    Retail always keeps shape vertices LOCAL and carries the module position in
    object_data.location. World-space vertices with a zero location make the
    engine read m_world as the world origin for every module, which is what
    stops a module drawing. The world box must not move.
    """
    first, second = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0)])
    # Move the MESH, not the object: vertices end up far from the origin while
    # matrix_world stays put, exactly like a world-space mesh.
    first.data.transform(Matrix.Translation(Vector((16.0, 0.0, 0.0))))
    bpy.context.view_layer.update()

    origin, low, high = _module_world_boxes(
        build_rif_level([first, second], "lvl"))[0]
    assert origin[0] == 16000, f"location must carry the position: {origin}"
    assert origin[0] - low[0] == high[0] - origin[0], (
        f"local bounds must straddle zero: {(low, high)}")
    local_low = tuple(low[a] - origin[a] for a in range(3))
    local_high = tuple(high[a] - origin[a] for a in range(3))
    assert local_low == (-500, -500, -500), local_low
    assert local_high == (500, 500, 500), local_high
    print(f"    lokalne {local_low}..{local_high}  location={origin}")


@test(order=150)
def test_recentring_survives_parenting():
    """Recentring, world positions and the Outliner tree must all hold at once.

    The three interact: parenting changes matrix_local, recentring changes
    location, and only matrix_world keeps geometry where the artist put it.
    """
    trio = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (9.0, 0.0, 0.0)])
    parent, child = trio[0], trio[1]
    child.data.transform(Matrix.Translation(Vector((2.0, 0.0, 0.0))))
    child.parent = parent
    bpy.context.view_layer.update()

    flat = _module_world_boxes(build_rif_level(trio, "lvl"))
    linked = _module_world_boxes(build_rif_level(
        trio, "lvl", hierarchy={"Cube0": "Cube1"}))
    assert flat == linked, f"parenting moved geometry: {flat} vs {linked}"
    # The child sits at 4 m and its mesh is shifted a further 2 m.
    assert flat[1][0][0] == 6000, flat[1]
    assert flat[1][1][0] == 5500, flat[1]


@test(order=173)
def test_auto_and_link_modules_drop_rows_that_name_nothing():
    """Both linking operators clean the list of names that no longer exist.

    A link is a name, not a pointer, so a renamed or deleted module leaves a row
    that the engine drops without a word. An empty row is left alone: that is one
    the author is in the middle of filling in.
    """
    import inspect

    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    operators = load_operators()

    module = _cubes_at([(0.0, 0.0, 0.0)])[0]
    neighbour = _cubes_at([(1.0, 0.0, 0.0)])[1] if False else None
    for name in ("GoneForever", "", module.name):
        link = module.rif_module_links.add()
        link.target_name = name

    removed = operators._prune_stale_links([module], {module.name})
    left = [link.target_name for link in module.rif_module_links]
    assert removed == 1, removed
    assert left == ["", module.name], left
    print("    usuniety tylko nieistniejacy wpis; pusty i istniejacy zostaly")

    # The two buttons that fill a list both do the clean-up first.
    for operator in (placeables.RIF_OT_module_link_auto,
                     operators.RIF_OT_link_modules):
        source = inspect.getsource(operator.execute)
        assert "_prune_stale_links" in source, operator.bl_idname
    print("    Auto i Link Modules wolaja czyszczenie")

    # A fragment piece is not a module, so a link to one is stale too. The
    # pruner and the validator have to answer that question the same way, or a
    # cleaned list still gets reported.
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(2.0, 0.0, 0.0))
    piece = bpy.context.active_object
    piece.name = "Piece"
    piece.parent = module
    module.rif_fragments = True
    bpy.context.view_layer.update()

    link = module.rif_module_links.add()
    link.target_name = piece.name
    valid = {obj.name for obj in operators._module_meshes(bpy.context.scene.objects)}
    assert piece.name not in valid, "a fragment piece is not a module"
    removed = operators._prune_stale_links([module], valid)
    assert removed == 1, removed
    left = [row.target_name for row in module.rif_module_links]
    assert piece.name not in left, left
    print("    link do kawalka fragmentu usuniety")


@test(order=174)
def test_autolink_ignores_a_simple_object_and_a_fragment_piece():
    """Auto links modules only: a placed object and a fragment piece are not.

    A piece is a mesh child of a fragmenting object with the default
    `rif_object_type` of "MODULE", so the type test alone let it through -- and a
    module linked to a piece is linked to geometry that never reaches the level.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    operators = load_operators()

    module = _cubes_at([(0.0, 0.0, 0.0)])[0]
    neighbours = _cubes_at([(1.0, 0.0, 0.0)])[0] if False else None
    # A second module, touching the first, to prove the rule still finds one.
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(1.0, 0.0, 0.0))
    second = bpy.context.active_object
    second.name = "Neighbour"
    # A Simple Object of the same size, also touching.
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 1.0, 0.0))
    simple = bpy.context.active_object
    simple.name = "Simple"
    simple.rif_object_type = placeables.OBJECT_TYPE_SIMPLE
    # A fragment piece: a mesh child of an object that breaks into pieces.
    bpy.ops.mesh.primitive_cube_add(size=0.5, location=(0.0, 0.0, 1.0))
    piece = bpy.context.active_object
    piece.name = "Piece"
    piece.parent = module
    module.rif_fragments = True
    bpy.context.view_layer.update()

    assert not operators._is_module(simple), "a Simple Object is not a module"
    assert not operators._is_module(piece), "a fragment piece is not a module"
    assert operators._is_module(second), "a plain mesh is a module"
    print("    Simple Object i kawalek pominiete, modul rozpoznany")
