"""Export frame, units, module count, global scale, and scene-scope tests."""


from tests.tests_functions_library import (
    _PanelHost,
    _chunk_payload,
    _clear_scene,
    _cubes_at,
    _find_all_chunks,
    _find_chunk,
    _make_cube,
    _make_cubes,
    bpy,
    build_rif_bytes,
    build_rif_level,
    load_operators,
    rif_lighting,
    struct,
    test,
)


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
