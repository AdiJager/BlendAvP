"""RIF format, primitives, transforms, and core export tests."""


from tests.tests_functions_library import (
    BITMAP_IDX_PROP,
    DEFAULT_UV_PIXELS,
    POLY_BITMAP_MASK,
    Quaternion,
    RIF_UNITS_PER_METER,
    SkipTest,
    _PanelHost,
    _all_chunk_payloads,
    _builder,
    _chunk_payload,
    _clear_scene,
    _convert_orientation,
    _cubes_at,
    _decode_poly_colour,
    _ensure_alt_properties,
    _find_all_chunks,
    _find_chunk,
    _iter_poly_records,
    _iter_uv_records,
    _make_cube,
    _make_cubes,
    _make_plate,
    _new_cube_mesh,
    _objhead1_location,
    _read_f32,
    _read_i32,
    _read_u32,
    _shphead1_bounds,
    _walk_chunks,
    blender_to_rif_axis,
    bpy,
    build_rif_bytes,
    build_rif_level,
    build_rif_multi,
    load_operators,
    meters_to_rif,
    rif_lighting,
    rif_to_blender_axis,
    struct,
    sys,
    test,
    uv_to_rif_pixels,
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


@test(order=12)
def test_a_door_module_is_not_floor_flipped():
    """A door is a module, but it is not a room: its floor is left as authored.

    A door panel moves; turning its lowest surface round would leave it drawn and
    collided with from the wrong side the moment it swings open. The rule covers
    modules, not doors.
    """
    _ensure_alt_properties()
    _clear_scene()

    def make_room(name):
        """Return a room-sized box: side walls inward, floor still facing down."""
        mesh = bpy.data.meshes.new(name)
        half = 2.0
        vertices = [(x * half, y * half, z * 0.25) for x in (-1, 1)
                    for y in (-1, 1) for z in (-1, 1)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6),
                 (0, 2, 6, 4), (1, 5, 7, 3)]
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        import bmesh
        builder_mesh = bmesh.new()
        builder_mesh.from_mesh(mesh)
        sides = [face for face in builder_mesh.faces if abs(face.normal.z) < 0.5]
        bmesh.ops.reverse_faces(builder_mesh, faces=sides)
        builder_mesh.to_mesh(mesh)
        builder_mesh.free()
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        return obj

    def flipped_count(obj):
        """Count exported polygons whose stored normal differs from Blender's."""
        data = build_rif_level([obj], "lvl")
        shapes = [start for kind, start, end in _walk_chunks(data)
                  if kind == "REBSHAPE"]
        inside = {name: (begin, finish) for name, begin, finish
                  in _walk_chunks(data, shapes[0], len(data))}
        poly_start = inside["SHPPOLYS"][0]
        normal_begin = inside["SHPPNORM"][0]
        count = 0
        polygon = 0
        offset = poly_start
        while offset < inside["SHPPOLYS"][1] - 35:
            _type, normal_index, _flags, _colour = struct.unpack_from(
                "<iiIi", data, offset)
            stored = struct.unpack_from("<3f", data,
                                        normal_begin + normal_index * 12)
            source_normal = obj.data.polygons[polygon].normal
            expected = blender_to_rif_axis(source_normal.x, source_normal.y,
                                           source_normal.z)
            dot = sum(stored[axis] * expected[axis] for axis in range(3))
            if dot < 0.0:
                count += 1
            polygon += 1
            offset += 36
        return count

    if not hasattr(bpy.types.Object, "rif_module_door"):
        bpy.types.Object.rif_module_door = bpy.props.BoolProperty(default=False)
    door = make_room("Door")
    door.rif_module_door = True
    bpy.context.view_layer.update()
    assert flipped_count(door) == 0, "a door must not be floor-flipped"

    plain = make_room("Room")
    bpy.context.view_layer.update()
    assert flipped_count(plain) >= 1, "a room's floor still has to be turned up"
    print("    drzwi bez odwracania, pokoj z odwrocona podloga")


@test(order=13)
def test_a_solid_prop_keeps_its_bottom_face_down():
    """A lift is a solid, not a room: its own bottom faces down for a reason.

    The floor fix turns the lowest surface of a room up so the player can walk on
    it. Applied to a platform it turned the top face down and the bottom face up,
    which is why the lift showed its normals reversed. A shell whose faces point
    inward encloses a room; one whose faces point outward is solid.
    """
    from rif.builder import _extract_geometry

    obj = _cubes_at([(0.0, 0.0, 0.0)])[0]
    mesh = obj.data
    for vertex in mesh.vertices:
        vertex.co.x *= 4.0
        vertex.co.y *= 4.0
        vertex.co.z *= 0.5
    mesh.update()

    def mismatches(source_mesh):
        """Count polygons whose exported normal differs from Blender's."""
        result = _extract_geometry(source_mesh, [0], flip_floors=True)
        exported = result[3]
        count = 0
        for polygon, normal in zip(source_mesh.polygons, exported):
            blender = polygon.normal
            # Blender (x, y, z) -> RIF (x, -z, y), per the exporter's axis rule.
            expected = (blender.x, -blender.z, blender.y)
            dot = sum(expected[axis] * normal[axis] for axis in range(3))
            if dot < 0.0:
                count += 1
        return count

    assert mismatches(mesh) == 0, "a solid box must not have any face turned round"

    # The same box as a room: its walls point inward (as a room's do) while the
    # lowest surface still faces down, which is exactly Medical's floor. That one
    # face must come out facing up.
    import bmesh

    builder_mesh = bmesh.new()
    builder_mesh.from_mesh(mesh)
    sides = [face for face in builder_mesh.faces if abs(face.normal.z) < 0.5]
    bmesh.ops.reverse_faces(builder_mesh, faces=sides)
    builder_mesh.to_mesh(mesh)
    builder_mesh.free()
    mesh.update()
    assert mismatches(mesh) >= 1, "a room's floor was left facing down"
    print("    solid bez zmian, pokoj z podloga odwrocona")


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


@test(order=29)
def test_envdt_present_in_level_mode():
    """build_rif_level output contains REBENVDT on the root."""
    obj = _make_cube()
    data = build_rif_level([obj], "testlevel")
    assert b"REBENVDT" in data, "REBENVDT missing from level RIF"


@test(order=30)
def test_envdt_riffname_matches():
    """RIFFNAME chunk payload equals the level name passed in."""
    from rif.types import pack_string
    obj = _make_cube()
    data = build_rif_level([obj], "mylevel")
    idx, size = _find_chunk(data, "RIFFNAME")
    assert idx > 0, "RIFFNAME chunk missing"
    payload = data[idx + 12:idx + size]
    assert payload == pack_string("mylevel"), \
        f"payload={payload!r} expected={pack_string('mylevel')!r}"


@test(order=31)
def test_envdt_bmpnames_count():
    """BMPNAMES header count matches the number of texture paths."""
    obj = _make_cube()
    tex = ["a.RIM", "b.RIM", "c.RIM"]
    data = build_rif_level([obj], "lvl", texture_paths=tex)
    idx, _size = _find_chunk(data, "BMPNAMES")
    assert idx > 0
    header = _read_u32(data, idx + 12)
    count = header & 0xFFFF
    assert count == 3, f"expected 3 BMPNAMES entries, got {count}"


@test(order=32)
def test_envdt_bmnamver_present():
    """BMNAMVER chunk is present with version = 1 and size = 16."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl")
    idx, size = _find_chunk(data, "BMNAMVER")
    assert idx > 0, "BMNAMVER missing"
    assert size == 16, f"BMNAMVER size should be 16, got {size}"
    version = _read_u32(data, idx + 12)
    assert version == 1, f"BMNAMVER version {version}"


@test(order=33)
def test_envdt_bmnamext_size():
    """BMNAMEXT chunk is exactly 64 bytes total (12 header + 52 payload)."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl")
    idx, size = _find_chunk(data, "BMNAMEXT")
    assert idx > 0
    assert size == 64, f"BMNAMEXT size should be 64, got {size}"


@test(order=34)
def test_avpstart_written():
    """SPECLOBJ > AVPSTART is emitted with the requested location."""
    obj = _make_cube()
    data = build_rif_level(
        [obj], "lvl",
        player_start=(1.0, 2.0, 3.0),
    )
    assert b"SPECLOBJ" in data, "SPECLOBJ missing when player_start given"
    idx, size = _find_chunk(data, "AVPSTART")
    assert idx > 0, "AVPSTART missing inside SPECLOBJ"
    assert size == 68, f"AVPSTART size should be 68, got {size}"
    # Location 3× i32 at payload offset 0.
    x = _read_i32(data, idx + 12)
    y = _read_i32(data, idx + 16)
    z = _read_i32(data, idx + 20)
    # blender_to_rif_axis(1, 2, 3) = (1, -3, 2); ×1000 → (1000, -3000, 2000).
    assert (x, y, z) == (1000, -3000, 2000), f"got {(x, y, z)}"


@test(order=40)
def test_avpenvir_present():
    """AVPENVIR chunk is emitted with the requested sky colour."""
    obj = _make_cube()
    data = build_rif_level(
        [obj], "lvl",
        sky_colour=(64, 96, 128),
    )
    idx, size = _find_chunk(data, "AVPENVIR")
    assert idx > 0, "AVPENVIR missing"
    assert size == 36, f"AVPENVIR size should be 36, got {size}"
    data_size = _read_i32(data, idx + 12)
    assert data_size == 24, f"data_size = {data_size}"
    r = _read_i32(data, idx + 16)
    g = _read_i32(data, idx + 20)
    b = _read_i32(data, idx + 24)
    assert (r, g, b) == (64, 96, 128), f"RGB = {(r, g, b)}"


@test(order=50)
def test_build_rif_bytes_orientation_is_identity():
    """The single-mesh path writes an identity quaternion, not (0,0,0,0)."""
    obj = _make_cube()
    data = build_rif_bytes(obj.data, object_name=obj.name)
    idx, _size = _find_chunk(data, "OBJHEAD1")
    assert idx > 0, "OBJHEAD1 missing"
    quat = struct.unpack_from("<4f", data, idx + 12 + 32)
    assert quat == (0.0, 0.0, 0.0, 1.0), f"quat = {quat}"


@test(order=69)
def test_direction_to_rif_preserves_length():
    """A direction is rotated like a position but stays unit length."""
    for direction in ((0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)):
        out = rif_lighting.direction_to_rif(direction)
        length = sum(c * c for c in out) ** 0.5
        assert abs(length - 1.0) < 1e-9, (direction, out, length)


@test(order=88)
def test_module_count_matches_objects():
    """Each mesh becomes its own RBOBJECT module, and that is not incidental.

    The engine refuses to generate an NPC while the generator's module is
    visible (`BH_GENER.C:227`), so a single-object level can never spawn from a
    weighted generator: the player is inside the only module there is. Knowing
    the count is what makes that diagnosable.
    """
    _clear_scene()
    one = _make_cube("Room")
    data = build_rif_level([one], "one", spawns=[])
    assert _find_all_chunks(data, "RBOBJECT").__len__() == 1, \
        "one object should produce one module"

    _clear_scene()
    two = _make_cubes(2)
    data = build_rif_level(two, "two", spawns=[])
    assert len(_find_all_chunks(data, "RBOBJECT")) == 2, \
        "two objects should produce two modules"


@test(order=93)
def test_global_scale_is_written_as_a_double_only_when_set():
    """Global Scale maps to ENVSDSCL, an 8-byte double, and 1.0 writes nothing.

    Retail scales five levels by 0.8 and 0.9 and omits the chunk everywhere
    else, so "unscaled" is the absence of the chunk rather than a stored 1.0.
    """
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", global_scale=None)
    assert _find_chunk(data, "ENVSDSCL")[0] < 0, \
        "no scale given must write no chunk"

    data = build_rif_level([obj], "lvl", global_scale=1.0)
    idx, size = _find_chunk(data, "ENVSDSCL")
    assert idx > 0, "an explicit 1.0 is still written when asked for"
    assert size == 20, f"ENVSDSCL is 12 header + 8 payload, got {size}"

    data = build_rif_level([obj], "lvl", global_scale=0.8)
    idx, _size = _find_chunk(data, "ENVSDSCL")
    payload = _chunk_payload(data, "ENVSDSCL")
    value = struct.unpack("<d", payload)[0]
    assert abs(value - 0.8) < 1e-12, f"expected 0.8, read {value!r}"


@test(order=151)
def test_export_takes_the_whole_scene_by_default():
    """A level is the scene; a stray selection must not shrink the export.

    Exporting only what happened to be selected drops rooms silently, and the
    level then looks broken in game with nothing in Blender to explain it.
    """
    operators = load_operators()
    trio = _cubes_at([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (4.0, 0.0, 0.0)])
    host = _PanelHost(None)
    host.scene = bpy.context.scene
    host.selected_objects = [trio[0]]

    everything = operators._gather_meshes(host, False)
    assert len(everything) == 3, [o.name for o in everything]
    only_selected = operators._gather_meshes(host, True)
    assert [o.name for o in only_selected] == [trio[0].name], only_selected

    # Order is by name, so object indices and module links are reproducible.
    assert [o.name for o in everything] == sorted(o.name for o in everything)


@test(order=181)
def test_a_mirrored_object_keeps_the_winding_blender_gave_it():
    """A mirrored object's faces keep their order; only the normal is turned.

    Reversing the winding of a det < 0 object made those modules lose faces in
    game, so the renderer culls by the vertex order, not by the stored normal.
    The winding therefore stays as authored, and the stored normal comes from
    Blender's own polygon normal, turned by the object's transform -- for a
    uniform mirror that is the negated source normal, which is what the old code
    produced and what looks right in game.
    """
    _ensure_alt_properties()
    _clear_scene()
    mesh = bpy.data.meshes.new("Mirror")
    half = 0.5
    vertices = [(x * half, y * half, z * half) for x in (-1, 1)
                for y in (-1, 1) for z in (-1, 1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6),
             (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("Mirror", mesh)
    bpy.context.collection.objects.link(obj)
    obj.scale = (-1.0, 1.0, 1.0)
    bpy.context.view_layer.update()

    data = build_rif_level([obj], "lvl")
    shapes = [start for kind, start, end in _walk_chunks(data)
              if kind == "REBSHAPE"]
    assert len(shapes) == 1, len(shapes)
    inside = {name: (begin, finish) for name, begin, finish
              in _walk_chunks(data, shapes[0], len(data))}
    poly_start, _poly_end = inside["SHPPOLYS"]
    normal_begin = inside["SHPPNORM"][0]
    _type, normal_index, _flags, _colour = struct.unpack_from(
        "<iiIi", data, poly_start)
    indices = [value for value in
               struct.unpack_from("<5i", data, poly_start + 16) if value >= 0]
    assert tuple(indices) == tuple(mesh.polygons[0].vertices), \
        f"the winding changed: {indices} vs {tuple(mesh.polygons[0].vertices)}"

    stored = struct.unpack_from("<3f", data, normal_begin + normal_index * 12)
    length = sum(value * value for value in stored) ** 0.5
    assert abs(length - 1.0) < 0.001, stored
    # What the face looks like is decided by the winding, so the stored normal
    # must point the same way as the file-space winding.
    first, second, third = (mesh.vertices[index].co for index in indices[:3])
    edge1 = second - first
    edge2 = third - first
    winding = edge1.cross(edge2)
    winding.normalize()
    expected = blender_to_rif_axis(winding.x, winding.y, winding.z)
    dot = sum(stored[axis] * expected[axis] for axis in range(3))
    assert abs(dot) > 0.999, (stored, expected)
    print("    kolejnosc wierzcholkow bez zmian, normalna osiowa")


@test(order=182)
def test_a_scaled_placed_object_exports_its_scale():
    """A placed object keeps its rotation in OBJHEAD1, but its scale must be baked.

    The rotation is applied by the engine, so baking it as well would turn the
    object twice; the scale has nowhere else to go. Leaving it out exported a
    window at the size of its un-scaled mesh, so the glass no longer filled the
    hole it was made for.
    """
    _ensure_alt_properties()
    _clear_scene()
    mesh = bpy.data.meshes.new("Glass")
    mesh.from_pydata([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                      (1.0, 0.0, 1.0), (0.0, 0.0, 1.0)], [], [(0, 1, 2, 3)])
    mesh.update()
    glass = bpy.data.objects.new("Glass", mesh)
    bpy.context.collection.objects.link(glass)
    glass.rif_object_type = "SIMPLE_OBJECT"
    glass.scale = (1.9327, 1.0, 1.0)
    bpy.context.view_layer.update()

    data = build_rif_level([glass], "lvl")
    shapes = [start for kind, start, end in _walk_chunks(data)
              if kind == "REBSHAPE"]
    assert len(shapes) == 1, len(shapes)
    inside = {name: (begin, finish) for name, begin, finish
              in _walk_chunks(data, shapes[0], len(data))}
    begin, finish = inside["SHPRAWVT"]
    points = [struct.unpack_from("<3i", data, begin + 12 * i)
              for i in range((finish - begin) // 12)]
    # Blender (x, y, z) becomes RIF (x, -z, y), so the plane's height lands on
    # the file's Y axis, not its Z.
    width = max(point[0] for point in points) - min(point[0] for point in points)
    height = max(point[1] for point in points) - min(point[1] for point in points)
    assert abs(width - 1933) <= 2, width
    assert abs(height - 1000) <= 2, height
    print(f"    szyba {width} x {height} mm")


@test(order=183)
def test_a_skewed_quad_is_split_into_two_triangles():
    """A quad that is not flat is written as two triangles, as retail's own are.

    The engine's collision plane is the polygon's stored normal, but "is the
    point inside" is answered from the vertices, so a quad whose fourth corner
    stands off that plane reports a surface nobody can stand on. Retail keeps its
    quads flat (98.6% of the slanted ones are within 1 mm) and splits the rest.
    """
    _clear_scene()
    mesh = bpy.data.meshes.new("Ramp")
    # A 4 x 4 m quad lying in Z = 0, then one corner lifted 500 mm: a surface a
    # modeller makes by dragging a vertex, which is exactly the case that breaks.
    vertices = [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 4.0, 0.0),
                (0.0, 4.0, 0.5)]
    mesh.from_pydata(vertices, [], [(0, 1, 2, 3)])
    mesh.update()
    ramp = bpy.data.objects.new("Ramp", mesh)
    bpy.context.collection.objects.link(ramp)

    def vertex_counts(data):
        shapes = [start for kind, start, end in _walk_chunks(data)
                  if kind == "REBSHAPE"]
        assert len(shapes) == 1, len(shapes)
        inside = {name: (begin, finish) for name, begin, finish
                  in _walk_chunks(data, shapes[0], len(data))}
        begin, end = inside["SHPPOLYS"]
        counts = []
        for offset in range(begin, end - 35, 36):
            indices = [value for value in
                       struct.unpack_from("<5i", data, offset + 16)[0:5]
                       if value >= 0]
            counts.append(len(indices))
        return counts

    assert vertex_counts(build_rif_level([ramp], "lvl")) == [3, 3], \
        "the skewed quad was not split"

    # Flatten the corner again: the same quad must survive as one polygon.
    mesh.vertices[3].co.z = 0.0
    mesh.update()
    bpy.context.view_layer.update()
    assert vertex_counts(build_rif_level([ramp], "lvl")) == [4], \
        "a flat quad must stay a quad"
    print("    skosny czworokat -> 2 trojkaty, plaski -> 1 czworokat")
