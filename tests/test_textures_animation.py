"""Texture flags, texture library, UV-driven animation, and UV slots."""


from tests.tests_functions_library import (
    DEFAULT_UV_PIXELS,
    Path,
    _anim_records,
    _animated_cube,
    _builder,
    _chunk_payload,
    _cubes_at,
    _ensure_alt_properties,
    _ensure_surface_properties,
    _image_filepath,
    _make_cube,
    _read_i32,
    _write_png,
    bpy,
    build_rif_bytes,
    load_operators,
    load_package_module,
    test,
    uv_to_rif_pixels,
)


@test(order=118)
def test_surface_flags_reach_the_polygons():
    """Transparent, Two-Sided and Unlit set their bits on that material's polygons only.

    `iflag_transparent` is 0x10, `iflag_no_bfc` 0x20 and `iflag_nolight` 0x2
    (`shape.h:548-559`); the material that does not ask for them must stay untouched.
    """
    _ensure_surface_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    glass = bpy.data.materials.new("Glass")
    glass.rif_material_transparent = True
    glass.rif_material_two_sided = True
    plain = bpy.data.materials.new("Plain")
    obj.data.materials.clear()
    obj.data.materials.append(glass)
    obj.data.materials.append(plain)

    flags = builder._slot_flags(obj.data)
    assert flags[0] & 0x10, "iflag_transparent missing"
    assert flags[0] & 0x20, "iflag_no_bfc missing"
    assert not flags[0] & 0x02, "unlit was not asked for"
    assert not flags[1] & 0x30, f"the plain slot inherited {flags[1]:#x}"

    glass.rif_material_unlit = True
    assert builder._slot_flags(obj.data)[0] & 0x02, "iflag_nolight missing"
    print(f"    szklo 0x{flags[0]:08X}, zwykly 0x{flags[1]:08X}")


@test(order=119)
def test_invisible_wins_over_transparent():
    """A polygon that is never drawn has nothing to blend.

    `iflag_notvis` removes it from the draw list entirely, so keeping the transparent bit
    would only mislead the author: the panel hides the option and the builder drops it.
    """
    _ensure_surface_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    material = bpy.data.materials.new("Both")
    material.rif_material_invisible = True
    material.rif_material_transparent = True
    material.rif_material_two_sided = True
    obj.data.materials.clear()
    obj.data.materials.append(material)

    flags = builder._slot_flags(obj.data)[0]
    assert flags & 0x01, "iflag_notvis missing"
    assert not flags & 0x10, "iflag_transparent survived invisibility"
    assert not flags & 0x20, "iflag_no_bfc survived invisibility"
    print(f"    niewidoczny: 0x{flags:08X}")


@test(order=120)
def test_texture_animation_writes_a_chunk_per_triangle():
    """An animated object track puts one TEXTANIM entry on every triangle it names.

    A cube has six quads; each is split, because the loader writes three UVs per animated
    polygon (`chnkload.cpp:1859`) and the quad path needs merge data this exporter does
    not write.
    """
    obj, _material, _track = _animated_cube([(0.1, 0.0)], speed=2.0)
    data = build_rif_bytes(
        obj.data, object_name="Cube",
        texture_animations=_builder._texture_animations_for(obj))
    payload = _chunk_payload(data, "TEXTANIM")
    assert payload, "TEXTANIM not written"
    records = _anim_records(payload)
    assert len(records) == 12, f"{len(records)} entries, expected 12 triangles"
    for poly, num_verts, sequences in records:
        assert num_verts == 3, f"polygon {poly} carries {num_verts} verts"
        assert len(sequences) == 1, f"polygon {poly} has {len(sequences)} sequences"
        sequence = sequences[0]
        assert sequence["num_frames"] == 2, sequence["num_frames"]
        assert sequence["speed"] == int(round(2.0 * 65536)), sequence["speed"]
        assert len(sequence["uvs"]) == 12, len(sequence["uvs"])
        assert len(set(sequence["textures"])) == 1, sequence["textures"]
    print(f"    {len(records)} trojkatow, {records[0][2][0]['num_frames']} klatki")


@test(order=121)
def test_texture_animation_uses_each_frame_from_its_uv_layer():
    """Every frame is its own UV layer, copied from the original without edits."""
    obj, _material, track = _animated_cube([(0.1, 0.0)])
    data = build_rif_bytes(
        obj.data, object_name="Cube",
        texture_animations=_builder._texture_animations_for(obj))
    records = _anim_records(_chunk_payload(data, "TEXTANIM"))
    poly_number = records[0][0]
    uvs = records[0][2][0]["uvs"]
    polygon = obj.data.polygons[poly_number]
    base_layer = obj.data.uv_layers[track.base_uv]
    frame_layer = obj.data.uv_layers[track.frames[0].uv_layer]
    for corner in range(3):
        loop_index = polygon.loop_indices[corner]
        base_uv = tuple(base_layer.data[loop_index].uv)
        frame_uv = tuple(frame_layer.data[loop_index].uv)
        base_px = uv_to_rif_pixels(base_uv[0], base_uv[1],
                                   DEFAULT_UV_PIXELS, DEFAULT_UV_PIXELS)
        frame_px = uv_to_rif_pixels(frame_uv[0], frame_uv[1],
                                    DEFAULT_UV_PIXELS, DEFAULT_UV_PIXELS)
        assert (uvs[corner * 2], uvs[corner * 2 + 1]) == \
            (int(base_px[0]), int(base_px[1]))
        assert (uvs[6 + corner * 2], uvs[6 + corner * 2 + 1]) == \
            (int(frame_px[0]), int(frame_px[1]))
    print("    klatka 0 = Base UV, klatka 1 = jej warstwa UV")


@test(order=122)
def test_texture_animation_truncates_uv_like_the_static_uv_loader():
    """Half-texel values must truncate, not alternate round-to-even widths."""
    obj, _material, track = _animated_cube([(0.0, 0.0)])
    polygon = obj.data.polygons[0]
    base_layer = obj.data.uv_layers[track.base_uv]
    frame_layer = obj.data.uv_layers[track.frames[0].uv_layer]
    for corner, u in enumerate((0.015625, 0.015625, 0.3515625, 0.3515625)):
        index = polygon.loop_indices[corner]
        base_layer.data[index].uv = (u, 0.5)
    for corner, u in enumerate((0.3671875, 0.3671875, 0.703125, 0.703125)):
        index = polygon.loop_indices[corner]
        frame_layer.data[index].uv = (u, 0.5)
    data = build_rif_bytes(
        obj.data, object_name="Cube",
        texture_animations=_builder._texture_animations_for(obj))
    uvs = _anim_records(_chunk_payload(data, "TEXTANIM"))[0][2][0]["uvs"]
    width_zero = uvs[4] - uvs[0]
    width_one = uvs[10] - uvs[6]
    assert width_zero == width_one == 43, (width_zero, width_one, uvs)


@test(order=123)
def test_texture_animation_preview_frame_clamps_and_wraps():
    """Preview + on the last frame wraps to 0; any other overshoot clamps."""
    import inspect

    obj, _material, track = _animated_cube([(0.1, 0.0)])
    placeables = load_package_module("placeables")
    track.preview_frame = len(track.frames) + 1
    placeables._texture_animation_preview_updated(track, bpy.context)
    assert track.preview_frame == 0
    assert obj.data.uv_layers.active.name == track.base_uv
    track.preview_frame = 99
    placeables._texture_animation_preview_updated(track, bpy.context)
    assert track.preview_frame == len(track.frames)
    assert obj.data.uv_layers.active.name == track.frames[-1].uv_layer
    source = inspect.getsource(placeables.RIF_PT_texture_animation.draw)
    assert source.index("for frame_number") < source.index(
        '"rif.anim_frame_add"')
    assert source.index("for frame_number") < source.index(
        '"rif.anim_frame_remove"')
    print("    Preview clamp/wrap; Add/Remove Frame pod listą klatek")


@test(order=124)
def test_texture_animation_is_absent_without_frames():
    """A material with no frames writes no chunk, and the geometry is untouched."""
    obj, _material, _track = _animated_cube([])
    data = build_rif_bytes(
        obj.data, object_name="Cube",
        texture_animations=_builder._texture_animations_for(obj))
    assert not _chunk_payload(data, "TEXTANIM"), "a chunk appeared with no frames"
    payload = _chunk_payload(data, "SHPHEAD1")
    assert _read_i32(payload, 28) == len(obj.data.polygons), \
        "polygon count changed for a static material"


@test(order=125)
def test_texture_animation_reports_a_frame_outside_the_texture():
    """A frame outside 0..1 is an error: the sampler would clamp to the edge."""
    obj, _material, track = _animated_cube([(0.0, 0.0)])
    layer = obj.data.uv_layers[track.frames[0].uv_layer]
    layer.data[0].uv = (1.5, 0.2)
    operators = load_operators()
    problems = operators._texture_anim_problems(bpy.context, [obj])
    assert any("outside" in problem for problem in problems), problems
    print(f"    zgloszone: {problems[0][:64]}...")


@test(order=126)
def test_texture_animation_writes_the_object_track_flags():
    """UV Interpolation is bit 0x8 and Loop off is noloop 0x4."""
    obj, _material, _track = _animated_cube(
        [(0.1, 0.0)], speed=3.0, uv_interpolation=True, loop=False)
    data = build_rif_bytes(
        obj.data, object_name="Cube",
        texture_animations=_builder._texture_animations_for(obj))
    sequence = _anim_records(_chunk_payload(data, "TEXTANIM"))[0][2][0]
    assert sequence["speed"] == round(3.0 * 65536), sequence["speed"]
    assert sequence["flags"] & 0x8, sequence["flags"]
    assert sequence["flags"] & 0x4, sequence["flags"]


@test(order=127)
def test_texture_animation_export_keeps_the_base_uv_untouched():
    """Exporting animation reads the Base UV; it never rewrites its values."""
    obj, _material, track = _animated_cube([(0.1, 0.0)])
    base = obj.data.uv_layers[track.base_uv]
    before = [tuple(entry.uv) for entry in base.data]
    build_rif_bytes(
        obj.data, object_name="Cube",
        texture_animations=_builder._texture_animations_for(obj))
    assert [tuple(entry.uv) for entry in base.data] == before


@test(order=128)
def test_texture_animation_editmode_addframe_and_panel_name():
    """Add Frame must copy through bmesh when the mesh's layer data is empty."""
    import inspect

    placeables = load_package_module("placeables")
    source = inspect.getsource(placeables.RIF_OT_anim_frame_add.execute)
    assert "bmesh.from_edit_mesh" in source
    assert '"EDIT"' in source
    assert placeables.RIF_PT_texture_animation.bl_label == "AvP Texture Animation"
    print("    Edit Mode copy przez bmesh; panel AvP Texture Animation")


@test(order=160)
def test_library_keeps_same_named_textures_from_different_folders_apart():
    """Two `Apc01.png` files in different folders stay two different images.

    `Envrnmts\\Caverns\\Apc01.RIM` and `Envrnmts\\Invasion\\Apc01.RIM` are
    different pictures with the same file name, and 109 names in the game are
    like that. Matching loaded images by name handed the Invasion material the
    Caverns skin, which is exactly what the level then drew.
    """
    import tempfile

    texture_import = load_package_module("rif.texture_import")
    root = Path(tempfile.mkdtemp(prefix="rif_lib_"))
    try:
        _write_png(root / "graphics" / "Env" / "Caverns" / "Apc01.png",
                   (255, 0, 0, 255))
        _write_png(root / "graphics" / "Env" / "Invasion" / "Apc01.png",
                   (0, 0, 255, 255))
        report, materials = texture_import.import_texture_library(root)
        assert len(materials) == 2, len(materials)
        files = {_image_filepath(material) for material in materials}
        assert len(files) == 2, f"one image served both textures: {files}"
        by_name = {material.name.lower(): _image_filepath(material)
                   for material in materials}
        caverns = next(path for name, path in by_name.items()
                       if "caverns" in name)
        invasion = next(path for name, path in by_name.items()
                        if "invasion" in name)
        assert "caverns" in caverns.lower(), caverns
        assert "invasion" in invasion.lower(), invasion
        print(f"    dwa obrazy: {len(files)}")
    finally:
        import shutil

        shutil.rmtree(root, ignore_errors=True)


@test(order=161)
def test_library_relinks_a_material_that_points_at_the_wrong_file():
    """A library built by an older version is repaired on the next run.

    Reused materials are not rebuilt -- that would reload a thousand textures --
    so the image is checked against the material's own file and corrected when
    it disagrees.
    """
    import tempfile

    texture_import = load_package_module("rif.texture_import")
    root = Path(tempfile.mkdtemp(prefix="rif_lib_"))
    try:
        _write_png(root / "graphics" / "Env" / "Caverns" / "Apc01.png",
                   (255, 0, 0, 255))
        _write_png(root / "graphics" / "Env" / "Invasion" / "Apc01.png",
                   (0, 0, 255, 255))
        texture_import.import_texture_library(root)
        found = {material.name.lower(): material
                 for material in bpy.data.materials
                 if "apc01" in material.name.lower()}
        invasion = next(material for name, material in found.items()
                        if "invasion" in name)
        caverns = next(material for name, material in found.items()
                       if "caverns" in name)
        # Simulate the old bug: the Invasion material shows the Caverns picture.
        node = next(entry for entry in invasion.node_tree.nodes
                    if entry.type == "TEX_IMAGE")
        node.image = next(entry for entry in caverns.node_tree.nodes
                          if entry.type == "TEX_IMAGE").image
        report, _materials = texture_import.import_texture_library(root)
        assert report.images_relinked == 1, report
        assert "invasion" in _image_filepath(invasion).lower(), \
            _image_filepath(invasion)
        print("    material przelaczony na wlasciwy plik")
    finally:
        import shutil

        shutil.rmtree(root, ignore_errors=True)


@test(order=175)
def test_a_fragment_piece_keeps_its_own_texture():
    """A piece's material is resolved against the level's texture list.

    A glass pane breaks into cell pieces that name their own material, and a
    piece's geometry goes into SHPFRAGS rather than into an object of its own, so
    its mesh never reached the level's texture list: the piece kept a stale
    per-material index and drew an unrelated texture in game.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    builder = load_package_module("rif.builder")

    parent = _cubes_at([(0.0, 0.0, 0.0)])[0]
    parent.rif_fragments = True
    parent.rif_destructible = True

    def textured_mesh(name, rim_path):
        """Return a one-quad mesh whose material names one RIM file."""
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                          (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)], [], [(0, 1, 2, 3)])
        mesh.update()
        material = bpy.data.materials.new(name)
        material["RIM_PATH"] = rim_path
        mesh.materials.append(material)
        return mesh

    parent.data = textured_mesh("PaneMesh", "graphics\\common\\glass.RIM")
    piece = bpy.data.objects.new(
        "Cell", textured_mesh("CellMesh", "graphics\\common\\glass.RIM"))
    bpy.context.collection.objects.link(piece)
    piece.parent = parent
    bpy.context.view_layer.update()

    paths = ["envrnmts\\genshd1\\hex upper.RIM", "common\\glass.RIM"]
    fragments = builder._fragments_for(parent, paths)
    assert fragments is not None, "the piece did not reach SHPFRAGS"

    # The piece names its own material; with the list given its index is the
    # list's, which is what the chunk's polygons store. Glass is SECOND in the
    # list, so 2 (position 1, plus 1) tells a name found in the list from the
    # slot fallback (slot 0, plus 1, = 1).
    indices = builder._resolve_bitmap_indices(piece.data, paths)
    assert indices == [2], indices
    print("    kawalek uzywa wlasnej tekstury z listy poziomu")


@test(order=176)
def test_slot_sizes_follow_texture_numbers_from_1():
    """A slot's size is read at its texture number minus 1 in the level's list.

    `_slot_sizes_for` is the one place a texture number (from 1) is turned back
    into a list position. Two textures of different sizes tell a right
    subtraction from a missing one, and a number outside 1..len names no
    texture and gets the default size.
    """
    builder = load_package_module("rif.builder")
    paths = ["a.RIM", "b.RIM"]
    sizes = {"a.RIM": (64, 32), "b.RIM": (256, 128)}
    got = builder._slot_sizes_for([1, 2], paths, sizes)
    assert got == [(64, 32), (256, 128)], got
    default = (builder.DEFAULT_UV_PIXELS, builder.DEFAULT_UV_PIXELS)
    got = builder._slot_sizes_for([0, 3], paths, sizes)
    assert got == [default, default], got
    print("    texture 1 -> a.RIM's size, 2 -> b.RIM's; 0 and 3 -> the default")


@test(order=177)
def test_more_textures_than_a_polygon_can_name_is_refused():
    """4095 textures export; 4096 are refused rather than wrapped to texture 0.

    A polygon keeps its texture number in 12 bits, so with numbers from 1 the
    4096th texture would be stored as 0.
    """
    builder = load_package_module("rif.builder")
    builder._build_bmpnames([f"t{i}.RIM" for i in range(4095)])
    try:
        builder._build_bmpnames([f"t{i}.RIM" for i in range(4096)])
    except ValueError as error:
        print(f"    4096 textures refused: {error}")
    else:
        raise AssertionError("4096 textures were not refused")
