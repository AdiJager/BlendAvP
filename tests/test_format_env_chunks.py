"""ENVDT, AVPSTART, and AVPENVIR level-chunk tests."""


from tests.tests_functions_library import (
    _find_chunk,
    _make_cube,
    _read_i32,
    _read_u32,
    build_rif_level,
    test,
)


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
