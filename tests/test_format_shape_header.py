"""RIF container and SHPHEAD1 header tests."""


from tests.tests_functions_library import (
    RIF_UNITS_PER_METER,
    _chunk_payload,
    _make_cube,
    _read_f32,
    _read_i32,
    _read_u32,
    _shphead1_bounds,
    build_rif_bytes,
    meters_to_rif,
    test,
)


@test(order=1)
def test_buffer_starts_with_rebinff2():
    """Output buffer begins with the REBINFF2 root identifier."""
    obj = _make_cube()
    data = build_rif_bytes(obj.data, object_name="Cube")
    assert data.startswith(b"REBINFF2"), \
        f"expected REBINFF2, got {data[:8]!r}"
    size = _read_u32(data, 8)
    assert size == len(data), f"root size {size} != buffer len {len(data)}"


@test(order=2)
def test_shphead1_bounds_match_metres_to_rif():
    """Bounds in SHPHEAD1 match meters_to_rif of Blender half-extents."""
    obj = _make_cube(size=1.0)
    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPHEAD1")
    assert payload, "SHPHEAD1 not found"
    max_xyz, min_xyz = _shphead1_bounds(payload)
    # Cube size=1 → half extent 0.5 m → 500 mm.
    assert max_xyz == (500, 500, 500), f"max_xyz={max_xyz}"
    assert min_xyz == (-500, -500, -500), f"min_xyz={min_xyz}"
    assert meters_to_rif(0.5) == 500
    assert RIF_UNITS_PER_METER == 1000.0


@test(order=3)
def test_shphead1_radius_matches_bounds_diagonal():
    """SHPHEAD1 radius equals half-space diagonal of the AABB."""
    obj = _make_cube(size=1.0)
    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPHEAD1")
    radius = _read_f32(payload, 32)
    expected = 500.0 * (3 ** 0.5)
    assert abs(radius - expected) < 1.0, \
        f"radius {radius} != expected {expected}"


@test(order=4)
def test_shphead1_counts_match_mesh():
    """SHPHEAD1 num_verts / num_polys match the Blender mesh."""
    obj = _make_cube()
    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPHEAD1")
    num_verts = _read_i32(payload, 24)
    num_polys = _read_i32(payload, 28)
    assert num_verts == len(obj.data.vertices)
    assert num_polys == len(obj.data.polygons)
