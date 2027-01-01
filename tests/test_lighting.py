"""Lighting, prelight, ambient, and light chunk tests."""


from tests.tests_functions_library import (
    _find_all_chunks,
    _find_chunk,
    _make_cube,
    _make_cubes,
    _read_f32,
    _read_i32,
    _read_i32x3,
    _read_u32,
    _reference_vertex_intensity,
    _shphead1_of,
    bpy,
    build_rif_bytes,
    build_rif_level,
    load_operators,
    rif_lighting,
    test,
)


@test(order=35)
def test_lightset_present_in_level_mode():
    """build_rif_level output contains LIGHTSET on the env tree."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl")
    assert b"LIGHTSET" in data, "LIGHTSET missing from level RIF"


@test(order=36)
def test_ltsethdr_name_padded_to_8():
    """LTSETHDR payload is exactly 12 bytes (8-char name + 4-byte pad)."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", light_set_name="MYLIGHTS")
    idx, size = _find_chunk(data, "LTSETHDR")
    assert idx > 0, "LTSETHDR missing"
    assert size == 24, f"LTSETHDR size should be 24, got {size}"
    name = data[idx + 12:idx + 20]
    assert name == b"MYLIGHTS", f"name = {name!r}"


@test(order=37)
def test_ambience_value_roundtrip():
    """AMBIENCE carries the ambient argument in 16.16, as the engine reads it.

    `Avpview.c:641` does `GlobalAmbience = VDB_Ambience >> 8`, so a payload equal
    to the plain 0..255 level arrives as zero. The test asserts the shift rather
    than the raw number, which is what it used to do.
    """
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", ambient=200)
    idx, size = _find_chunk(data, "AMBIENCE")
    assert idx > 0, "AMBIENCE missing"
    assert size == 16, f"AMBIENCE size should be 16, got {size}"
    ambience = _read_i32(data, idx + 12)
    assert ambience == 200 << 8, f"ambience = {ambience}"
    assert ambience >> 8 == 200, f"engine would read {ambience >> 8}"


@test(order=38)
def test_litscale_payload_size():
    """LITSCALE chunk is 52 bytes total (12 header + 40 payload)."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_litscale=True)
    idx, size = _find_chunk(data, "LITSCALE")
    assert idx > 0, "LITSCALE missing"
    assert size == 52, f"LITSCALE size should be 52, got {size}"


@test(order=39)
def test_stdlight_payload_layout():
    """One STDLIGHT per light spec, 96 bytes total (12 + 84)."""
    obj = _make_cube()
    # Light specs carry RIF millimetres, already axis-converted. The operator
    # does that conversion in `_collect_scene_lights`, so the builder never
    # rescales and both the record and the prelight bake agree on one space.
    lights = [{"location": (1000, -3000, 2000), "brightness": 200}]
    data = build_rif_level([obj], "lvl", lights=lights)
    idx, size = _find_chunk(data, "STDLIGHT")
    assert idx > 0, "STDLIGHT missing"
    assert size == 96, f"STDLIGHT size should be 96, got {size}"
    # location at payload offset +4 (after i32 light_number)
    x = _read_i32(data, idx + 12 + 4)
    y = _read_i32(data, idx + 12 + 8)
    z = _read_i32(data, idx + 12 + 12)
    assert (x, y, z) == (1000, -3000, 2000), f"got {(x, y, z)}"
    # brightness at payload offset +52 (4 + 12 + 36)
    brightness = _read_i32(data, idx + 12 + 52)
    assert brightness == 200, f"brightness = {brightness}"


@test(order=41)
def test_prelight_on_keeps_shape_flags_clear():
    """SHPHEAD1.flags must be 0 when prelight is on.

    ShapeFlag_PreLit (shape.h:421) and SHAPE_FLAG_EXTERNALFILE
    (SHPCHUNK.HPP:15) are both 0x00001000. Writing the bit made
    Projload.cpp:1974 treat our level shapes as imported shapes, so no
    module was registered and the level rendered empty. Prelight is
    activated by the SHPVTINT chunk instead (Projload.cpp:1455).
    """
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_prelight=True)
    idx, _size = _shphead1_of(data)
    flags = _read_i32(data, idx + 12)
    assert not (flags & 0x00001000), \
        f"SHAPE_FLAG_EXTERNALFILE / ShapeFlag_PreLit must stay clear, " \
        f"flags = 0x{flags:08X}"
    assert not (flags & 0x01), "ShapeFlag_3DS_AxisFlip must not be set"
    assert _find_chunk(data, "SHPVTINT")[0] > 0, \
        "prelight must still travel in a SHPVTINT chunk"


@test(order=42)
def test_prelight_off_clears_shape_flags():
    """Without prelight the only flag left is RECENTRED.

    The shape is still recentred -- every module the exporter writes is -- so
    SHAPE_FLAG_RECENTRED (0x2000) belongs on it whether or not prelight data is
    written. What must never appear is the prelight/external-file bit 0x1000.
    """
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_prelight=False)
    idx, _size = _shphead1_of(data)
    flags = _read_i32(data, idx + 12)
    assert flags == 0x00002000, f"flags = 0x{flags:08X}"
    assert flags & 0x00001000 == 0, f"flags = 0x{flags:08X}"
    assert _find_chunk(data, "SHPVTINT")[0] < 0, "SHPVTINT must be absent"


@test(order=43)
def test_exported_flags_never_set_the_external_file_bit():
    """No export path may raise SHAPE_FLAG_EXTERNALFILE (0x1000).

    This is the regression test for the S6 F9 root cause: bit 0x1000 sends
    level shapes down Projload.cpp:1974 (imported shape), where the loader
    uses a stale object pointer and never calls copy_to_module().
    """
    obj = _make_cube()
    for kwargs in ({"include_prelight": True}, {"include_prelight": False}):
        data = build_rif_level([obj], "lvl", **kwargs)
        idx, _size = _shphead1_of(data)
        flags = _read_i32(data, idx + 12)
        assert flags & 0x00001000 == 0, \
            f"flags 0x{flags:08X} raises SHAPE_FLAG_EXTERNALFILE ({kwargs})"
    data = build_rif_bytes(obj.data, object_name=obj.name)
    idx, _size = _find_chunk(data, "SHPHEAD1")
    flags = _read_i32(data, idx + 12)
    assert flags & 0x00001000 == 0, f"single-mesh flags 0x{flags:08X}"


@test(order=44)
def test_shape_flags_override_zero_is_honoured():
    """shape_flags_override=0 must win over include_prelight.

    This is diagnostic step D1 from HANDOFF_S6_F7. The operator used to
    collapse a 0 override to None (`value or None`), so D1 was untestable.
    """
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_prelight=True,
                           shape_flags_override=0)
    idx, _size = _shphead1_of(data)
    flags = _read_i32(data, idx + 12)
    assert flags == 0, f"flags = 0x{flags:08X}"


@test(order=45)
def test_shpvtint_emitted_by_default():
    """Level mode emits exactly one SHPVTINT per RBOBJECT."""
    objs = _make_cubes(2)
    data = build_rif_level(objs, "lvl", include_prelight=True)
    svic = _find_all_chunks(data, "SHPVTINT")
    robj = _find_all_chunks(data, "RBOBJECT")
    assert len(robj) == 2, f"expected 2 RBOBJECT, got {len(robj)}"
    assert len(svic) == 2, f"expected 2 SHPVTINT, got {len(svic)}"


@test(order=46)
def test_shpvtint_absent_when_prelight_off():
    """No SHPVTINT is written when prelight is disabled."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_prelight=False)
    assert _find_chunk(data, "SHPVTINT")[0] < 0, "SHPVTINT must be absent"


@test(order=47)
def test_shpvtint_num_vertices_matches_shphead1():
    """SHPVTINT.num_vertices equals the linked SHPHEAD1.num_verts.

    VertexIntensity_Standard_Opt indexes Global_EID_IPtr[] by vertex number
    without a bounds check, so a mismatch reads past the array.
    """
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_prelight=True)
    hdr_idx, hdr_size = _shphead1_of(data)
    num_verts = _read_i32(data, hdr_idx + 12 + 24)
    svic_idx, svic_size = _find_chunk(data, "SHPVTINT")
    assert svic_idx > 0, "SHPVTINT missing"
    light_set = data[svic_idx + 12:svic_idx + 20]
    assert light_set == b"NORMALLT", f"light set = {light_set!r}"
    count = _read_i32(data, svic_idx + 12 + 12)
    assert count == num_verts, f"count {count} != num_verts {num_verts}"
    body = (svic_size - 12) - 16
    assert body == 4 * num_verts, f"intensity body = {body}"


@test(order=48)
def test_prelight_colour_packs_rgb_correctly():
    """prelight_colour is written as packed 0x00RRGGBB per vertex."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_prelight=True,
                           prelight_colour=0x00804020)
    svic_idx, _size = _find_chunk(data, "SHPVTINT")
    first = _read_u32(data, svic_idx + 12 + 16)
    assert first == 0x00804020, f"intensity[0] = 0x{first:08X}"


@test(order=49)
def test_lightscale_payload_is_40_bytes():
    """LITSCALE payload is 40 bytes — the 44-byte form shifted the subtree."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_litscale=True)
    idx, size = _find_chunk(data, "LITSCALE")
    assert idx > 0, "LITSCALE missing"
    assert size - 12 == 40, f"payload = {size - 12}"
    assert _read_i32(data, idx + 12) == 0, "LightMode should be 0"
    assert abs(_read_f32(data, idx + 16) - 1.0) < 1e-6, "prelight_multiply"


@test(order=51)
def test_bake_matches_engine_formula():
    """Baked values equal an independent port of the engine's C code."""
    lights = [{"location": (1200, -3400, 500), "colour": 0xFFB060,
               "brightness": rif_lighting.ONE_FIXED * 2, "range": 12000}]
    cases = [
        ((0, 0, 0), (0.0, 0.0, 1.0), 0x00202020),
        ((4000, 0, 0), (-1.0, 0.0, 0.0), 0x00000000),
        ((-2500, 1500, 800), (0.577, 0.577, 0.577), 0x00404040),
        ((9000, 0, 0), (1.0, 0.0, 0.0), 0x00101010),
    ]
    for vertex, normal, base in cases:
        got = rif_lighting.bake_vertex_intensities(
            [vertex], [normal], lights, base_colour=base)[0]
        want = _reference_vertex_intensity(vertex, normal, lights, base)
        assert got == want, f"{vertex}: {hex(got)} != {hex(want)}"


@test(order=52)
def test_bake_no_lights_passes_base_through():
    """With no lights the base colour is returned unchanged."""
    for base in (0x00000000, 0x00FFFFFF, 0x00204060):
        out = rif_lighting.bake_vertex_intensities(
            [(100, -200, 300)], [(0.0, 0.0, 1.0)], [], base_colour=base)
        assert out == [base], hex(out[0])


@test(order=53)
def test_bake_falloff_is_monotonic():
    """A vertex further from the light is never brighter."""
    lights = [{"location": (0, 0, 0), "colour": 0xFFFFFF,
               "brightness": rif_lighting.ONE_FIXED, "range": 20000}]
    values = [
        rif_lighting.bake_vertex_intensities(
            [(d, 0, 0)], [(-1.0, 0.0, 0.0)], lights, base_colour=0)[0]
        for d in (500, 2000, 5000, 10000, 19000)
    ]
    assert all(values[i] >= values[i + 1] for i in range(len(values) - 1)), \
        [hex(v) for v in values]


@test(order=54)
def test_bake_out_of_range_contributes_nothing():
    """A light beyond its own range leaves only the base colour."""
    lights = [{"location": (100000, 0, 0), "range": 1000,
               "brightness": rif_lighting.ONE_FIXED, "colour": 0xFFFFFF}]
    out = rif_lighting.bake_vertex_intensities(
        [(0, 0, 0)], [(1.0, 0.0, 0.0)], lights, base_colour=0x00000000)
    assert out == [0], hex(out[0])


@test(order=55)
def test_bake_facing_vertex_beats_facing_away():
    """Normals pointing at the light receive more light than those away."""
    lights = [{"location": (0, 0, 0), "range": 20000,
               "brightness": rif_lighting.ONE_FIXED, "colour": 0xFFFFFF}]
    facing = rif_lighting.bake_vertex_intensities(
        [(5000, 0, 0)], [(-1.0, 0.0, 0.0)], lights, base_colour=0)[0]
    away = rif_lighting.bake_vertex_intensities(
        [(5000, 0, 0)], [(1.0, 0.0, 0.0)], lights, base_colour=0)[0]
    assert facing > away, (hex(facing), hex(away))


@test(order=56)
def test_bake_for_object_translates_lights():
    """bake_for_object must express lights relative to the object origin."""
    light = [{"location": (10000, 0, 0), "range": 20000,
              "brightness": rif_lighting.ONE_FIXED, "colour": 0xFFFFFF}]
    local = rif_lighting.bake_for_object(
        (5000, 0, 0), [(5000, 0, 0)], [(1.0, 0.0, 0.0)], light,
        base_colour=0)[0]
    direct = rif_lighting.bake_vertex_intensities(
        [(5000, 0, 0)], [(1.0, 0.0, 0.0)], [{"location": (5000, 0, 0),
                                            "range": 20000,
                                            "brightness":
                                            rif_lighting.ONE_FIXED,
                                            "colour": 0xFFFFFF}],
        base_colour=0)[0]
    assert local == direct, (hex(local), hex(direct))


@test(order=57)
def test_level_writes_baked_intensities_verbatim():
    """object_intensities reach SHPVTINT byte-for-byte."""
    obj = _make_cube()
    num_verts = len(obj.data.vertices)
    baked = [0x00112233 + i for i in range(num_verts)]
    data = build_rif_level([obj], "lvl", include_prelight=True,
                           object_intensities=[baked])
    idx, size = _find_chunk(data, "SHPVTINT")
    assert idx > 0, "SHPVTINT missing"
    count = _read_i32(data, idx + 12 + 12)
    assert count == num_verts, f"count {count} != {num_verts}"
    written = [_read_u32(data, idx + 12 + 16 + 4 * i) for i in range(count)]
    assert written == baked, (written[:4], baked[:4])


@test(order=58)
def test_bake_uses_world_space_not_local():
    """Geometry away from the origin must be lit where the light actually is.

    Regression test: the baker was handed object-LOCAL vertices while the lights
    were in world space, so an object standing away from the origin only lit up
    where it crossed point 0,0,0. In game that read as "the point light only
    bakes into point 0,0,0", while runtime lighting of the player looked correct.
    """
    operators = load_operators()

    obj = _make_cube()
    # Move the object 10 m along X, then light it where it now stands.
    obj.location = (10.0, 0.0, 0.0)
    bpy.context.view_layer.update()

    verts, normals = operators._object_world_geometry(obj)
    xs = sorted(v[0] for v in verts)
    assert xs[0] >= 9 * 1000, f"vertices are not in world space: {xs[:3]}"

    # A light beside the object must produce a non-zero intensity.
    light = {"location": (10_500, 0, 0), "range": 20_000,
             "brightness": rif_lighting.ONE_FIXED, "colour": 0xFFFFFF}
    baked = operators._bake_object_lights([obj], [light], 0)
    assert baked[0], "the baker returned nothing"
    assert any(v != 0 for v in baked[0]), \
        "a light standing beside the object lit nothing"


@test(order=59)
def test_collected_light_positions_are_rif_millimetres():
    """A collected light spec must be in RIF millimetres, like the vertices.

    Regression test: the spec carried Blender metres, so a lamp 10.5 m away
    looked 10.5 units from the origin while SHPRAWVT vertices are in
    millimetres. The baker compares the two directly, so only geometry within a
    few millimetres of the RIF origin was lit — "the light bakes only into point
    0,0,0" even after the object transform was handled correctly.
    """
    operators = load_operators()

    light_data = bpy.data.lights.new(name="LampData", type="POINT")
    light_data.energy = 1000.0
    light_data.color = (1.0, 1.0, 1.0)
    lamp = bpy.data.objects.new("Lamp", light_data)
    bpy.context.collection.objects.link(lamp)
    lamp.location = (2.0, 3.0, 4.0)
    bpy.context.view_layer.update()

    lights, _skipped, _dark = operators._collect_scene_lights(bpy.context, 25.0)
    assert lights, "no light collected"
    location = lights[0]["location"]
    # blender_to_rif_axis maps (x, y, z) -> (x, -z, y), then metres -> mm.
    assert location == (2000, -4000, 3000), location
    assert all(isinstance(v, int) for v in location), \
        f"locations must be ints for the i32 STDLIGHT record: {location}"


@test(order=60)
def test_stdlight_runtime_flag_is_opt_in():
    """LOFlag_Runtime (0x10) is only set when emit_runtime_lights is on."""
    obj = _make_cube()
    lights = [{"location": (0, 0, 1000), "colour": 0x00FFFFFF,
               "brightness": rif_lighting.ONE_FIXED, "range": 15000}]

    plain = build_rif_level([obj], "lvl", lights=lights,
                            emit_runtime_lights=False)
    idx, _size = _find_chunk(plain, "STDLIGHT")
    assert idx > 0, "STDLIGHT missing"
    local_flags = _read_i32(plain, idx + 12 + 72)
    assert not (local_flags & 0x10), f"flags 0x{local_flags:08X}"

    runtime = build_rif_level([obj], "lvl", lights=lights,
                              emit_runtime_lights=True)
    idx, _size = _find_chunk(runtime, "STDLIGHT")
    local_flags = _read_i32(runtime, idx + 12 + 72)
    assert local_flags & 0x10, f"flags 0x{local_flags:08X}"


@test(order=61)
def test_stdlight_written_fields_match_spec():
    """STDLIGHT carries the light's position, range and colour verbatim."""
    obj = _make_cube()
    # Specs are in RIF millimetres already; see test_stdlight_payload_layout.
    lights = [{"location": (1000, -3000, 2000), "colour": 0x00123456,
               "brightness": rif_lighting.ONE_FIXED, "range": 12345}]
    data = build_rif_level([obj], "lvl", lights=lights)
    idx, size = _find_chunk(data, "STDLIGHT")
    assert idx > 0, "STDLIGHT missing"
    assert size == 96, f"STDLIGHT size {size}"
    x, y, z = _read_i32x3(data, idx + 12 + 4)
    assert (x, y, z) == (1000, -3000, 2000), f"location {(x, y, z)}"
    # brightness/spread/range at payload offsets 52/56/60.
    assert _read_i32(data, idx + 12 + 52) == rif_lighting.ONE_FIXED
    assert _read_i32(data, idx + 12 + 60) == 12345
    assert _read_u32(data, idx + 12 + 64) == 0x00123456


@test(order=62)
def test_bake_spot_cone_limits_the_light():
    """A spot lights only inside its cone; the engine has no cone code."""
    half = 0.5236 / 2                      # 30 degrees full angle
    cos_inner, cos_outer = rif_lighting.spot_cosines(half, 0.0)
    spot = {
        "location": (0, 0, 0), "colour": 0xFFFFFF,
        "brightness": rif_lighting.power_to_brightness(1000.0),
        "range": 25000, "direction": (0.0, 0.0, 1.0),
        "spot_cos_inner": cos_inner, "spot_cos_outer": cos_outer,
    }
    # Directly ahead (inside the cone) versus straight behind (outside it).
    inside = rif_lighting.bake_vertex_intensities(
        [(0, 0, 1000)], [(0.0, 0.0, -1.0)], [spot], base_colour=0)[0]
    outside = rif_lighting.bake_vertex_intensities(
        [(0, 0, -1000)], [(0.0, 0.0, 1.0)], [spot], base_colour=0)[0]
    assert inside > 0, "the cone centre must be lit"
    assert outside == 0, f"outside the cone got {hex(outside)}"

    # An omni light at the same spot does reach the point behind it.
    omni = {k: v for k, v in spot.items()
            if k not in ("direction", "spot_cos_inner", "spot_cos_outer")}
    behind_omni = rif_lighting.bake_vertex_intensities(
        [(0, 0, -1000)], [(0.0, 0.0, 1.0)], [omni], base_colour=0)[0]
    assert behind_omni > 0, "an omni light should still reach behind itself"


@test(order=63)
def test_spot_cosines_shrink_with_blend():
    """A larger spot_blend widens the soft edge of the cone.

    Widening the soft band means the *inner* cone narrows. A narrower cone has
    a *larger* cosine, so the inner cosine must rise above the outer one, not
    fall below it. The original assertion had this backwards, which is why it
    failed even though spot_cosines was correct.
    """
    hard = rif_lighting.spot_cosines(0.5, 0.0)
    soft = rif_lighting.spot_cosines(0.5, 0.5)
    assert hard[0] == hard[1], "no blend means no soft edge"
    assert soft[0] > soft[1], "blend must shrink the inner cone"
    assert soft[0] > hard[0], "the inner angle must narrow as blend grows"
    assert soft[1] == hard[1], "the outer angle must not move"


@test(order=64)
def test_power_to_brightness_scales_linearly_below_the_ceiling():
    """Below the ceiling, brightness is proportional to Blender's Power.

    `LightBright` is documented as "0->1 Fixed Point" (prototyp.h:772), so the
    engine cannot represent more than ONE_FIXED; the exporter clamps there.
    """
    one = rif_lighting.power_to_brightness(125.0)
    two = rif_lighting.power_to_brightness(250.0)
    assert two == 2 * one, (one, two)
    assert rif_lighting.power_to_brightness(0.0) == 0
    assert one < rif_lighting.BRIGHTNESS_CEILING


@test(order=65)
def test_power_to_brightness_clamps_at_one_fixed():
    """A very bright lamp saturates at ONE_FIXED rather than overflowing."""
    assert rif_lighting.power_to_brightness(1e9) == rif_lighting.ONE_FIXED
    assert rif_lighting.BRIGHTNESS_CEILING == rif_lighting.ONE_FIXED
    raw = rif_lighting.power_to_brightness(100000.0)
    assert raw == rif_lighting.BRIGHTNESS_CEILING


@test(order=66)
def test_brightness_anchor_is_mid_grey():
    """The documented anchor must actually produce mid-grey in a bake.

    This is the regression test for "the room is black in-game": the anchor
    states that BLENDER_REFERENCE_POWER_W at BLENDER_REFERENCE_DISTANCE_M
    reads as roughly half scale, and that has to hold through the real bake,
    not just in the arithmetic.
    """
    watts = rif_lighting.BLENDER_REFERENCE_POWER_W
    metres = rif_lighting.BLENDER_REFERENCE_DISTANCE_M
    brightness = rif_lighting.effective_brightness(
        watts, rif_lighting.DEFAULT_LIGHT_RANGE_MM)
    assert brightness < rif_lighting.BRIGHTNESS_CEILING, \
        "the anchor must not already be clipped"
    light = {"location": (0, 0, 0), "colour": 0xFFFFFF,
             "brightness": brightness,
             "range": rif_lighting.DEFAULT_LIGHT_RANGE_MM}
    value = rif_lighting.bake_vertex_intensities(
        [(int(metres * 1000), 0, 0)], [(-1.0, 0.0, 0.0)], [light],
        base_colour=0)[0]
    level = (value >> 8) & 255
    assert 80 <= level <= 160, f"anchor gave {level}/255, expected mid-grey"


@test(order=67)
def test_world_ambient_uses_colour_and_strength():
    """World colour is scaled by World strength and packed as 0x00RRGGBB."""
    assert rif_lighting.world_ambient_colour((1.0, 1.0, 1.0), 1.0) == 0xFFFFFF
    assert rif_lighting.world_ambient_colour((1.0, 1.0, 1.0), 0.0) == 0x000000
    packed = rif_lighting.world_ambient_colour((0.0, 0.0, 1.0), 1.0)
    assert packed == 0x0000FF, hex(packed)
    grey = rif_lighting.world_ambient_colour((0.5, 0.5, 0.5), 1.0)
    assert (grey >> 16) == ((grey >> 8) & 255) == (grey & 255)
    assert rif_lighting.world_ambient_level((1.0, 1.0, 1.0), 0.5) == 128


@test(order=68)
def test_level_without_lights_writes_no_stdlight():
    """No lights passed means no STDLIGHT at all.

    A fabricated fallback light used to be written here. It lit the player and
    NPCs by itself (they read exactly these chunks) and silently invalidated
    lighting tests, so the LIGHTSET must stay empty instead.
    """
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_prelight=True)
    assert b"LIGHTSET" in data, "LIGHTSET itself is still required"
    assert _find_chunk(data, "STDLIGHT")[0] < 0, \
        "a level with no lights must not gain one"
    assert b"AMBIENCE" in data, "AMBIENCE still has to reach the engine"
