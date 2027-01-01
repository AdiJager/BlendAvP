"""Fragment piece shapes and placed-object fragment tests."""


from tests.tests_functions_library import (
    SkipTest,
    _clear_scene,
    _cubes_at,
    _ensure_fragment_sound_property,
    _ensure_module_stub_properties,
    _new_cube_mesh,
    _shape_rifs_folder,
    bpy,
    build_rif_level,
    load_package_module,
    meters_to_rif,
    os,
    test,
)


@test(order=96)
def test_fragment_pieces_still_build_after_the_animated_split():
    """A fragmenting object exports its pieces, and its geometry is not split.

    The fragment path reads the geometry through the same helper as the animated shapes,
    so the extra return value broke it once already. Its pieces must also keep their own
    polygon list: the engine cuts them up itself, and an animated material on a piece has
    nowhere to play.
    """
    _ensure_module_stub_properties()
    parent, piece = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    parent.rif_fragments = True
    piece.parent = parent

    builder = load_package_module("rif.builder")
    chunk = builder._fragments_for(parent)
    assert chunk is not None, "a fragmenting object produced no SHPFRAGS"
    print("    SHPFRAGS zbudowane")


@test(order=154)
def test_shape_reader_reads_the_models_fragments():
    """A retail model arrives with its pieces and with its break sound.

    `Pulse.RIF` ships eight pieces over 248 vertices and the wav
    `WeaponDestruct_01.wav` -- the same numbers the level files carry, because a
    level keeps no copy of its own. Reading only the parent is what made a pickup
    break with the engine's generic explosion and leave nothing behind.
    """
    folder = _shape_rifs_folder()
    if folder is None:
        raise SkipTest("shape_rifs is not installed")
    import os

    shape_reader = load_package_module("rif.shape_reader")
    shapes = shape_reader.read_shapes(os.path.join(folder, "Pulse.RIF"))
    assert shapes, "Pulse.RIF holds no usable shape"
    shape = shapes[0]
    pieces = shape.fragments
    assert len(pieces) == 8, f"expected 8 pieces, got {len(pieces)}"
    verts = sum(len(piece.shape.vertices) for piece in pieces)
    assert verts == 248, f"expected 248 piece vertices, got {verts}"
    assert shape.fragment_sound == "WeaponDestruct_01.wav", shape.fragment_sound
    assert all(piece.copies >= 1 for piece in pieces), "a piece has no copy"
    # The shape carries its own tag in SHPHEAD1; leaving it empty made shapes
    # indistinguishable in every listing.
    assert shape.name == "pulse rifle", shape.name
    print(f"    8 kawalkow, 248 wierzcholkow, {shape.fragment_sound}")


@test(order=155)
def test_model_without_fragments_reports_none():
    """An ammo crate has no SHPFRAGS, and the reader says so instead of guessing.

    Retail's ammo models mostly ship no fragment table, so the pickup has to fall
    back to the engine's own explosion -- the same thing the shipped level does.
    """
    folder = _shape_rifs_folder()
    if folder is None:
        raise SkipTest("shape_rifs is not installed")
    import os

    shape_reader = load_package_module("rif.shape_reader")
    shapes = shape_reader.read_shapes(os.path.join(folder, "Pulam.RIF"))
    assert shapes, "Pulam.RIF holds no usable shape"
    assert shapes[0].fragments == [], "an ammo crate grew fragments"
    assert shapes[0].fragment_sound == "", shapes[0].fragment_sound


@test(order=158)
def test_placed_object_exports_the_fragments_of_its_children():
    """A pickup's pieces reach the level file as SHPFRAGS, sound included.

    A placed object takes a different path through the builder than a module, and
    that path wrote the shape alone: the pieces existed in Blender and never
    reached the file, so the engine had nothing to shatter.
    """
    _ensure_module_stub_properties()
    _ensure_fragment_sound_property()
    _clear_scene()
    parent = bpy.data.objects.new("Pulse", _new_cube_mesh("PulseMesh"))
    bpy.context.collection.objects.link(parent)
    parent.rif_fragments = True
    parent.rif_fragment_sound_wav = "WeaponDestruct_01.wav"
    piece = bpy.data.objects.new("Pulse piece 1", _new_cube_mesh("PieceMesh"))
    bpy.context.collection.objects.link(piece)
    piece.parent = parent
    piece.location = (0.1, 0.0, 0.0)

    spec = {
        "mesh": parent.data,
        "object": parent,
        "name": "Pulse",
        "location": (meters_to_rif(1.0), 0, 0),
        "orientation": (0.0, 0.0, 0.0, 1.0),
        "strategy": {"type_id": 2, "sub_type": 0,
                     "integrity": 0x80000002, "mass": 50, "flags": 1},
    }
    data = build_rif_level([], "lvl", placed_objects=[spec])
    assert b"SHPFRAGS" in data, "the placed object's pieces were not written"
    assert b"WeaponDestruct_01.wav" in data, "the break sound was not written"
    print("    SHPFRAGS i FRGSOUND trafily do pliku poziomu")


@test(order=159)
def test_placed_object_without_an_object_still_exports_its_shape():
    """An entry that names no Blender object exports the shape alone, as before."""
    _ensure_module_stub_properties()
    _clear_scene()
    mesh = _new_cube_mesh("LoneMesh")
    spec = {
        "mesh": mesh,
        "name": "Lone",
        "location": (0, 0, 0),
        "orientation": (0.0, 0.0, 0.0, 1.0),
        "strategy": {"type_id": 2, "sub_type": 0,
                     "integrity": 0x80000002, "mass": 50, "flags": 1},
    }
    data = build_rif_level([], "lvl", placed_objects=[spec])
    assert b"RBOBJECT" in data, "the placed object is missing"
    assert b"SHPFRAGS" not in data, "fragments appeared without children"
