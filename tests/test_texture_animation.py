"""Texture animation chunk, UV, preview, and edit-mode tests."""


from tests.tests_functions_library import (
    DEFAULT_UV_PIXELS,
    _anim_records,
    _animated_cube,
    _builder,
    _chunk_payload,
    _read_i32,
    bpy,
    build_rif_bytes,
    load_validator_module,
    load_package_module,
    test,
    uv_to_rif_pixels,
)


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
    objects = load_validator_module("checks.objects")
    problems = objects._texture_anim_problems(bpy.context, [obj])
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
