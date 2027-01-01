"""Vertex lighting bake and spot-cone tests."""


from tests.tests_functions_library import (
    _find_chunk,
    _make_cube,
    _read_i32,
    _read_u32,
    _reference_vertex_intensity,
    build_rif_level,
    rif_lighting,
    test,
)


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
