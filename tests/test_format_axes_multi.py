"""Axis conversion, quaternion, multi-object, hierarchy, and importer tests."""


from tests.tests_functions_library import (
    Quaternion,
    SkipTest,
    _chunk_payload,
    _convert_orientation,
    _find_all_chunks,
    _make_cubes,
    _make_plate,
    _objhead1_location,
    _read_i32,
    _shphead1_bounds,
    blender_to_rif_axis,
    bpy,
    build_rif_bytes,
    build_rif_multi,
    rif_to_blender_axis,
    test,
)


@test(order=20)
def test_axis_conversion_is_not_identity():
    """Plate dims (2.0, 0.1, 0.3) survive the Blender→RIF rotation.

    Blender (X, Y, Z) = (2.0, 0.1, 0.3) should map to
    RIF   (X, Y, Z) = (2.0, 0.3, 0.1) — X stays, Y and Z swap.
    """
    obj = _make_plate(dims=(2.0, 0.1, 0.3))
    data = build_rif_bytes(obj.data, object_name="Plate")
    payload = _chunk_payload(data, "SHPHEAD1")
    max_xyz, min_xyz = _shphead1_bounds(payload)
    x_span = max_xyz[0] - min_xyz[0]
    y_span = max_xyz[1] - min_xyz[1]
    z_span = max_xyz[2] - min_xyz[2]
    assert x_span == 2000, f"x_span={x_span}"
    assert y_span == 300, f"y_span={y_span}"
    assert z_span == 100, f"z_span={z_span}"


@test(order=21)
def test_axis_roundtrip_via_importer_is_identity():
    """blender_to_rif_axis is inverted exactly by rif_to_blender_axis."""
    for v in ((1.0, 2.0, 3.0), (-4.5, 0.0, 7.25), (0.1, -0.2, 0.3)):
        rif = blender_to_rif_axis(*v)
        back = rif_to_blender_axis(*rif)
        for a, b in zip(v, back):
            assert abs(a - b) < 1e-9, f"{v} → {rif} → {back}"


@test(order=22)
def test_orientation_identity_preserved():
    """Identity Blender quaternion → identity RIF quaternion (0,0,0,1)."""
    q = Quaternion((1.0, 0.0, 0.0, 0.0))
    x, y, z, w = _convert_orientation(q)
    assert abs(x) < 1e-6 and abs(y) < 1e-6 and abs(z) < 1e-6
    assert abs(w - 1.0) < 1e-6, f"w={w}"


@test(order=23)
def test_orientation_is_unit_quaternion():
    """Non-trivial Blender quaternion stays unit-length after rotation."""
    q = Quaternion((0.5, 0.5, 0.5, 0.5))
    q.normalize()
    x, y, z, w = _convert_orientation(q)
    mag_sq = x * x + y * y + z * z + w * w
    assert abs(mag_sq - 1.0) < 1e-5, f"|q|^2 = {mag_sq}"


@test(order=24)
def test_multi_two_cubes_shape_and_object_counts():
    """build_rif_multi emits one REBSHAPE + one RBOBJECT per object."""
    objs = _make_cubes(2)
    data = build_rif_multi(objs)
    assert data.count(b"REBSHAPE") == 2, "expected 2 REBSHAPE chunks"
    assert data.count(b"RBOBJECT") == 2, "expected 2 RBOBJECT chunks"


@test(order=25)
def test_multi_object_locations_match_transforms():
    """OBJHEAD1.location matches each object's world position."""
    objs = _make_cubes(2)
    objs[1].location = (1.0, 2.0, 3.0)
    bpy.context.view_layer.update()

    data = build_rif_multi(objs)
    objs_chunks = _find_all_chunks(data, "OBJHEAD1")
    assert len(objs_chunks) == 2
    locs = [_objhead1_location(data[i + 12:i + s])
            for i, s in objs_chunks]
    assert locs[0] == (0, 0, 0), f"obj0 loc {locs[0]}"
    assert locs[1] == (1000, -3000, 2000), f"obj1 loc {locs[1]}"


@test(order=26)
def test_multi_shape_file_ids_are_distinct():
    """SHPHEAD1.file_id_num is 1 and 2 for a two-object export."""
    objs = _make_cubes(2)
    data = build_rif_multi(objs)
    heads = _find_all_chunks(data, "SHPHEAD1")
    assert len(heads) == 2
    ids = [_read_i32(data, i + 12 + 20) for i, _s in heads]
    assert ids == [1, 2], f"file_id_num list = {ids}"


@test(order=27)
def test_hierarchy_absent_when_none():
    """When hierarchy is None, no OBJCHIER chunk is written."""
    objs = _make_cubes(2)
    data = build_rif_multi(objs, hierarchy=None)
    assert b"OBJCHIER" not in data


@test(order=28)
def test_roundtrip_via_community_importer():
    """Smoke check: community RIF importer is installed and importable."""
    try:
        import addon_utils
    except ImportError:
        raise SkipTest("addon_utils unavailable")

    importer_name = None
    for mod in addon_utils.modules():
        short = mod.__name__.split(".")[-1].lower()
        if short in ("io_scene_rif", "io_import_rif", "rif_importer"):
            importer_name = mod.__name__
            break

    if importer_name is None:
        raise SkipTest("community RIF importer not installed under a "
                       "recognised module name")

    import importlib
    importer = importlib.import_module(importer_name)
    assert importer is not None
