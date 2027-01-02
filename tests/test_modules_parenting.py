"""Module parenting and recentring tests."""


from tests.tests_functions_library import (
    Matrix,
    Vector,
    _cubes_at,
    _make_cubes,
    _module_world_boxes,
    bpy,
    build_rif_level,
    test,
)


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
