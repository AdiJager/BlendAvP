"""UV, polygon colour, bitmap index, and BMPNAMES tests."""


from tests.tests_functions_library import (
    BITMAP_IDX_PROP,
    DEFAULT_UV_PIXELS,
    POLY_BITMAP_MASK,
    _all_chunk_payloads,
    _builder,
    _chunk_payload,
    _clear_scene,
    _decode_poly_colour,
    _find_chunk,
    _iter_poly_records,
    _iter_uv_records,
    _make_cube,
    _new_cube_mesh,
    bpy,
    build_rif_bytes,
    build_rif_level,
    load_operators,
    struct,
    sys,
    test,
    uv_to_rif_pixels,
)


@test(order=5)
def test_uv_max_under_pixel_span():
    """All UVs in SHPUVCRD are within [0, DEFAULT_UV_PIXELS]."""
    obj = _make_cube()
    data = build_rif_bytes(obj.data, object_name="Cube")
    uv_payload = _chunk_payload(data, "SHPUVCRD")
    assert uv_payload, "SHPUVCRD not found"
    umax = 0.0
    vmax = 0.0
    for uvs in _iter_uv_records(uv_payload):
        for u, v in uvs:
            umax = max(umax, u)
            vmax = max(vmax, v)
    assert umax <= DEFAULT_UV_PIXELS + 1e-4, f"umax={umax}"
    assert vmax <= DEFAULT_UV_PIXELS + 1e-4, f"vmax={vmax}"


@test(order=6)
def test_poly_colour_encodes_uv_index():
    """Decoder yields uv_idx == poly_idx for every SHPPOLYS record."""
    obj = _make_cube()
    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPPOLYS")
    for i, (_eng, _n, _f, colour, _vi) in enumerate(_iter_poly_records(payload)):
        uv_idx = _decode_poly_colour(colour)
        assert uv_idx == i, f"poly {i}: decoder returned {uv_idx}"


@test(order=7)
def test_uv_roundtrip_is_lossless_at_edges():
    """The writer and the reader invert each other, V included.

    Both directions carry the half-texel offset, so this asserts the pair rather
    than the division alone: a test of one half is what let the missing V flip
    look correct for as long as it did.
    """
    for u in (0.0, 0.25, 1.0):
        for v in (0.0, 0.25, 1.0):
            u_pix, v_pix = uv_to_rif_pixels(u, v)
            u_back = (u_pix + 0.5) / DEFAULT_UV_PIXELS
            v_back = 1.0 - (v_pix + 0.5) / DEFAULT_UV_PIXELS
            assert abs(u_back - u) < 1e-6, f"u={u} v={v} → {u_back}"
            assert abs(v_back - v) < 1e-6, f"u={u} v={v} → {v_back}"


@test(order=14)
def test_uv_flips_v_for_the_engine():
    """Blender's bottom row (v=0) becomes the engine's last row, not its first.

    The engine counts rows from the top of the image (d3d_render.cpp:942), so a
    file written without the flip is mirrored in game. This is the assertion
    that would have caught it.
    """
    _u, bottom = uv_to_rif_pixels(0.5, 0.0)
    _u, top = uv_to_rif_pixels(0.5, 1.0)
    assert bottom > top, f"v=0 stored {bottom}, v=1 stored {top}"
    # The engine samples (V + 0.5) / height from the top row.
    assert abs((bottom + 0.5) / DEFAULT_UV_PIXELS - 1.0) < 1e-6
    assert abs((top + 0.5) / DEFAULT_UV_PIXELS) < 1e-6


@test(order=15)
def test_bitmap_idx_defaults_to_slot_index():
    """Two material slots → bitmap_idx 1 and 2 in poly records (from 1, as retail)."""
    obj = _make_cube()
    mat0 = bpy.data.materials.new(name="Mat0")
    mat1 = bpy.data.materials.new(name="Mat1")
    obj.data.materials.append(mat0)
    obj.data.materials.append(mat1)
    for i, poly in enumerate(obj.data.polygons):
        poly.material_index = i % 2

    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPPOLYS")
    seen = set()
    for i, (_eng, _n, _f, colour, _vi) in enumerate(_iter_poly_records(payload)):
        seen.add(colour & POLY_BITMAP_MASK)
    assert seen == {1, 2}, f"expected bitmap_idx in {{1,2}}, got {seen}"


@test(order=16)
def test_bitmap_idx_custom_property_override():
    """material['rif_bitmap_idx'] overrides the default slot index."""
    obj = _make_cube()
    mat0 = bpy.data.materials.new(name="Mat0")
    mat0[BITMAP_IDX_PROP] = 7
    obj.data.materials.append(mat0)
    for poly in obj.data.polygons:
        poly.material_index = 0

    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPPOLYS")
    for _eng, _n, _f, colour, _vi in _iter_poly_records(payload):
        assert (colour & POLY_BITMAP_MASK) == 7, \
            f"expected bitmap_idx 7, got {colour & POLY_BITMAP_MASK}"


@test(order=17)
def test_bitmap_idx_matches_bmpnames_index():
    """Every polygon index must exist in BMPNAMES, across several objects.

    Regression test for a real bug: the polygon texture index defaulted to the
    material's slot number on its own object, while BMPNAMES is numbered
    globally. With two objects the second one pointed at the first one's
    texture. The operator now derives both from one list; this checks the
    builder writes them consistently.
    """
    # Start from an empty scene. Objects left behind by an earlier test carry
    # their own `rif_bitmap_idx` (test_bitmap_idx_custom_property_override sets
    # 7), and the builder reads that property in preference to the slot index,
    # so a leak here shows up as "bitmap_idx 7 is not in BMPNAMES {1,2,3}".
    _clear_scene()

    # Build both objects BEFORE touching `_make_cube`, because that helper
    # clears the whole scene: anything created earlier would be destroyed, and
    # the failure surfaces later as "StructRNA of type Object has been removed".
    first_mesh = _new_cube_mesh("Mapped1")
    second_mesh = _new_cube_mesh("Mapped2")
    first = bpy.data.objects.new("MappedA", first_mesh)
    second = bpy.data.objects.new("MappedB", second_mesh)
    for obj in (first, second):
        bpy.context.collection.objects.link(obj)
    second.location = (5.0, 0.0, 0.0)

    mat_a = bpy.data.materials.new(name="alpha.RIM")
    mat_b = bpy.data.materials.new(name="beta.RIM")
    mat_c = bpy.data.materials.new(name="gamma.RIM")

    # Object one: alpha, beta. Object two: gamma only. Under the old slot-index
    # default, gamma would have been written as alpha's index.
    first.data.materials.append(mat_a)
    first.data.materials.append(mat_b)
    second.data.materials.append(mat_c)
    for poly in first.data.polygons:
        poly.material_index = poly.index % 2
    for poly in second.data.polygons:
        poly.material_index = 0

    paths = ["alpha.RIM", "beta.RIM", "gamma.RIM"]
    data = build_rif_level([first, second], "Mapped", texture_paths=paths)

    # If the index below is wrong, this says WHY in one line: which builder file
    # is running, what each material resolves to, and whether the builder even
    # accepted the `texture_paths` argument. Without it the only symptom is
    # "bitmap_idx 7", which is equally consistent with stale code and with a
    # name mismatch.
    print(f"        [diag] build_rif_level z {getattr(build_rif_level, '__module__', '?')}"
          f" ({getattr(sys.modules.get(getattr(build_rif_level, '__module__', ''), None), '__file__', '?')})")
    for mark, obj in (("A", first), ("B", second)):
        names = [_builder.rim_name_for_material(m) for m in obj.data.materials]
        props = [m.get(BITMAP_IDX_PROP) for m in obj.data.materials]
        slots = sorted({p.material_index for p in obj.data.polygons})
        print(f"        [diag] {mark}: nazwy={names} rif_bitmap_idx={props} "
              f"sloty_w_poligonach={slots}")
    print(f"        [diag] indeksy z buildera: "
          f"{[_builder._resolve_bitmap_indices(o.data, paths) for o in (first, second)]}")

    # BMPNAMES must declare exactly those paths, indexed 1..3: retail files
    # number from 1, and the original editor crashes on a polygon naming 0.
    idx, size = _find_chunk(data, "BMPNAMES")
    assert idx > 0, "no BMPNAMES chunk in the exported level"
    header, = struct.unpack_from("<I", data, idx + 12)
    count = header & 0xFFFF
    assert count == 3, f"expected 3 BMPNAMES entries, got {count}"

    declared = set()
    pos = idx + 16
    for _ in range(count):
        _flags, index = struct.unpack_from("<2I", data, pos)
        declared.add(index)
        nul = data.index(b"\x00", pos + 20)
        pos = (nul + 1 + 3) & ~3
    assert declared == {1, 2, 3}, f"BMPNAMES indices {declared}"

    # Every polygon index in every shape must be one of those.
    payloads = _all_chunk_payloads(data, "SHPPOLYS")
    assert len(payloads) == 2, f"expected 2 shapes, got {len(payloads)}"

    # Each payload must be a whole number of 36-byte records; if it is not, the
    # slice is wrong and every field read below would be shifted by four bytes.
    for shape_no, payload in enumerate(payloads):
        assert len(payload) % 36 == 0, (
            f"shape {shape_no} payload {len(payload)} B is not a multiple of "
            "36 - the chunk header was probably included in the slice")

    # Report the whole distribution BEFORE asserting, so a failure names the
    # shape and the record number instead of only "bitmap_idx N".
    for shape_no, payload in enumerate(payloads):
        records = list(_iter_poly_records(payload))
        seen = {}
        for _eng, _n, _f, colour, _vi in records:
            seen[colour & POLY_BITMAP_MASK] = \
                seen.get(colour & POLY_BITMAP_MASK, 0) + 1
        print(f"        [diag] shape {shape_no}: {len(records)} poligonow, "
              f"payload={len(payload)} B, rozklad bitmap_idx={seen}")

    for shape_no, payload in enumerate(payloads):
        for rec_no, (_eng, _n, _f, colour, _vi) in \
                enumerate(_iter_poly_records(payload)):
            index = colour & POLY_BITMAP_MASK
            assert index in declared, (
                f"shape {shape_no} record {rec_no}: polygon bitmap_idx {index} "
                f"is not in BMPNAMES {declared} (colour=0x{colour:08X})")


@test(order=18)
def test_gamma_object_gets_its_own_index():
    """The second object must point at its own texture, not the first's.

    The concrete failure before the fix: gamma landed on alpha's index, so
    object two rendered with object one's art.
    """
    # Scene must be empty: a stray `rif_bitmap_idx` on a leftover material
    # would override the index this test is checking, exactly as it did before.
    _clear_scene()

    # Meshes first, then objects, then materials: `_new_cube_mesh` appends and
    # removes a temporary object, so building meshes before objects avoids any
    # chance of an operator invalidating a reference held here.
    mesh_one = _new_cube_mesh("Gamma1")
    mesh_two = _new_cube_mesh("Gamma2")
    obj_one = bpy.data.objects.new("GammaA", mesh_one)
    obj_two = bpy.data.objects.new("GammaB", mesh_two)
    for obj in (obj_one, obj_two):
        bpy.context.collection.objects.link(obj)
    obj_two.location = (5.0, 0.0, 0.0)

    mat_a = bpy.data.materials.new(name="alpha.RIM")
    mat_b = bpy.data.materials.new(name="beta.RIM")
    mat_c = bpy.data.materials.new(name="gamma.RIM")

    obj_one.data.materials.append(mat_a)
    obj_one.data.materials.append(mat_b)
    obj_two.data.materials.append(mat_c)

    for poly in obj_one.data.polygons:
        poly.material_index = poly.index % 2
    for poly in obj_two.data.polygons:
        poly.material_index = 0

    # The operator's mapping is what feeds this; replicate its result here and
    # assert the builder honours it.
    paths = ["alpha.RIM", "beta.RIM", "gamma.RIM"]
    mat_a[BITMAP_IDX_PROP] = 1
    mat_b[BITMAP_IDX_PROP] = 2
    mat_c[BITMAP_IDX_PROP] = 3

    data = build_rif_level([obj_one, obj_two], "Mapped", texture_paths=paths)
    payloads = _all_chunk_payloads(data, "SHPPOLYS")
    assert len(payloads) == 2, f"expected 2 shapes, got {len(payloads)}"

    second_indices = {colour & POLY_BITMAP_MASK
                      for _e, _n, _f, colour, _v in _iter_poly_records(payloads[1])}
    assert second_indices == {3}, (
        f"second object uses {second_indices}, expected {{3}} (gamma)")
    first_indices = {colour & POLY_BITMAP_MASK
                     for _e, _n, _f, colour, _v in _iter_poly_records(payloads[0])}
    assert first_indices == {1, 2}, first_indices


@test(order=19)
def test_bmpnames_name_has_no_graphics_prefix():
    """A BMPNAMES name must not repeat the textures root.

    The loader treats the name as a path relative to the textures root, which
    is `FirstTex_Directory = "Graphics"` (Projload.cpp:97), so a name beginning
    with `graphics\\` makes it look for `Graphics\\graphics\\...` and resolve
    nothing. An unresolved texture rewrites the polygon to I_Polygon with
    iflag_nolight (chnkload.cpp:3390), so the level renders empty while its
    collisions still work.
    """
    from rif.texture_library import RIM_PATH_PROP

    expected = r"Envrnmts\Battle\Cliff04.RIM"
    mat = bpy.data.materials.new(name="Prefixed.RIM")
    mat[RIM_PATH_PROP] = r"graphics\Envrnmts\Battle\Cliff04.RIM"
    operators = load_operators()
    got = operators._material_texture_path(mat)
    assert got == expected, (
        f"_material_texture_path returned {got!r}; the 'graphics\\' prefix must "
        "be stripped because the loader supplies it")

    mat[RIM_PATH_PROP] = expected
    assert operators._material_texture_path(mat) == expected, \
        "an already-correct name must pass through unchanged"
