"""Load every test module and run the suite in its original order.

This module contains no tests itself. It can be imported by
``run_tests_from_disk.py`` or run directly in Blender.
"""
import sys
from pathlib import Path

_PACKAGE_ROOT = Path(__file__).resolve().parent.parent
if str(_PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PACKAGE_ROOT))

from tests import tests_functions_library as _library  # noqa: E402
from tests import (  # noqa: E402, F401
    test_rif_format,
    test_lighting,
    test_placeables_generators,
    test_ui,
    test_modules_navigation,
    test_textures_animation,
    test_simple_objects,
    test_rim_io,
    test_validator,
)

run_all = _library.run_all


if __name__ == "__main__":
    ok = run_all()
    try:
        import bpy
        _headless = bpy.app.background
    except Exception:
        _headless = True
    if _headless:
        sys.exit(0 if ok else 1)
