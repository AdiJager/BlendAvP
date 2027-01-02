"""VMDARRAY, auto-link, cleanup, and link-filter tests."""


from tests.tests_functions_library import (
    _cubes_at,
    _ensure_alt_properties,
    _ensure_link_properties,
    _make_cubes,
    _vmdarray_peers,
    bpy,
    build_rif_level,
    load_operators,
    load_validator_module,
    load_package_module,
    test,
)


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
    library = load_validator_module("validator_functions_library")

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
    valid = {obj.name for obj in library._module_meshes(bpy.context.scene.objects)}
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
    library = load_validator_module("validator_functions_library")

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

    assert not library._is_module(simple), "a Simple Object is not a module"
    assert not library._is_module(piece), "a fragment piece is not a module"
    assert library._is_module(second), "a plain mesh is a module"
    print("    Simple Object i kawalek pominiete, modul rozpoznany")
