"""Texture library separation and relink tests."""


from tests.tests_functions_library import (
    Path,
    _image_filepath,
    _write_png,
    bpy,
    load_package_module,
    test,
)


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
