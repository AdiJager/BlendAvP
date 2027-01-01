"""Surface flags, fragment texture, slot sizes, and texture limits."""


from tests.tests_functions_library import (
    _cubes_at,
    _ensure_alt_properties,
    _ensure_surface_properties,
    _make_cube,
    bpy,
    load_package_module,
    test,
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
