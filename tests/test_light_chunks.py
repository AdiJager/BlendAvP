"""Light chunk layout tests."""


from tests.tests_functions_library import (
    _find_chunk,
    _make_cube,
    _read_f32,
    _read_i32,
    _read_i32x3,
    _read_u32,
    build_rif_level,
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
