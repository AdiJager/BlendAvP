"""Blender roundtrip tests for RIF exporter.

Run inside Blender:
    blender --background --python tests/blender_roundtrip.py
Or from the Text Editor: Run Script.

57 tests covering S1-S6 F13: single mesh, calibration, UV, bitmap indices,
axis conversion, quaternion, multi-object, hierarchy, level skeleton,
LIGHTSET, AVPENVIR, prelight flags/SHPVTINT, point-light and spot baking,
the World-to-ambient mapping, and the absence of a fabricated fallback light.
"""
import os
import struct
import sys
import time
import traceback
from pathlib import Path


def _locate_rif_package():
    """Make `import rif` resolve regardless of how this script is launched.

    Tries, in order:
      1. Plain import — works when cwd or sys.path already has rif_exporter/.
      2. __file__-relative — works with `blender --background --python`.
      3. Installed addon lookup via addon_utils — works from the Text Editor
         when the extension is installed and enabled (the normal workflow).
      4. Blender's user/system addon script paths.

    Returns the directory that was added to sys.path, or None on failure.
    """
    # 1. Already importable?
    try:
        import rif  # noqa: F401
        return "(already on sys.path)"
    except ImportError:
        pass

    # 2. __file__-relative (real filesystem script).
    here = None
    try:
        here = os.path.dirname(os.path.abspath(__file__))
    except NameError:
        here = None
    if here and os.path.basename(here) == "tests":
        root = os.path.dirname(here)
        if os.path.isdir(os.path.join(root, "rif")):
            if root not in sys.path:
                sys.path.insert(0, root)
            return root

    # 3. Installed addon lookup (Blender Text Editor workflow).
    try:
        import addon_utils
        for mod in addon_utils.modules():
            short = mod.__name__.split(".")[-1].lower()
            if short != "rif_exporter":
                continue
            pkg_dir = os.path.dirname(os.path.abspath(mod.__file__))
            if os.path.isdir(os.path.join(pkg_dir, "rif")):
                if pkg_dir not in sys.path:
                    sys.path.insert(0, pkg_dir)
                return pkg_dir
    except Exception:
        pass

    # 4. Fallback: scan Blender's addon script paths.
    try:
        import bpy
        for base in bpy.utils.script_paths(subdir="addons"):
            cand = os.path.join(base, "rif_exporter")
            if os.path.isdir(os.path.join(cand, "rif")):
                if cand not in sys.path:
                    sys.path.insert(0, cand)
                return cand
    except Exception:
        pass

    return None


_RIF_PATH = _locate_rif_package()
if _RIF_PATH is None:
    print("=" * 72)
    print("FATAL: could not locate the 'rif' package.")
    print("Install and enable the RIF Exporter extension first, or run this")
    print("script from the command line with:")
    print("  blender --background --python tests/blender_roundtrip.py")
    print("=" * 72)
    sys.exit(1)

try:
    import bpy
    from mathutils import Matrix, Quaternion, Vector
    HAS_BPY = True
except ImportError:
    bpy = None
    Quaternion = None
    HAS_BPY = False

# Directory name of the add-on, used to import it as a package. Derived from the
# file's own path rather than hard-coded: the folder has been renamed once
# already (`avp_rif_exporter` became `BlendAvP`), and a literal here silently
# turned every operator-based test into a skip.
_TESTS_FILE = os.path.abspath(__file__)
_PACKAGE_DIR = os.path.dirname(os.path.dirname(_TESTS_FILE))
_PARENT_DIR = os.path.dirname(_PACKAGE_DIR)
PACKAGE_NAME = os.path.basename(_PACKAGE_DIR)


class SkipTest(Exception):
    """Raised by tests that cannot run in the current environment."""


def load_package_module(relative_name):
    """Import one of the add-on's modules fresh from disk.

    A long-lived Blender session keeps `rif.builder` and friends in
    `sys.modules`, so editing them on disk has no effect on the running
    interpreter — the tests keep exercising the OLD code and report failures
    that were already fixed.

    The module is loaded as a **top-level** module with the add-on directory on
    `sys.path`, not as `avp_rif_exporter.rif.builder`. Going through the package
    does not work: `import a.b.c` consults the parent package's attribute before
    `sys.modules`, so a stale parent hands back the OLD module, and dropping the
    parents would re-execute `avp_rif_exporter/__init__.py`, which imports
    `operators` and registers the add-on a second time. Importing `rif.builder`
    directly avoids both problems, and `rif` is importable as a top-level
    package anyway — that is how `_locate_rif_package` sets things up.

    Every fresh `rif.*` module shares one `sys.modules` entry, so the copies the
    tests hold stay mutually consistent.
    """
    import importlib

    for directory in (_PARENT_DIR, _PACKAGE_DIR):
        if directory not in sys.path:
            sys.path.insert(0, directory)

    # Drop the whole top-level package so nothing stale survives; importing the
    # requested module then pulls its dependencies from disk again.
    for cached in list(sys.modules):
        if cached == "rif" or cached.startswith("rif."):
            sys.modules.pop(cached, None)
    importlib.invalidate_caches()
    return importlib.import_module(relative_name)


def load_operators():
    """Return this add-on's `operators` module.

    `operators` uses relative imports (`from .rif.types import ...`), so it only
    imports as a submodule of the add-on package.

    Inside Blender the add-on may already be imported, and then its live module
    must be reused: importing a second copy would make the tests compare results
    produced by different module objects. The match has to be on the package
    name, not just the final component — Blender itself ships `cycles.operators`,
    and matching on `.operators` alone handed the tests that module, which then
    failed with "module 'cycles.operators' has no attribute ...".
    """
    import importlib

    wanted = f"{PACKAGE_NAME}.operators"
    if wanted in sys.modules:
        return sys.modules[wanted]
    for name, module in list(sys.modules.items()):
        if name == "operators" and getattr(module, "__package__", None) == PACKAGE_NAME:
            return module
        if name.endswith(".operators") and \
                getattr(module, "__package__", None) == PACKAGE_NAME:
            return module

    for directory in (_PARENT_DIR, _PACKAGE_DIR):
        if directory not in sys.path:
            sys.path.insert(0, directory)
    for candidate in (wanted, "operators"):
        try:
            return importlib.import_module(candidate)
        except ImportError:
            continue
    raise SkipTest("cannot import the add-on's operators module")


# Modules are imported fresh from disk so the tests never measure stale code
# left in `sys.modules` by a long-lived Blender session (see
# `load_package_module`). This must come after that helper is defined.
_builder = load_package_module("rif.builder")
_types = load_package_module("rif.types")
rif_lighting = load_package_module("rif.lighting")

build_rif_bytes = _builder.build_rif_bytes
build_rif_multi = _builder.build_rif_multi
build_rif_level = _builder.build_rif_level
_convert_orientation = _builder._convert_orientation
POLY_BITMAP_MASK = _builder.POLY_BITMAP_MASK
POLY_UV_HI_MASK = _builder.POLY_UV_HI_MASK
BITMAP_IDX_PROP = _builder.BITMAP_IDX_PROP

blender_to_rif_axis = _types.blender_to_rif_axis
rif_to_blender_axis = _types.rif_to_blender_axis
meters_to_rif = _types.meters_to_rif
uv_to_rif_pixels = _types.uv_to_rif_pixels
RIF_UNITS_PER_METER = _types.RIF_UNITS_PER_METER
DEFAULT_UV_PIXELS = _types.DEFAULT_UV_PIXELS


# ------------------------------------------------------------------ framework

_TESTS = []


def test(fn):
    """Register a function as a test case."""
    _TESTS.append(fn)
    return fn


# ------------------------------------------------------------------ helpers

def _clear_scene():
    """Remove all objects and mesh/material data from the current scene.

    Order matters. Objects go first while the depsgraph is coherent: removing a
    mesh that an object still references, then the object, is what makes Blender
    tear down render batches for a datablock that is mid-draw, and the symptom is
    a crash inside `DRW_cache_free_old_batches` / `DEG_iterator_objects_next`
    with no Python frames — which is a Blender bug, not a test failure.
    """
    if bpy is None:
        return
    for obj in list(bpy.data.objects):
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except (ReferenceError, RuntimeError):
            pass
    for mesh in list(bpy.data.meshes):
        try:
            bpy.data.meshes.remove(mesh)
        except (ReferenceError, RuntimeError):
            pass
    for mat in list(bpy.data.materials):
        try:
            bpy.data.materials.remove(mat)
        except (ReferenceError, RuntimeError):
            pass

    # Flush the dependency graph once, after the batch of removals, instead of
    # once per datablock.
    try:
        bpy.context.view_layer.update()
    except (AttributeError, RuntimeError):
        pass


def _make_cube(name="Cube", size=1.0, location=(0.0, 0.0, 0.0)):
    """Create a cube mesh object; return the object."""
    _clear_scene()
    bpy.ops.mesh.primitive_cube_add(size=size, location=location)
    obj = bpy.context.active_object
    obj.name = name
    return obj


def _make_cubes(count, prefix="Cube"):
    """Create N cubes at spaced X locations; return them in order."""
    _clear_scene()
    objs = []
    for i in range(count):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(i * 2.0, 0, 0))
        obj = bpy.context.active_object
        obj.name = f"{prefix}{i}"
        objs.append(obj)
    return objs


def _new_cube_mesh(name="CubeMesh"):
    """Return a new cube mesh datablock without clearing the scene.

    `_make_cube` clears everything first, so it cannot be used to build several
    objects in one test. This creates just the mesh, leaving the caller free to
    make as many objects as it needs.
    """
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    created = bpy.context.active_object
    mesh = created.data
    mesh.name = name
    bpy.data.objects.remove(created, do_unlink=True)
    return mesh


def _make_plate(name="Plate", dims=(2.0, 0.1, 0.3)):
    """Create an asymmetric plate at origin; return the object."""
    _clear_scene()
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return obj


def _find_chunk(data, ident):
    """Return (index, total_size) for the first occurrence of ident."""
    marker = ident.encode("ascii").ljust(8, b"\0")
    idx = data.find(marker)
    if idx < 0:
        return -1, 0
    size = struct.unpack_from("<I", data, idx + 8)[0]
    return idx, size


def _find_all_chunks(data, ident):
    """Return list of (index, total_size) for every occurrence of ident."""
    marker = ident.encode("ascii").ljust(8, b"\0")
    results = []
    pos = 0
    while True:
        idx = data.find(marker, pos)
        if idx < 0:
            break
        size = struct.unpack_from("<I", data, idx + 8)[0]
        results.append((idx, size))
        pos = idx + 8
    return results


def _walk_chunks(data, start=0, end=None):
    """Yield (identifier, payload_start, payload_end) for every chunk in a range.

    A flat scan cannot tell a shape's own children from the next shape's, so
    tests that compare a vertex list with its polygon list need the nesting.
    """
    if end is None:
        end = len(data)
    offset = start
    while offset + CHUNK_HEADER_BYTES <= end:
        ident = data[offset:offset + 8].rstrip(b"\x00").decode("latin-1")
        size = struct.unpack_from("<I", data, offset + 8)[0]
        if size < CHUNK_HEADER_BYTES or offset + size > end:
            return
        yield ident, offset + CHUNK_HEADER_BYTES, offset + size
        yield from _walk_chunks(data, offset + CHUNK_HEADER_BYTES, offset + size)
        offset += size


def _chunk_payload(data, ident):
    """Return payload bytes of the first matching chunk."""
    idx, size = _find_chunk(data, ident)
    if idx < 0:
        return b""
    return data[idx + CHUNK_HEADER_BYTES:idx + size]


# Identifier (8 B) + total size (4 B); the payload starts after this.
CHUNK_HEADER_BYTES = 12


def _all_chunk_payloads(data, ident):
    """Return the payload bytes of every matching chunk.

    `_find_all_chunks` reports the chunk HEADER offset and its total size, so
    the payload starts 12 bytes in. Slicing `data[start:start + span]` instead
    includes the identifier and the size field, which shifts every record by
    four bytes and turns the following chunk's header into record data — the
    reader then reports nonsense indices and vertex numbers rather than a
    structural error.
    """
    return [data[start + CHUNK_HEADER_BYTES:start + span]
            for start, span in _find_all_chunks(data, ident)]


def _read_i32(data, off):
    return struct.unpack_from("<i", data, off)[0]


def _read_u32(data, off):
    return struct.unpack_from("<I", data, off)[0]


def _read_f32(data, off):
    return struct.unpack_from("<f", data, off)[0]


def _read_i32x3(data, off):
    return struct.unpack_from("<3i", data, off)


def _shphead1_bounds(payload):
    """Extract (max_xyz, min_xyz) from SHPHEAD1 payload."""
    max_xyz = (_read_i32(payload, 36), _read_i32(payload, 44),
               _read_i32(payload, 52))
    min_xyz = (_read_i32(payload, 40), _read_i32(payload, 48),
               _read_i32(payload, 56))
    return max_xyz, min_xyz


def _objhead1_location(payload):
    """Extract (x, y, z) location from OBJHEAD1 payload (offset 20)."""
    return _read_i32x3(payload, 20)


def _decode_poly_colour(colour):
    """Reproduce the community importer's uv_idx decoder."""
    if colour & POLY_UV_HI_MASK:
        return ((colour & POLY_UV_HI_MASK) << 4) | (colour >> 16)
    return colour >> 16


def _iter_poly_records(shppolys_payload):
    """Yield (engine, normal_idx, flags, colour, vert_ind) per 36-byte record."""
    count = len(shppolys_payload) // 36
    for i in range(count):
        off = i * 36
        yield (
            _read_i32(shppolys_payload, off),
            _read_i32(shppolys_payload, off + 4),
            _read_i32(shppolys_payload, off + 8),
            _read_u32(shppolys_payload, off + 12),
            struct.unpack_from("<5i", shppolys_payload, off + 16),
        )


def _iter_uv_records(uv_payload):
    """Yield list of (u, v) lists — one per poly."""
    num = _read_u32(uv_payload, 0)
    off = 4
    for _ in range(num):
        count = _read_u32(uv_payload, off)
        off += 4
        uvs = []
        for _ in range(count):
            u = _read_f32(uv_payload, off)
            v = _read_f32(uv_payload, off + 4)
            uvs.append((u, v))
            off += 8
        yield uvs


# ------------------------------------------------------------------ tests S1-S4

@test
def test_buffer_starts_with_rebinff2():
    """Output buffer begins with the REBINFF2 root identifier."""
    obj = _make_cube()
    data = build_rif_bytes(obj.data, object_name="Cube")
    assert data.startswith(b"REBINFF2"), \
        f"expected REBINFF2, got {data[:8]!r}"
    size = _read_u32(data, 8)
    assert size == len(data), f"root size {size} != buffer len {len(data)}"


@test
def test_shphead1_bounds_match_metres_to_rif():
    """Bounds in SHPHEAD1 match meters_to_rif of Blender half-extents."""
    obj = _make_cube(size=1.0)
    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPHEAD1")
    assert payload, "SHPHEAD1 not found"
    max_xyz, min_xyz = _shphead1_bounds(payload)
    # Cube size=1 → half extent 0.5 m → 500 mm.
    assert max_xyz == (500, 500, 500), f"max_xyz={max_xyz}"
    assert min_xyz == (-500, -500, -500), f"min_xyz={min_xyz}"
    assert meters_to_rif(0.5) == 500
    assert RIF_UNITS_PER_METER == 1000.0


@test
def test_shphead1_radius_matches_bounds_diagonal():
    """SHPHEAD1 radius equals half-space diagonal of the AABB."""
    obj = _make_cube(size=1.0)
    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPHEAD1")
    radius = _read_f32(payload, 32)
    expected = 500.0 * (3 ** 0.5)
    assert abs(radius - expected) < 1.0, \
        f"radius {radius} != expected {expected}"


@test
def test_shphead1_counts_match_mesh():
    """SHPHEAD1 num_verts / num_polys match the Blender mesh."""
    obj = _make_cube()
    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPHEAD1")
    num_verts = _read_i32(payload, 24)
    num_polys = _read_i32(payload, 28)
    assert num_verts == len(obj.data.vertices)
    assert num_polys == len(obj.data.polygons)


@test
def test_uv_max_under_pixel_span():
    """All UVs in SHPUVCRD are within [0, DEFAULT_UV_PIXELS]."""
    obj = _make_cube()
    data = build_rif_bytes(obj.data, object_name="Cube")
    uv_payload = _chunk_payload(data, "SHPUVCRD")
    assert uv_payload, "SHPUVCRD not found"
    umax = 0.0
    vmax = 0.0
    for uvs in _iter_uv_records(uv_payload):
        for u, v in uvs:
            umax = max(umax, u)
            vmax = max(vmax, v)
    assert umax <= DEFAULT_UV_PIXELS + 1e-4, f"umax={umax}"
    assert vmax <= DEFAULT_UV_PIXELS + 1e-4, f"vmax={vmax}"


@test
def test_poly_colour_encodes_uv_index():
    """Decoder yields uv_idx == poly_idx for every SHPPOLYS record."""
    obj = _make_cube()
    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPPOLYS")
    for i, (_eng, _n, _f, colour, _vi) in enumerate(_iter_poly_records(payload)):
        uv_idx = _decode_poly_colour(colour)
        assert uv_idx == i, f"poly {i}: decoder returned {uv_idx}"


@test
def test_uv_roundtrip_is_lossless_at_edges():
    """The writer and the reader invert each other, V included.

    Both directions carry the half-texel offset, so this asserts the pair rather
    than the division alone: a test of one half is what let the missing V flip
    look correct for as long as it did.
    """
    for u in (0.0, 0.25, 1.0):
        for v in (0.0, 0.25, 1.0):
            u_pix, v_pix = uv_to_rif_pixels(u, v)
            u_back = (u_pix + 0.5) / DEFAULT_UV_PIXELS
            v_back = 1.0 - (v_pix + 0.5) / DEFAULT_UV_PIXELS
            assert abs(u_back - u) < 1e-6, f"u={u} v={v} → {u_back}"
            assert abs(v_back - v) < 1e-6, f"u={u} v={v} → {v_back}"


@test
def test_a_module_whose_origin_is_not_at_zero_is_reported():
    """A module's origin has to be the world origin, or the export can change.

    Millimetre rounding is relative to the object origin, so moving a module's
    pivot relocates its vertices by up to a millimetre in the file -- enough to
    flip the quad planarity threshold and the auto-link box test. Doors keep
    their own origin because the leaf pivots on it.
    """
    _ensure_alt_properties()
    operators = load_operators()

    if not hasattr(bpy.types.Object, "rif_module_door"):
        bpy.types.Object.rif_module_door = bpy.props.BoolProperty(default=False)

    at_zero, away, door = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (8.0, 0.0, 0.0)])
    door.rif_module_door = True
    bpy.context.view_layer.update()

    problems = operators._origin_problems(bpy.context, [at_zero, away, door])
    text = " ".join(problems)
    assert away.name in text, problems
    assert at_zero.name not in text, problems
    assert door.name not in text, problems
    print("    modul z originem poza zerem zgloszony; zero i drzwi pomijane")


@test
def test_a_door_morph_target_is_not_warned_about_its_pivot():
    """The mesh child the builder uses as SHPMORPH keeps its own pivot."""
    _ensure_alt_properties()
    operators = load_operators()
    if not hasattr(bpy.types.Object, "rif_module_door"):
        bpy.types.Object.rif_module_door = bpy.props.BoolProperty(default=False)

    _zero, _away, door, leaf = _cubes_at(
        [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (8.0, 0.0, 0.0), (12.0, 0.0, 0.0)])
    door.rif_module_door = True
    leaf.parent = door
    bpy.context.view_layer.update()
    assert leaf.matrix_world.translation.length > 1e-6

    problems = operators._origin_problems(bpy.context, [door, leaf])
    text = " ".join(problems)
    assert leaf.name not in text, problems


@test
def test_the_lift_does_not_offer_the_track_behavior_options():
    """A platform lift ignores the track controller's options, so hide them.

    `add_platlift` reads the first section's vertical travel and the sounds; the
    loop / play-at-start / back-and-forth / smoothing flags belong to the track
    controller, which the platform lift never sets up. Offering them on the lift
    is a promise the engine does not keep.
    """
    import inspect

    placeables = load_package_module("placeables")
    source = inspect.getsource(placeables._draw_movement)
    assert "rif_module_plat_lift" in source, "the lift check is gone"
    assert source.count("rif_module_plat_lift") >= 2, "the seconds field is unguarded"
    guard = source.index("rif_module_plat_lift")
    behavior = source.index("rif_track_loop")
    assert guard < behavior, "Behavior is drawn before the lift guard"
    # The per-section time is a track-controller setting too: the lift's speed
    # is the fixed PLATFORMLIFT_SPEED, so the field is hidden with the rest.
    seconds_guard = source.index("rif_module_plat_lift", source.index("rif_track_end"))
    seconds = source.index("rif_track_seconds")
    assert seconds_guard < seconds, "Seconds per section is drawn for the lift"
    print("    opcje Behavior i Seconds per section rysowane tylko bez flagi windy")


@test
def test_loop_back_and_forth_is_hidden_while_loop_is_on():
    """Loop wins in the engine, so do not offer the loser beside it.

    setup_track_controller uses if / else if (`Objsetup.cpp:289-292`): when
    TrackFlag_Loop is set, loop_backandforth is never set. The panel should
    therefore hide Loop Back and Forth while Loop is ticked.
    """
    import inspect

    placeables = load_package_module("placeables")
    source = inspect.getsource(placeables._draw_movement)
    guard = 'if not getattr(obj, "rif_track_loop", False):'
    assert guard in source, "the Loop guard for Loop Back and Forth is gone"
    assert source.index(guard) < source.index(
        'flags.prop(obj, "rif_track_loop_back_forth")')
    print("    Loop Back and Forth rysowane tylko przy wyłączonym Loop")


@test
def test_a_door_module_is_not_floor_flipped():
    """A door is a module, but it is not a room: its floor is left as authored.

    A door panel moves; turning its lowest surface round would leave it drawn and
    collided with from the wrong side the moment it swings open. The rule covers
    modules, not doors.
    """
    _ensure_alt_properties()
    _clear_scene()

    def make_room(name):
        """Return a room-sized box: side walls inward, floor still facing down."""
        mesh = bpy.data.meshes.new(name)
        half = 2.0
        vertices = [(x * half, y * half, z * 0.25) for x in (-1, 1)
                    for y in (-1, 1) for z in (-1, 1)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6),
                 (0, 2, 6, 4), (1, 5, 7, 3)]
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        import bmesh
        builder_mesh = bmesh.new()
        builder_mesh.from_mesh(mesh)
        sides = [face for face in builder_mesh.faces if abs(face.normal.z) < 0.5]
        bmesh.ops.reverse_faces(builder_mesh, faces=sides)
        builder_mesh.to_mesh(mesh)
        builder_mesh.free()
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        return obj

    def flipped_count(obj):
        """Count exported polygons whose stored normal differs from Blender's."""
        data = build_rif_level([obj], "lvl")
        shapes = [start for kind, start, end in _walk_chunks(data)
                  if kind == "REBSHAPE"]
        inside = {name: (begin, finish) for name, begin, finish
                  in _walk_chunks(data, shapes[0], len(data))}
        poly_start = inside["SHPPOLYS"][0]
        normal_begin = inside["SHPPNORM"][0]
        count = 0
        polygon = 0
        offset = poly_start
        while offset < inside["SHPPOLYS"][1] - 35:
            _type, normal_index, _flags, _colour = struct.unpack_from(
                "<iiIi", data, offset)
            stored = struct.unpack_from("<3f", data,
                                        normal_begin + normal_index * 12)
            source_normal = obj.data.polygons[polygon].normal
            expected = blender_to_rif_axis(source_normal.x, source_normal.y,
                                           source_normal.z)
            dot = sum(stored[axis] * expected[axis] for axis in range(3))
            if dot < 0.0:
                count += 1
            polygon += 1
            offset += 36
        return count

    if not hasattr(bpy.types.Object, "rif_module_door"):
        bpy.types.Object.rif_module_door = bpy.props.BoolProperty(default=False)
    door = make_room("Door")
    door.rif_module_door = True
    bpy.context.view_layer.update()
    assert flipped_count(door) == 0, "a door must not be floor-flipped"

    plain = make_room("Room")
    bpy.context.view_layer.update()
    assert flipped_count(plain) >= 1, "a room's floor still has to be turned up"
    print("    drzwi bez odwracania, pokoj z odwrocona podloga")


@test
def test_a_solid_prop_keeps_its_bottom_face_down():
    """A lift is a solid, not a room: its own bottom faces down for a reason.

    The floor fix turns the lowest surface of a room up so the player can walk on
    it. Applied to a platform it turned the top face down and the bottom face up,
    which is why the lift showed its normals reversed. A shell whose faces point
    inward encloses a room; one whose faces point outward is solid.
    """
    from rif.builder import _extract_geometry

    obj = _cubes_at([(0.0, 0.0, 0.0)])[0]
    mesh = obj.data
    for vertex in mesh.vertices:
        vertex.co.x *= 4.0
        vertex.co.y *= 4.0
        vertex.co.z *= 0.5
    mesh.update()

    def mismatches(source_mesh):
        """Count polygons whose exported normal differs from Blender's."""
        result = _extract_geometry(source_mesh, [0], flip_floors=True)
        exported = result[3]
        count = 0
        for polygon, normal in zip(source_mesh.polygons, exported):
            blender = polygon.normal
            # Blender (x, y, z) -> RIF (x, -z, y), per the exporter's axis rule.
            expected = (blender.x, -blender.z, blender.y)
            dot = sum(expected[axis] * normal[axis] for axis in range(3))
            if dot < 0.0:
                count += 1
        return count

    assert mismatches(mesh) == 0, "a solid box must not have any face turned round"

    # The same box as a room: its walls point inward (as a room's do) while the
    # lowest surface still faces down, which is exactly Medical's floor. That one
    # face must come out facing up.
    import bmesh

    builder_mesh = bmesh.new()
    builder_mesh.from_mesh(mesh)
    sides = [face for face in builder_mesh.faces if abs(face.normal.z) < 0.5]
    bmesh.ops.reverse_faces(builder_mesh, faces=sides)
    builder_mesh.to_mesh(mesh)
    builder_mesh.free()
    mesh.update()
    assert mismatches(mesh) >= 1, "a room's floor was left facing down"
    print("    solid bez zmian, pokoj z podloga odwrocona")


@test
def test_uv_flips_v_for_the_engine():
    """Blender's bottom row (v=0) becomes the engine's last row, not its first.

    The engine counts rows from the top of the image (d3d_render.cpp:942), so a
    file written without the flip is mirrored in game. This is the assertion
    that would have caught it.
    """
    _u, bottom = uv_to_rif_pixels(0.5, 0.0)
    _u, top = uv_to_rif_pixels(0.5, 1.0)
    assert bottom > top, f"v=0 stored {bottom}, v=1 stored {top}"
    # The engine samples (V + 0.5) / height from the top row.
    assert abs((bottom + 0.5) / DEFAULT_UV_PIXELS - 1.0) < 1e-6
    assert abs((top + 0.5) / DEFAULT_UV_PIXELS) < 1e-6


@test
def test_bitmap_idx_defaults_to_slot_index():
    """Two material slots → bitmap_idx 1 and 2 in poly records (from 1, as retail)."""
    obj = _make_cube()
    mat0 = bpy.data.materials.new(name="Mat0")
    mat1 = bpy.data.materials.new(name="Mat1")
    obj.data.materials.append(mat0)
    obj.data.materials.append(mat1)
    for i, poly in enumerate(obj.data.polygons):
        poly.material_index = i % 2

    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPPOLYS")
    seen = set()
    for i, (_eng, _n, _f, colour, _vi) in enumerate(_iter_poly_records(payload)):
        seen.add(colour & POLY_BITMAP_MASK)
    assert seen == {1, 2}, f"expected bitmap_idx in {{1,2}}, got {seen}"


@test
def test_bitmap_idx_custom_property_override():
    """material['rif_bitmap_idx'] overrides the default slot index."""
    obj = _make_cube()
    mat0 = bpy.data.materials.new(name="Mat0")
    mat0[BITMAP_IDX_PROP] = 7
    obj.data.materials.append(mat0)
    for poly in obj.data.polygons:
        poly.material_index = 0

    data = build_rif_bytes(obj.data, object_name="Cube")
    payload = _chunk_payload(data, "SHPPOLYS")
    for _eng, _n, _f, colour, _vi in _iter_poly_records(payload):
        assert (colour & POLY_BITMAP_MASK) == 7, \
            f"expected bitmap_idx 7, got {colour & POLY_BITMAP_MASK}"


@test
def test_bitmap_idx_matches_bmpnames_index():
    """Every polygon index must exist in BMPNAMES, across several objects.

    Regression test for a real bug: the polygon texture index defaulted to the
    material's slot number on its own object, while BMPNAMES is numbered
    globally. With two objects the second one pointed at the first one's
    texture. The operator now derives both from one list; this checks the
    builder writes them consistently.
    """
    # Start from an empty scene. Objects left behind by an earlier test carry
    # their own `rif_bitmap_idx` (test_bitmap_idx_custom_property_override sets
    # 7), and the builder reads that property in preference to the slot index,
    # so a leak here shows up as "bitmap_idx 7 is not in BMPNAMES {1,2,3}".
    _clear_scene()

    # Build both objects BEFORE touching `_make_cube`, because that helper
    # clears the whole scene: anything created earlier would be destroyed, and
    # the failure surfaces later as "StructRNA of type Object has been removed".
    first_mesh = _new_cube_mesh("Mapped1")
    second_mesh = _new_cube_mesh("Mapped2")
    first = bpy.data.objects.new("MappedA", first_mesh)
    second = bpy.data.objects.new("MappedB", second_mesh)
    for obj in (first, second):
        bpy.context.collection.objects.link(obj)
    second.location = (5.0, 0.0, 0.0)

    mat_a = bpy.data.materials.new(name="alpha.RIM")
    mat_b = bpy.data.materials.new(name="beta.RIM")
    mat_c = bpy.data.materials.new(name="gamma.RIM")

    # Object one: alpha, beta. Object two: gamma only. Under the old slot-index
    # default, gamma would have been written as alpha's index.
    first.data.materials.append(mat_a)
    first.data.materials.append(mat_b)
    second.data.materials.append(mat_c)
    for poly in first.data.polygons:
        poly.material_index = poly.index % 2
    for poly in second.data.polygons:
        poly.material_index = 0

    paths = ["alpha.RIM", "beta.RIM", "gamma.RIM"]
    data = build_rif_level([first, second], "Mapped", texture_paths=paths)

    # If the index below is wrong, this says WHY in one line: which builder file
    # is running, what each material resolves to, and whether the builder even
    # accepted the `texture_paths` argument. Without it the only symptom is
    # "bitmap_idx 7", which is equally consistent with stale code and with a
    # name mismatch.
    print(f"        [diag] build_rif_level z {getattr(build_rif_level, '__module__', '?')}"
          f" ({getattr(sys.modules.get(getattr(build_rif_level, '__module__', ''), None), '__file__', '?')})")
    for mark, obj in (("A", first), ("B", second)):
        names = [_builder.rim_name_for_material(m) for m in obj.data.materials]
        props = [m.get(BITMAP_IDX_PROP) for m in obj.data.materials]
        slots = sorted({p.material_index for p in obj.data.polygons})
        print(f"        [diag] {mark}: nazwy={names} rif_bitmap_idx={props} "
              f"sloty_w_poligonach={slots}")
    print(f"        [diag] indeksy z buildera: "
          f"{[_builder._resolve_bitmap_indices(o.data, paths) for o in (first, second)]}")

    # BMPNAMES must declare exactly those paths, indexed 1..3: retail files
    # number from 1, and the original editor crashes on a polygon naming 0.
    idx, size = _find_chunk(data, "BMPNAMES")
    assert idx > 0, "no BMPNAMES chunk in the exported level"
    header, = struct.unpack_from("<I", data, idx + 12)
    count = header & 0xFFFF
    assert count == 3, f"expected 3 BMPNAMES entries, got {count}"

    declared = set()
    pos = idx + 16
    for _ in range(count):
        _flags, index = struct.unpack_from("<2I", data, pos)
        declared.add(index)
        nul = data.index(b"\x00", pos + 20)
        pos = (nul + 1 + 3) & ~3
    assert declared == {1, 2, 3}, f"BMPNAMES indices {declared}"

    # Every polygon index in every shape must be one of those.
    payloads = _all_chunk_payloads(data, "SHPPOLYS")
    assert len(payloads) == 2, f"expected 2 shapes, got {len(payloads)}"

    # Each payload must be a whole number of 36-byte records; if it is not, the
    # slice is wrong and every field read below would be shifted by four bytes.
    for shape_no, payload in enumerate(payloads):
        assert len(payload) % 36 == 0, (
            f"shape {shape_no} payload {len(payload)} B is not a multiple of "
            "36 - the chunk header was probably included in the slice")

    # Report the whole distribution BEFORE asserting, so a failure names the
    # shape and the record number instead of only "bitmap_idx N".
    for shape_no, payload in enumerate(payloads):
        records = list(_iter_poly_records(payload))
        seen = {}
        for _eng, _n, _f, colour, _vi in records:
            seen[colour & POLY_BITMAP_MASK] = \
                seen.get(colour & POLY_BITMAP_MASK, 0) + 1
        print(f"        [diag] shape {shape_no}: {len(records)} poligonow, "
              f"payload={len(payload)} B, rozklad bitmap_idx={seen}")

    for shape_no, payload in enumerate(payloads):
        for rec_no, (_eng, _n, _f, colour, _vi) in \
                enumerate(_iter_poly_records(payload)):
            index = colour & POLY_BITMAP_MASK
            assert index in declared, (
                f"shape {shape_no} record {rec_no}: polygon bitmap_idx {index} "
                f"is not in BMPNAMES {declared} (colour=0x{colour:08X})")


@test
def test_gamma_object_gets_its_own_index():
    """The second object must point at its own texture, not the first's.

    The concrete failure before the fix: gamma landed on alpha's index, so
    object two rendered with object one's art.
    """
    # Scene must be empty: a stray `rif_bitmap_idx` on a leftover material
    # would override the index this test is checking, exactly as it did before.
    _clear_scene()

    # Meshes first, then objects, then materials: `_new_cube_mesh` appends and
    # removes a temporary object, so building meshes before objects avoids any
    # chance of an operator invalidating a reference held here.
    mesh_one = _new_cube_mesh("Gamma1")
    mesh_two = _new_cube_mesh("Gamma2")
    obj_one = bpy.data.objects.new("GammaA", mesh_one)
    obj_two = bpy.data.objects.new("GammaB", mesh_two)
    for obj in (obj_one, obj_two):
        bpy.context.collection.objects.link(obj)
    obj_two.location = (5.0, 0.0, 0.0)

    mat_a = bpy.data.materials.new(name="alpha.RIM")
    mat_b = bpy.data.materials.new(name="beta.RIM")
    mat_c = bpy.data.materials.new(name="gamma.RIM")

    obj_one.data.materials.append(mat_a)
    obj_one.data.materials.append(mat_b)
    obj_two.data.materials.append(mat_c)

    for poly in obj_one.data.polygons:
        poly.material_index = poly.index % 2
    for poly in obj_two.data.polygons:
        poly.material_index = 0

    # The operator's mapping is what feeds this; replicate its result here and
    # assert the builder honours it.
    paths = ["alpha.RIM", "beta.RIM", "gamma.RIM"]
    mat_a[BITMAP_IDX_PROP] = 1
    mat_b[BITMAP_IDX_PROP] = 2
    mat_c[BITMAP_IDX_PROP] = 3

    data = build_rif_level([obj_one, obj_two], "Mapped", texture_paths=paths)
    payloads = _all_chunk_payloads(data, "SHPPOLYS")
    assert len(payloads) == 2, f"expected 2 shapes, got {len(payloads)}"

    second_indices = {colour & POLY_BITMAP_MASK
                      for _e, _n, _f, colour, _v in _iter_poly_records(payloads[1])}
    assert second_indices == {3}, (
        f"second object uses {second_indices}, expected {{3}} (gamma)")
    first_indices = {colour & POLY_BITMAP_MASK
                     for _e, _n, _f, colour, _v in _iter_poly_records(payloads[0])}
    assert first_indices == {1, 2}, first_indices


@test
def test_bmpnames_name_has_no_graphics_prefix():
    """A BMPNAMES name must not repeat the textures root.

    The loader treats the name as a path relative to the textures root, which
    is `FirstTex_Directory = "Graphics"` (Projload.cpp:97), so a name beginning
    with `graphics\\` makes it look for `Graphics\\graphics\\...` and resolve
    nothing. An unresolved texture rewrites the polygon to I_Polygon with
    iflag_nolight (chnkload.cpp:3390), so the level renders empty while its
    collisions still work.
    """
    from rif.texture_library import RIM_PATH_PROP

    expected = r"Envrnmts\Battle\Cliff04.RIM"
    mat = bpy.data.materials.new(name="Prefixed.RIM")
    mat[RIM_PATH_PROP] = r"graphics\Envrnmts\Battle\Cliff04.RIM"
    operators = load_operators()
    got = operators._material_texture_path(mat)
    assert got == expected, (
        f"_material_texture_path returned {got!r}; the 'graphics\\' prefix must "
        "be stripped because the loader supplies it")

    mat[RIM_PATH_PROP] = expected
    assert operators._material_texture_path(mat) == expected, \
        "an already-correct name must pass through unchanged"


@test
def test_axis_conversion_is_not_identity():
    """Plate dims (2.0, 0.1, 0.3) survive the Blender→RIF rotation.

    Blender (X, Y, Z) = (2.0, 0.1, 0.3) should map to
    RIF   (X, Y, Z) = (2.0, 0.3, 0.1) — X stays, Y and Z swap.
    """
    obj = _make_plate(dims=(2.0, 0.1, 0.3))
    data = build_rif_bytes(obj.data, object_name="Plate")
    payload = _chunk_payload(data, "SHPHEAD1")
    max_xyz, min_xyz = _shphead1_bounds(payload)
    x_span = max_xyz[0] - min_xyz[0]
    y_span = max_xyz[1] - min_xyz[1]
    z_span = max_xyz[2] - min_xyz[2]
    assert x_span == 2000, f"x_span={x_span}"
    assert y_span == 300, f"y_span={y_span}"
    assert z_span == 100, f"z_span={z_span}"


@test
def test_axis_roundtrip_via_importer_is_identity():
    """blender_to_rif_axis is inverted exactly by rif_to_blender_axis."""
    for v in ((1.0, 2.0, 3.0), (-4.5, 0.0, 7.25), (0.1, -0.2, 0.3)):
        rif = blender_to_rif_axis(*v)
        back = rif_to_blender_axis(*rif)
        for a, b in zip(v, back):
            assert abs(a - b) < 1e-9, f"{v} → {rif} → {back}"


@test
def test_orientation_identity_preserved():
    """Identity Blender quaternion → identity RIF quaternion (0,0,0,1)."""
    q = Quaternion((1.0, 0.0, 0.0, 0.0))
    x, y, z, w = _convert_orientation(q)
    assert abs(x) < 1e-6 and abs(y) < 1e-6 and abs(z) < 1e-6
    assert abs(w - 1.0) < 1e-6, f"w={w}"


@test
def test_orientation_is_unit_quaternion():
    """Non-trivial Blender quaternion stays unit-length after rotation."""
    q = Quaternion((0.5, 0.5, 0.5, 0.5))
    q.normalize()
    x, y, z, w = _convert_orientation(q)
    mag_sq = x * x + y * y + z * z + w * w
    assert abs(mag_sq - 1.0) < 1e-5, f"|q|^2 = {mag_sq}"


@test
def test_multi_two_cubes_shape_and_object_counts():
    """build_rif_multi emits one REBSHAPE + one RBOBJECT per object."""
    objs = _make_cubes(2)
    data = build_rif_multi(objs)
    assert data.count(b"REBSHAPE") == 2, "expected 2 REBSHAPE chunks"
    assert data.count(b"RBOBJECT") == 2, "expected 2 RBOBJECT chunks"


@test
def test_multi_object_locations_match_transforms():
    """OBJHEAD1.location matches each object's world position."""
    objs = _make_cubes(2)
    objs[1].location = (1.0, 2.0, 3.0)
    bpy.context.view_layer.update()

    data = build_rif_multi(objs)
    objs_chunks = _find_all_chunks(data, "OBJHEAD1")
    assert len(objs_chunks) == 2
    locs = [_objhead1_location(data[i + 12:i + s])
            for i, s in objs_chunks]
    assert locs[0] == (0, 0, 0), f"obj0 loc {locs[0]}"
    assert locs[1] == (1000, -3000, 2000), f"obj1 loc {locs[1]}"


@test
def test_multi_shape_file_ids_are_distinct():
    """SHPHEAD1.file_id_num is 1 and 2 for a two-object export."""
    objs = _make_cubes(2)
    data = build_rif_multi(objs)
    heads = _find_all_chunks(data, "SHPHEAD1")
    assert len(heads) == 2
    ids = [_read_i32(data, i + 12 + 20) for i, _s in heads]
    assert ids == [1, 2], f"file_id_num list = {ids}"


@test
def test_hierarchy_absent_when_none():
    """When hierarchy is None, no OBJCHIER chunk is written."""
    objs = _make_cubes(2)
    data = build_rif_multi(objs, hierarchy=None)
    assert b"OBJCHIER" not in data


@test
def test_roundtrip_via_community_importer():
    """Smoke check: community RIF importer is installed and importable."""
    try:
        import addon_utils
    except ImportError:
        raise SkipTest("addon_utils unavailable")

    importer_name = None
    for mod in addon_utils.modules():
        short = mod.__name__.split(".")[-1].lower()
        if short in ("io_scene_rif", "io_import_rif", "rif_importer"):
            importer_name = mod.__name__
            break

    if importer_name is None:
        raise SkipTest("community RIF importer not installed under a "
                       "recognised module name")

    import importlib
    importer = importlib.import_module(importer_name)
    assert importer is not None


# ------------------------------------------------------------------ tests S5

@test
def test_envdt_present_in_level_mode():
    """build_rif_level output contains REBENVDT on the root."""
    obj = _make_cube()
    data = build_rif_level([obj], "testlevel")
    assert b"REBENVDT" in data, "REBENVDT missing from level RIF"


@test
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


@test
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


@test
def test_envdt_bmnamver_present():
    """BMNAMVER chunk is present with version = 1 and size = 16."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl")
    idx, size = _find_chunk(data, "BMNAMVER")
    assert idx > 0, "BMNAMVER missing"
    assert size == 16, f"BMNAMVER size should be 16, got {size}"
    version = _read_u32(data, idx + 12)
    assert version == 1, f"BMNAMVER version {version}"


@test
def test_envdt_bmnamext_size():
    """BMNAMEXT chunk is exactly 64 bytes total (12 header + 52 payload)."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl")
    idx, size = _find_chunk(data, "BMNAMEXT")
    assert idx > 0
    assert size == 64, f"BMNAMEXT size should be 64, got {size}"


@test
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


# ------------------------------------------------------------------ tests S6

@test
def test_lightset_present_in_level_mode():
    """build_rif_level output contains LIGHTSET on the env tree."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl")
    assert b"LIGHTSET" in data, "LIGHTSET missing from level RIF"


@test
def test_ltsethdr_name_padded_to_8():
    """LTSETHDR payload is exactly 12 bytes (8-char name + 4-byte pad)."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", light_set_name="MYLIGHTS")
    idx, size = _find_chunk(data, "LTSETHDR")
    assert idx > 0, "LTSETHDR missing"
    assert size == 24, f"LTSETHDR size should be 24, got {size}"
    name = data[idx + 12:idx + 20]
    assert name == b"MYLIGHTS", f"name = {name!r}"


@test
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


@test
def test_litscale_payload_size():
    """LITSCALE chunk is 52 bytes total (12 header + 40 payload)."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_litscale=True)
    idx, size = _find_chunk(data, "LITSCALE")
    assert idx > 0, "LITSCALE missing"
    assert size == 52, f"LITSCALE size should be 52, got {size}"


@test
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


@test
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


# ------------------------------------------------------ tests S6 F8 (prelight)

def _shphead1_of(data, shape_index=0):
    """Return the (index, size) of the Nth SHPHEAD1 in the buffer."""
    hits = _find_all_chunks(data, "SHPHEAD1")
    assert len(hits) > shape_index, "SHPHEAD1 not found"
    return hits[shape_index]


@test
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


@test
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


@test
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


@test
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


@test
def test_shpvtint_emitted_by_default():
    """Level mode emits exactly one SHPVTINT per RBOBJECT."""
    objs = _make_cubes(2)
    data = build_rif_level(objs, "lvl", include_prelight=True)
    svic = _find_all_chunks(data, "SHPVTINT")
    robj = _find_all_chunks(data, "RBOBJECT")
    assert len(robj) == 2, f"expected 2 RBOBJECT, got {len(robj)}"
    assert len(svic) == 2, f"expected 2 SHPVTINT, got {len(svic)}"


@test
def test_shpvtint_absent_when_prelight_off():
    """No SHPVTINT is written when prelight is disabled."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_prelight=False)
    assert _find_chunk(data, "SHPVTINT")[0] < 0, "SHPVTINT must be absent"


@test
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


@test
def test_prelight_colour_packs_rgb_correctly():
    """prelight_colour is written as packed 0x00RRGGBB per vertex."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_prelight=True,
                           prelight_colour=0x00804020)
    svic_idx, _size = _find_chunk(data, "SHPVTINT")
    first = _read_u32(data, svic_idx + 12 + 16)
    assert first == 0x00804020, f"intensity[0] = 0x{first:08X}"


@test
def test_lightscale_payload_is_40_bytes():
    """LITSCALE payload is 40 bytes — the 44-byte form shifted the subtree."""
    obj = _make_cube()
    data = build_rif_level([obj], "lvl", include_litscale=True)
    idx, size = _find_chunk(data, "LITSCALE")
    assert idx > 0, "LITSCALE missing"
    assert size - 12 == 40, f"payload = {size - 12}"
    assert _read_i32(data, idx + 12) == 0, "LightMode should be 0"
    assert abs(_read_f32(data, idx + 16) - 1.0) < 1e-6, "prelight_multiply"


@test
def test_build_rif_bytes_orientation_is_identity():
    """The single-mesh path writes an identity quaternion, not (0,0,0,0)."""
    obj = _make_cube()
    data = build_rif_bytes(obj.data, object_name=obj.name)
    idx, _size = _find_chunk(data, "OBJHEAD1")
    assert idx > 0, "OBJHEAD1 missing"
    quat = struct.unpack_from("<4f", data, idx + 12 + 32)
    assert quat == (0.0, 0.0, 0.0, 1.0), f"quat = {quat}"


# ------------------------------------------------- tests S6 F11 (point lights)

def _reference_vertex_intensity(vertex, normal, lights, base_colour,
                                light_scale=rif_lighting.ONE_FIXED):
    """Independent port of Kshape.c::VertexIntensity_Standard_Opt.

    Written straight from the C so a typo in rif/lighting.py cannot hide
    behind the same typo here. ``shrd`` is ``(a*b) // 65536`` — floor
    division — and ``DIV_FIXED`` keeps the full 32-bit ``a << 16``.
    """
    def shrd(a, b):
        return (a * b) // 65536

    def trunc_div(a, b):
        q = abs(a) // abs(b)
        return q if (a < 0) == (b < 0) else -q

    def wrap32(value):
        value &= 0xFFFFFFFF
        return value - 0x100000000 if value >= 0x80000000 else value

    blue_i = (base_colour & 255) * 257
    green_i = ((base_colour >> 8) & 255) * 257
    red_i = ((base_colour >> 16) & 255) * 257

    vx, vy, vz = vertex
    nx, ny, nz = normal
    for light in lights:
        lx, ly, lz = light["location"]
        rng = light.get("range", 20000)
        bright = light.get("brightness", rif_lighting.ONE_FIXED)
        colour = light.get("colour", 0xFFFFFF)

        tlx, tly, tlz = lx - vx, ly - vy, lz - vz
        dx, dy, dz = abs(tlx), abs(tly), abs(tlz)
        if dx > dy:
            dist = dx + ((dy + dz) >> 2) if dx > dz else dz + ((dy + dx) >> 2)
        else:
            dist = dy + ((dx + dz) >> 2) if dy > dz else dz + ((dx + dy) >> 2)
        if dist >= rng:
            continue

        bor = trunc_div(bright << 16, rng)
        idot = shrd(rng - dist, bor)
        if dist > 0:
            dot = (shrd(int(round(nx * rif_lighting.ONE_FIXED)), tlx)
                   + shrd(int(round(ny * rif_lighting.ONE_FIXED)), tly)
                   + shrd(int(round(nz * rif_lighting.ONE_FIXED)), tlz))
            if dot > 0:
                idot = (trunc_div(wrap32(idot * dot), dist) + idot // 4) // 2
            else:
                idot //= 8

        red_i += shrd(idot, ((colour >> 16) & 255) * 257)
        green_i += shrd(idot, ((colour >> 8) & 255) * 257)
        blue_i += shrd(idot, (colour & 255) * 257)

    return ((min(red_i >> 8, 255) << 16)
            | (min(green_i >> 8, 255) << 8)
            | min(blue_i >> 8, 255))


@test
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


@test
def test_bake_no_lights_passes_base_through():
    """With no lights the base colour is returned unchanged."""
    for base in (0x00000000, 0x00FFFFFF, 0x00204060):
        out = rif_lighting.bake_vertex_intensities(
            [(100, -200, 300)], [(0.0, 0.0, 1.0)], [], base_colour=base)
        assert out == [base], hex(out[0])


@test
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


@test
def test_bake_out_of_range_contributes_nothing():
    """A light beyond its own range leaves only the base colour."""
    lights = [{"location": (100000, 0, 0), "range": 1000,
               "brightness": rif_lighting.ONE_FIXED, "colour": 0xFFFFFF}]
    out = rif_lighting.bake_vertex_intensities(
        [(0, 0, 0)], [(1.0, 0.0, 0.0)], lights, base_colour=0x00000000)
    assert out == [0], hex(out[0])


@test
def test_bake_facing_vertex_beats_facing_away():
    """Normals pointing at the light receive more light than those away."""
    lights = [{"location": (0, 0, 0), "range": 20000,
               "brightness": rif_lighting.ONE_FIXED, "colour": 0xFFFFFF}]
    facing = rif_lighting.bake_vertex_intensities(
        [(5000, 0, 0)], [(-1.0, 0.0, 0.0)], lights, base_colour=0)[0]
    away = rif_lighting.bake_vertex_intensities(
        [(5000, 0, 0)], [(1.0, 0.0, 0.0)], lights, base_colour=0)[0]
    assert facing > away, (hex(facing), hex(away))


@test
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


@test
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


@test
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


@test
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


@test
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


@test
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


@test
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


@test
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


@test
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


@test
def test_power_to_brightness_clamps_at_one_fixed():
    """A very bright lamp saturates at ONE_FIXED rather than overflowing."""
    assert rif_lighting.power_to_brightness(1e9) == rif_lighting.ONE_FIXED
    assert rif_lighting.BRIGHTNESS_CEILING == rif_lighting.ONE_FIXED
    raw = rif_lighting.power_to_brightness(100000.0)
    assert raw == rif_lighting.BRIGHTNESS_CEILING


@test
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


@test
def test_world_ambient_uses_colour_and_strength():
    """World colour is scaled by World strength and packed as 0x00RRGGBB."""
    assert rif_lighting.world_ambient_colour((1.0, 1.0, 1.0), 1.0) == 0xFFFFFF
    assert rif_lighting.world_ambient_colour((1.0, 1.0, 1.0), 0.0) == 0x000000
    packed = rif_lighting.world_ambient_colour((0.0, 0.0, 1.0), 1.0)
    assert packed == 0x0000FF, hex(packed)
    grey = rif_lighting.world_ambient_colour((0.5, 0.5, 0.5), 1.0)
    assert (grey >> 16) == ((grey >> 8) & 255) == (grey & 255)
    assert rif_lighting.world_ambient_level((1.0, 1.0, 1.0), 0.5) == 128


@test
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


@test
def test_direction_to_rif_preserves_length():
    """A direction is rotated like a position but stays unit length."""
    for direction in ((0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)):
        out = rif_lighting.direction_to_rif(direction)
        length = sum(c * c for c in out) ** 0.5
        assert abs(length - 1.0) < 1e-9, (direction, out, length)


# ------------------------------------------- multiplayer spawns and generators
#
# These cover the Beta work. They run here, not only in the offline harness,
# because that harness uses a `bpy` stub which repeatedly turned out to be both
# poorer and more tolerant than Blender — a test that passes against the stub is
# not evidence that the add-on works.

MP_SPAWN_FLAGS = 0x48002801        # MULTIPLAYERSTART | ADVANCED | marine | predator
NPC_FLAGS = 0x00003801             # the commonest fixed-NPC flag word in retail


@test
def test_player_spawn_reaches_the_file():
    """A spawn spec becomes an AVPGENER inside REBENVDT > SPECLOBJ."""
    obj = _make_cube()
    spawn = {"location": (1000, 2000, 3000), "name": "gen1",
             "orientation": 0, "type": 0, "flags": MP_SPAWN_FLAGS}
    data = build_rif_level([obj], "lvl", spawns=[spawn])
    idx, size = _find_chunk(data, "AVPGENER")
    assert idx > 0, "AVPGENER missing when a spawn is given"
    # Location is already in RIF millimetres and must be written verbatim:
    # converting it again here is the bug that once put every light at 0,0,0.
    assert _read_i32(data, idx + 12) == 1000, "x not written verbatim"
    assert _read_i32(data, idx + 16) == 2000, "y not written verbatim"
    assert _read_i32(data, idx + 20) == 3000, "z not written verbatim"
    # Payload layout: 0 location, 12 orientation, 16 type, 20 flags, 24 the four
    # bytes, 28 name. The chunk header adds 12, so flags sit at idx + 32.
    assert _read_i32(data, idx + 28) == 0, "type should be 0 for a spawn"
    assert _read_i32(data, idx + 32) == MP_SPAWN_FLAGS, "flags changed"
    # Payload is round_up_to_4(29 + len(name)): 36 for a four-character name,
    # plus the 12-byte header. The name is padded, not truncated.
    assert size == 48, f"chunk size should be 48, got {size}"


@test
def test_spawn_orientation_is_masked_to_twelve_bits():
    """Only 12 bits of orientation survive, as the engine loads them."""
    obj = _make_cube()
    data = build_rif_level(
        [obj], "lvl",
        spawns=[{"location": (0, 0, 0), "name": "g", "orientation": 4096 + 17,
                 "type": 0, "flags": MP_SPAWN_FLAGS}])
    idx, _size = _find_chunk(data, "AVPGENER")
    assert _read_i32(data, idx + 24) == 17, "orientation was not masked"


@test
def test_generator_names_are_made_unique():
    """Duplicate names would cross-link AVPGENEX, so they must be fixed.

    The engine matches a generator's extra data by comparing this string, so two
    identical names would attach the wrong settings — or none.
    """
    obj = _make_cube()
    spawns = [{"location": (0, 0, 0), "name": "same", "orientation": 0,
               "type": 1, "flags": NPC_FLAGS},
              {"location": (0, 0, 0), "name": "same", "orientation": 0,
               "type": 1, "flags": NPC_FLAGS}]
    data = build_rif_level([obj], "lvl", spawns=spawns)
    names = []
    for payload in _all_chunk_payloads(data, "AVPGENER"):
        names.append(payload[28:].split(b"\x00")[0])
    assert len(names) == 2, names
    assert len(set(names)) == 2, f"names are not unique: {names}"


@test
def test_global_generator_written_for_npc_generators():
    """GLOGENDC appears, directly under REBENVDT, whenever NPCs can spawn.

    It is not decoration: every retail level with non-zero alien weights also
    carries this chunk, and without a budget the engine has nothing to spawn.
    """
    obj = _make_cube()
    npc = {"location": (0, 0, 0), "name": "gen1", "orientation": 0,
           "type": 1, "flags": NPC_FLAGS}
    data = build_rif_level([obj], "lvl", spawns=[npc])
    idx, size = _find_chunk(data, "GLOGENDC")
    assert idx > 0, "GLOGENDC missing for a level with an NPC generator"
    assert size == 40, f"GLOGENDC size should be 40 (12+28), got {size}"


@test
def test_player_spawns_alone_need_no_global_generator():
    """A level of nothing but player spawns must not gain a GLOGENDC.

    The engine places players itself, so a budget would be dead weight — and
    adding one silently would make the exporter's own test files differ from
    what the user placed.
    """
    obj = _make_cube()
    spawn = {"location": (0, 0, 0), "name": "gen1", "orientation": 0,
             "type": 0, "flags": MP_SPAWN_FLAGS}
    data = build_rif_level([obj], "lvl", spawns=[spawn])
    assert _find_chunk(data, "AVPGENER")[0] > 0, "the spawn itself is missing"
    assert _find_chunk(data, "GLOGENDC")[0] < 0, \
        "player spawns must not force a GLOGENDC"


@test
def test_global_generator_defaults_match_retail():
    """The default budget is the commonest retail combination."""
    obj = _make_cube()
    npc = {"location": (0, 0, 0), "name": "gen1", "orientation": 0,
           "type": 1, "flags": NPC_FLAGS}
    data = build_rif_level([obj], "lvl", spawns=[npc])
    idx, _size = _find_chunk(data, "GLOGENDC")
    fields = [_read_i32(data, idx + 12 + 4 * i) for i in range(7)]
    enemy, max_npcs, per_minute, accel, hive, spare1, spare2 = fields
    assert enemy == 0, f"default should be aliens, got {enemy}"
    assert max_npcs == 25, f"MaxNPCSOnLevel default is {max_npcs}"
    assert per_minute == 4, f"NPCSPerMinute default is {per_minute}"
    assert accel == 2, f"NPCAcceleration default is {accel}"
    assert hive == 32000, f"HiveStateChangeTime default is {hive}"
    assert (spare1, spare2) == (0, 0), "spares must stay zero"


@test
def test_global_generator_can_be_suppressed_and_overridden():
    """`False` omits the chunk; a dict overrides individual fields."""
    obj = _make_cube()
    npc = {"location": (0, 0, 0), "name": "gen1", "orientation": 0,
           "type": 1, "flags": NPC_FLAGS}

    data = build_rif_level([obj], "lvl", spawns=[npc],
                           global_generator=False)
    assert _find_chunk(data, "GLOGENDC")[0] < 0, \
        "an explicit False must suppress the chunk"

    data = build_rif_level([obj], "lvl", spawns=[npc],
                           global_generator={"max_npcs": 40,
                                             "enemy_generated": 1})
    idx, _size = _find_chunk(data, "GLOGENDC")
    assert _read_i32(data, idx + 12) == 1, "enemy_generated override ignored"
    assert _read_i32(data, idx + 16) == 40, "max_npcs override ignored"


@test
def test_placeables_module_builds_the_menu():
    """Every placeable entry has its own operator description.

    Blender takes a menu item's tooltip from its operator class, so a shared
    operator would show one text everywhere. The table exists to avoid that, and
    this checks it in Blender rather than only against the stub.
    """
    placeables = load_package_module("placeables")
    assert len(placeables.PLACEABLES) == len(placeables.PLACEABLE_OPERATORS), \
        "one operator per menu entry expected"
    descriptions = {}
    for spec in placeables.PLACEABLES:
        cls = placeables.PLACEABLE_OPERATORS[spec.key]
        assert cls.bl_description == spec.description, spec.key
        assert len(spec.description) > 40, \
            f"{spec.label}: tooltip too short to be descriptive"
        assert spec.description not in descriptions.values(), \
            f"{spec.label} shares its tooltip with another entry"
        descriptions[spec.key] = spec.description
    # Categories must come first in the menu, and each must hold something.
    for category, label in placeables.CATEGORY_LABELS:
        entries = [s for s in placeables.PLACEABLES if s.category == category]
        assert entries, f"category {label} is empty"


@test
def test_placeable_properties_register_in_blender():
    """The property group really exposes its fields once registered.

    This is the check that a `from __future__ import annotations` mistake would
    break: that makes the annotations strings, Blender then registers nothing,
    and the panel silently comes up empty.

    A PropertyGroup cannot be constructed directly — Blender hands out one
    instance per ID through the pointer property — so the group is registered
    and read back off an object, which is also how the panel reaches it.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    annotations = getattr(group, "__annotations__", {})
    assert annotations, "the property group declares no fields"
    for field in ("race_marine", "race_alien", "race_predator", "npc_type",
                  "sub_type", "mix_drone"):
        assert field in annotations, f"missing declared field {field}"
        # A string annotation means Blender cannot build the property from it.
        assert not isinstance(annotations[field], str), (
            f"{field} is declared as a string annotation, so Blender would "
            "skip it — remove `from __future__ import annotations`")

    # The group carries a collection of switch targets, and Blender will not
    # build it unless the target group is registered first.
    bpy.utils.register_class(placeables.RIF_SwitchTarget)
    bpy.utils.register_class(group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    holder = None
    try:
        holder = bpy.data.objects.new("PropTest", None)
        bpy.context.collection.objects.link(holder)
        settings = holder.rif_placeable
        assert settings.race_marine is True, "race_marine default is wrong"
        assert settings.race_alien is True, "race_alien default is wrong"
        assert settings.race_predator is True, "race_predator default is wrong"
        # An enum identifier is a string, not a number. The list is built by a
        # callback so it can follow the object's kind, and a callback enum has no
        # default to resolve -- Blender lands on the first item. Every entry that
        # needs a creature sets it explicitly, so this is the bare-object value.
        assert settings.npc_type == "0", "npc_type default is wrong"
        # Zero like the other fourteen, so a fresh generator is weightless and
        # falls back to the level default instead of silently rolling drones.
        assert settings.mix_drone == 0, "mix_drone default is wrong"
        # The fields must be writable, not read-only placeholders.
        settings.npc_type = "8"
        assert holder.rif_placeable.npc_type == "8", "npc_type is not writable"
    finally:
        if holder is not None:
            bpy.data.objects.remove(holder, do_unlink=True)
        del bpy.types.Object.rif_placeable
        bpy.utils.unregister_class(group)
        bpy.utils.unregister_class(placeables.RIF_SwitchTarget)


@test
def test_every_icon_name_exists_in_blender():
    """No `icon=` string may name an icon Blender does not have.

    An invented icon does not fail at import: it raises inside `draw()` on every
    redraw, so the panel never appears and the console fills with the same
    traceback. `icon="LOGIC"` shipped exactly that way.

    The scan walks the AST rather than matching text, because a regular
    expression also matches the `icon="LOGIC"` quoted inside this very
    docstring — which is how a guard ends up reporting itself.
    """
    import ast
    function = bpy.types.UILayout.bl_rna.functions["label"]
    valid = {item.identifier
             for item in function.parameters["icon"].enum_items}
    assert valid, "could not read Blender's icon enum"

    bad = []
    for path in _sources_under_package():
        text = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            bad.append(f"{path.name} does not parse: {exc}")
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            for keyword in node.keywords:
                if keyword.arg != "icon":
                    continue
                value = keyword.value
                if isinstance(value, ast.Constant) and \
                        isinstance(value.value, str):
                    if value.value not in valid:
                        bad.append(f"{path.name}:{value.lineno} uses "
                                   f"{value.value!r}")
    assert not bad, "invalid icon names: " + "; ".join(bad)

    # The scan above only sees literal `icon="..."` keywords. A menu drawn as
    # `layout.operator(..., icon=spec.icon)` takes its icon from the table, and
    # that is where `EMPTY_CIRCLE` hid: valid to the AST scan, fatal at draw
    # time. The values have to be read from the table too.
    placeables = load_package_module("placeables")
    table_bad = [f"PLACEABLES[{s.key}].icon = {s.icon!r}"
                 for s in placeables.PLACEABLES if s.icon not in valid]
    assert not table_bad, \
        "invalid icons in the placeables table: " + "; ".join(table_bad)


@test
def test_category_menus_draw():
    """Every category menu must draw, exercising each entry's icon.

    A menu is drawn far less often than a panel, so a bad icon here can sit
    unnoticed until the user happens to open that one category. The recording
    layout checks the icon passed to every operator call.
    """
    placeables = load_package_module("placeables")
    layout = _RecordingLayout(record_icons=True)
    for category, label in placeables.CATEGORY_LABELS:
        menu = placeables.CATEGORY_MENUS[category]
        layout.reset()
        menu.draw(_PanelHost(layout), bpy.context)
        assert layout.calls, f"menu {label} drew nothing"
        operators = [c for c in layout.calls if c[0] == "operator"]
        assert operators, f"menu {label} listed no entries"
    # The top-level AvP menu must also draw, including its separators.
    layout.reset()
    placeables.menu_draw(_PanelHost(layout), bpy.context)
    assert any(c[0] == "menu" for c in layout.calls), \
        "the AvP menu listed no categories"


def _sources_under_package():
    """Return every .py file in the add-on, for the icon scan."""
    root = Path(_PACKAGE_DIR)
    return [p for p in root.rglob("*.py") if "__pycache__" not in p.parts]


@test
def test_placeable_panel_draws_for_every_kind():
    """The properties panel must draw for each placeable kind.

    Blender swallows exceptions raised while drawing a panel: the panel simply
    comes up empty and the console repeats the same traceback on every redraw.
    That is how the invalid `icon="LOGIC"` shipped unnoticed — a syntax-clean
    module that fails only at draw time.

    A recording layout stands in for the real one. It validates every icon
    against Blender's enum and resolves every `prop()` target, which is what
    catches a missing settings field.
    """
    placeables = load_package_module("placeables")
    panel = placeables.RIF_PT_placeable
    group = placeables.RIF_PlaceableSettings

    # The group carries a collection of switch targets, and Blender will not
    # build it unless the target group is registered first.
    bpy.utils.register_class(placeables.RIF_SwitchTarget)
    bpy.utils.register_class(group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    holder = None
    try:
        holder = bpy.data.objects.new("PanelTest", None)
        bpy.context.collection.objects.link(holder)
        # Blender's panel draw reads the active object off the context.
        bpy.context.view_layer.objects.active = holder
        holder.select_set(True)

        layout = _RecordingLayout(record_icons=True)
        for kind in sorted({
                placeables.KIND_PLAYER_START_SP,
                placeables.KIND_PLAYER_START_MP,
                placeables.KIND_NPC,
                placeables.KIND_DEFAULT_ENEMY,
                placeables.KIND_WEIGHTED,
                placeables.KIND_WAYPOINT,
                placeables.KIND_PATROL_PATH,
                placeables.KIND_GLOBAL_GENERATOR}):
            holder.rif_placeable.kind = kind
            layout.reset()
            # Unbound call: the panel only needs a `self` carrying `.layout`.
            panel.draw(_PanelHost(layout), bpy.context)
            assert layout.calls, f"draw() did nothing for kind {kind}"
    finally:
        if holder is not None:
            bpy.data.objects.remove(holder, do_unlink=True)
        del bpy.types.Object.rif_placeable
        bpy.utils.unregister_class(group)
        bpy.utils.unregister_class(placeables.RIF_SwitchTarget)


class _PanelHost:
    """Minimal `self` for calling a panel's draw() outside Blender's UI."""

    def __init__(self, layout):
        self.layout = layout


class _RecordingLayout:
    """Stand-in for a UILayout that records calls and checks icon names."""

    def __init__(self, record_icons=False):
        self.calls = []
        self.record_icons = record_icons
        self._valid_icons = None
        if record_icons:
            function = bpy.types.UILayout.bl_rna.functions["label"]
            self._valid_icons = {item.identifier
                                 for item in function.parameters["icon"]
                                 .enum_items}

    def reset(self):
        """Forget the recorded calls, keeping the icon set."""
        self.calls = []

    def _check_icon(self, icon):
        if icon is None or not self._valid_icons:
            return
        assert icon in self._valid_icons, \
            f"draw() used an icon Blender does not have: {icon!r}"

    def label(self, text="", icon=None, **_kwargs):
        """Record a label, checking its icon."""
        self._check_icon(icon)
        self.calls.append(("label", text))

    def prop(self, data, name, **_kwargs):
        """Record a property, forcing the field to resolve."""
        if isinstance(name, str):
            getattr(data, name)   # raises when the field does not exist
        self.calls.append(("prop", name))

    def box(self):
        """Return a nested layout that records into the same list."""
        return self

    def row(self, **_kwargs):
        """Return a nested layout that records into the same list."""
        return self

    def column(self, **_kwargs):
        """Return a nested layout that records into the same list."""
        return self

    def separator(self, **_kwargs):
        """Record a separator."""
        self.calls.append(("separator", None))

    def operator(self, idname="", text="", icon=None, **_kwargs):
        """Record an operator entry, checking its icon."""
        self._check_icon(icon)
        self.calls.append(("operator", idname))

    def menu(self, idname="", text="", icon=None, **_kwargs):
        """Record a submenu entry, checking its icon."""
        self._check_icon(icon)
        self.calls.append(("menu", idname))


@test
def test_generator_weights_reach_the_file():
    """A weighted generator gains AVPGENEX > AVPGENNM + GENEXSET.

    The mixed generator was inert in game because ADVANCEDGENERATOR was set but
    the extended settings were never written. This checks the whole chain: the
    extra chunk exists, it sits beside its generator in SPECLOBJ, its name
    matches, and the weights land in the right slots.
    """
    obj = _make_cube()
    spec = {"location": (0, 0, 0), "name": "mixed", "orientation": 0,
            "type": 0, "flags": 0x08003801,
            "weights": {"Alien_Wt": 3, "PredAlien_Wt": 1,
                        "Praetorian_Wt": 0}}
    data = build_rif_level([obj], "lvl", spawns=[spec])

    idx, size = _find_chunk(data, "AVPGENEX")
    assert idx > 0, "AVPGENEX missing for a generator with weights"
    # 12 header + [12 + 8 name] + [12 + 84 settings]. `_find_chunk` reports the
    # whole chunk, so the AVPGENEX header is included; the payload alone is 116.
    assert size == 128, f"AVPGENEX should be 128 bytes for 'mixed', got {size}"

    payload = _chunk_payload(data, "GENEXSET")
    assert payload is not None, "GENEXSET missing inside AVPGENEX"
    # Header: 2x i32, 4x u8, 2x i32 = 20 bytes, then data_size and 15 weights.
    assert len(payload) == 84, f"GENEXSET must be 84 bytes, got {len(payload)}"
    rate, increase = struct.unpack_from("<2i", payload, 0)
    assert (rate, increase) == (0, 0), (rate, increase)
    limit = payload[8]
    assert limit == 0, limit
    data_size = struct.unpack_from("<i", payload, 20)[0]
    assert data_size == 64, f"weights.data_size must be 64, got {data_size}"
    weights = struct.unpack_from("<15i", payload, 24)
    assert weights[11] == 3, f"Alien_Wt should be 3, got {weights[11]}"
    assert weights[12] == 1, f"PredAlien_Wt should be 1, got {weights[12]}"
    assert weights[13] == 0, f"Praetorian_Wt should be 0, got {weights[13]}"
    assert sum(weights) == 4, "the weights must sum to the roll total"

    names = _chunk_payload(data, "AVPGENNM")
    assert names is not None, "AVPGENNM missing"
    assert names.split(b"\x00")[0] == b"mixed", \
        "the name chunk must match the generator, or the engine links nothing"


@test
def test_extra_chunk_follows_a_deduplicated_name():
    """AVPGENEX must carry the name actually written, not the requested one.

    The engine links extra data by string comparison, so a generator renamed to
    avoid a collision needs its settings renamed with it. Otherwise the two
    halves disagree and the weights are silently dropped.
    """
    obj = _make_cube()
    spawns = [{"location": (0, 0, 0), "name": "same", "orientation": 0,
               "type": 0, "flags": 0x08003801,
               "weights": {"Alien_Wt": 1}},
              {"location": (0, 0, 0), "name": "same", "orientation": 0,
               "type": 0, "flags": 0x08003801,
               "weights": {"Alien_Wt": 2}}]
    data = build_rif_level([obj], "lvl", spawns=spawns)

    generator_names = []
    for payload in _all_chunk_payloads(data, "AVPGENER"):
        generator_names.append(payload[28:].split(b"\x00")[0])
    extra_names = []
    for payload in _all_chunk_payloads(data, "AVPGENNM"):
        extra_names.append(payload.split(b"\x00")[0])
    assert len(generator_names) == 2, generator_names
    assert len(extra_names) == 2, extra_names
    assert sorted(generator_names) == sorted(extra_names), (
        f"generators {generator_names} and their extra data {extra_names} "
        "do not line up")


@test
def test_plain_generator_gets_no_extra_chunk():
    """A fixed NPC generator must not gain an AVPGENEX.

    Retail writes 614 of its 1064 fixed-NPC generators as a bare AVPGENER, and
    the drone that worked in game was exactly that. Adding settings would set
    ADVANCEDGENERATOR and change which code path the engine takes.
    """
    obj = _make_cube()
    npc = {"location": (0, 0, 0), "name": "drone", "orientation": 0,
           "type": 1, "flags": 0x00003801}
    data = build_rif_level([obj], "lvl", spawns=[npc])
    assert _find_chunk(data, "AVPGENER")[0] > 0, "the generator is missing"
    assert _find_chunk(data, "AVPGENEX")[0] < 0, \
        "a fixed-NPC generator must stay a bare AVPGENER"
    assert _find_chunk(data, "GENEXSET")[0] < 0, \
        "a fixed-NPC generator must carry no weights"


@test
def test_zero_weight_generator_still_writes_settings():
    """All-zero weights are a real setup, not an omission.

    They mean "use the level's default creature", and the engine can only reach
    that fallback if the extended settings chunk exists. Dropping it when the
    total is zero would break the Default Enemy Generator.
    """
    obj = _make_cube()
    spec = {"location": (0, 0, 0), "name": "default", "orientation": 0,
            "type": 0, "flags": 0x08003801,
            "weights": {"Alien_Wt": 0, "PredAlien_Wt": 0,
                        "Praetorian_Wt": 0}}
    data = build_rif_level([obj], "lvl", spawns=[spec])
    assert _find_chunk(data, "AVPGENEX")[0] > 0, \
        "the extra chunk is required even with no weights"
    payload = _chunk_payload(data, "GENEXSET")
    assert payload is not None, "GENEXSET missing"
    weights = struct.unpack_from("<15i", payload, 24)
    assert sum(weights) == 0, weights


@test
def test_no_default_enemy_generator_entry():
    """The menu has one spawning generator, not two.

    `Default Enemy Generator` existed only as "a generator with no weights": the
    engine still honours that (`Objsetup.cpp:3105` falls back to GLOGENDC's
    creature when every weight is zero), but two menu entries that differ by a
    table the engine treats as optional made the choice look bigger than it is.
    A Mixed generator with all zeros is the same object.
    """
    placeables = load_package_module("placeables")
    kinds = {spec.kind for spec in placeables.PLACEABLES
             if spec.category == placeables.CAT_GENERATOR}
    assert placeables.KIND_DEFAULT_ENEMY not in kinds, (
        "the Default Enemy Generator entry is still in the menu")
    assert placeables.KIND_WEIGHTED in kinds, "the spawning generator went missing"


@test
def test_global_generator_panel_fields_reach_the_chunk():
    """The placed marker's budget fields must be what lands in GLOGENDC.

    The panel used to show a static note with no fields at all, so the level's
    NPC cap and rate could not be set from Blender even though the chunk
    supports them.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    # The group carries a collection of switch targets, and Blender will not
    # build it unless the target group is registered first.
    bpy.utils.register_class(placeables.RIF_SwitchTarget)
    bpy.utils.register_class(group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    holder = None
    try:
        # The cube comes first: `_make_cube` clears the scene, which would take
        # the marker with it.
        cube = _make_cube()
        holder = bpy.data.objects.new("GlobalGen", None)
        bpy.context.collection.objects.link(holder)
        # Both must be set: the marker property is what the collector finds the
        # object by, the group field is what it reads. The menu operator sets
        # both together, so a divergence here would be a test artefact.
        holder[placeables.PLACEABLE_PROP] = placeables.KIND_GLOBAL_GENERATOR
        holder.rif_placeable.kind = placeables.KIND_GLOBAL_GENERATOR
        holder.rif_placeable.max_npcs = 7
        holder.rif_placeable.npcs_per_minute = 30
        holder.rif_placeable.npc_acceleration = 5
        holder.rif_placeable.hive_state_change_time = 1000
        holder.rif_placeable.enemy_kind = "marines"

        # The operator reads the marker off the scene, so it must be the active
        # object for `_collect_global_generator` to find the settings.
        bpy.context.view_layer.objects.active = holder
        operators = load_operators()
        overrides = operators._collect_global_generator(bpy.context)
        assert overrides is not None, "the marker was not collected"
        assert overrides["max_npcs"] == 7, overrides
        assert overrides["npcs_per_minute"] == 30, overrides
        assert overrides["enemy_generated"] == 1, \
            "marines must map to EnemyGenerated = 1"

        cube = _make_cube()
        data = build_rif_level([cube], "lvl", spawns=[{
            "location": (0, 0, 0), "name": "gen1", "orientation": 0,
            "type": 1, "flags": NPC_FLAGS}],
            global_generator=overrides)
        idx, _size = _find_chunk(data, "GLOGENDC")
        assert idx > 0, "GLOGENDC missing"
        fields = [_read_i32(data, idx + 12 + 4 * i) for i in range(7)]
        assert fields[0] == 1, f"enemy_generated is {fields[0]}, expected 1"
        assert fields[1] == 7, f"MaxNPCSOnLevel is {fields[1]}, expected 7"
        assert fields[2] == 30, f"NPCSPerMinute is {fields[2]}, expected 30"
        assert fields[4] == 1000, f"HiveStateChangeTime is {fields[4]}"
    finally:
        try:
            if holder is not None:
                bpy.data.objects.remove(holder, do_unlink=True)
        except (ReferenceError, RuntimeError):
            pass
        del bpy.types.Object.rif_placeable
        bpy.utils.unregister_class(group)
        bpy.utils.unregister_class(placeables.RIF_SwitchTarget)


@test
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


class _ReportRecorder:
    """Minimal operator stand-in that records report() calls."""

    def __init__(self):
        self.reports = []

    def report(self, levels, message):
        """Record one report call."""
        self.reports.append((tuple(levels), message))

    def warnings(self):
        """Return the messages reported at WARNING level."""
        return [m for levels, m in self.reports if "WARNING" in levels]


@test
def test_player_start_comes_only_from_a_placed_object():
    """The spawn must come from a Player Start object, and from nothing else.

    Three settings used to describe this one point, resolved in an order where
    the default shadowed the coordinate fields. The check that matters is that
    removing them left exactly one source.
    """
    operators = load_operators()
    placeables = load_package_module("placeables")

    _clear_scene()
    assert operators._resolve_player_start(bpy.context) is None, \
        "an empty scene must yield no player start"

    marker = bpy.data.objects.new("PlayerStart", None)
    bpy.context.collection.objects.link(marker)
    marker[operators.MARKER_PROP] = operators.PLAYER_START_MARKER
    marker.location = (1.5, 2.5, 3.5)
    # The resolver reads matrix_world, which background mode does not recompute
    # on its own, so without this it sees the position from before the line
    # above. Every other test that reads a world transform does the same.
    bpy.context.view_layer.update()
    found = operators._resolve_player_start(bpy.context)
    assert found == (1.5, 2.5, 3.5), found
    assert placeables.PLAYER_START_MARKER == operators.PLAYER_START_MARKER, \
        "the marker string must agree between the menu and the exporter"


@test
def test_missing_player_start_is_reported():
    """A level with no way in must be reported, not exported in silence.

    The old "Safe Spawn" toggle placed the start automatically and said nothing,
    so a level whose geometry it mis-measured looked fine until it was played.
    """
    operators = load_operators()
    recorder = _ReportRecorder()

    # No start and no multiplayer spawn: this is the case worth warning about.
    operators._report_player_start(recorder, None, [])
    assert recorder.warnings(), "a level with no way in must warn"
    message = recorder.warnings()[0]
    assert "world origin" in message, message

    # A start exists: nothing to say.
    recorder = _ReportRecorder()
    operators._report_player_start(recorder, (0.0, 0.0, 0.0), [])
    assert not recorder.reports, recorder.reports

    # Multiplayer spawns are a legitimate way in, so this is information only.
    # The spec carries the marker kind, which is what `_collect_spawns` puts
    # there; the flags alone were a second source of truth that drifted.
    placeables = load_package_module("placeables")
    recorder = _ReportRecorder()
    operators._report_player_start(
        recorder, None,
        [{"kind": placeables.KIND_PLAYER_START_MP, "flags": 0x48002801}])
    assert not recorder.warnings(), \
        "multiplayer spawns must not be reported as a problem"
    assert recorder.reports, "it should still be mentioned"


class _FakeExportSettings:
    """Stands in for the export operator, which Blender will not let us create.

    `RIF_OT_export()` raises "bpy_struct.__new__(struct): expected a single
    argument" in real Blender — the offline stub allowed it, so this is another
    place the stub was more permissive than Blender. The layout lives in a
    module-level function precisely so it can be exercised with this stand-in.
    """

    def __init__(self, mode="LEVEL", custom_name=False):
        self.export_mode = mode
        self.link_mode = "OUTLINER"
        self.use_custom_name = custom_name
        self.level_name = "custom"
        self.global_scale = 1.0
        self.override_shape_flags = False
        self.shape_flags_override = 0
        self.export_selected_only = False


def _draw_export(module, mode, custom_name=False):
    """Return the property names the export layout draws for one mode."""
    layout = _RecordingLayout(record_icons=True)
    module._draw_export_settings(
        layout, _FakeExportSettings(mode, custom_name=custom_name))
    return [name for kind, name in layout.calls if kind == "prop"]


def _export_rna():
    """Return the export operator's settings, keyed by identifier.

    Two things have to be right, and both cost a round of debugging:

    * the class must be registered, or `bpy.ops.export_scene.rif` does not
      resolve at all;
    * the settings are NOT in `cls.bl_rna.properties`. That is the RNA of the
      operator *type* and lists only base fields (`bl_idname`, `bl_options`, …)
      even after registration. They live behind the operator itself, via
      `bpy.ops.export_scene.rif.get_rna_type().properties`.
    """
    operators = load_operators()
    cls = operators.RIF_OT_export
    if not cls.is_registered:
        bpy.utils.register_class(cls)
    rna = bpy.ops.export_scene.rif.get_rna_type()
    return {prop.identifier: prop for prop in rna.properties}


@test
def test_export_panel_is_sectioned_and_mode_aware():
    """The export settings must be grouped, and hide what a mode ignores.

    Blender lists an operator's properties flat, in declaration order, unless
    `draw()` says otherwise. `Level Name` is written only in Level mode, so
    showing it in Single Shape or Multi-Object invites the user to fill in a
    field that is silently discarded.
    """
    operators = load_operators()
    for mode in ("SHAPE", "COLLECTION", "LEVEL"):
        drawn = _draw_export(operators, mode)
        assert drawn, f"nothing drawn for mode {mode}"
        assert "export_mode" in drawn, drawn
        if mode == "LEVEL":
            # The name follows the scene by default, so the switch is always
            # there and the field only when it is turned on.
            assert "link_mode" in drawn, (
                f"Level mode must offer the link mode: {drawn}")
            assert "use_custom_name" in drawn, (
                f"Level mode must offer the custom-name switch: {drawn}")
            assert "level_name" not in drawn, (
                f"Level Name must stay hidden until Custom Name is on: {drawn}")
        else:
            assert "use_custom_name" not in drawn, (
                f"{mode} does not write an environment, so Custom Name must "
                f"not be offered: {drawn}")
            assert "level_name" not in drawn, (
                f"{mode} does not write an environment, so Level Name must "
                f"not be offered: {drawn}")

    custom = _draw_export(operators, "LEVEL", custom_name=True)
    assert "level_name" in custom, (
        f"Custom Name must reveal the field: {custom}")

    # Every name the layout uses has to be a real property of the operator, or
    # the panel raises on draw and Blender swallows the exception.
    available = set(_export_rna())
    used = set(_draw_export(operators, "LEVEL"))
    missing = sorted(n for n in used if n not in available)
    assert not missing, f"the layout uses unknown properties: {missing}"


@test
def test_export_defaults_match_the_intended_workflow():
    """A level export must be the default, and the name must be memorable."""
    props = _export_rna()
    assert props["export_mode"].default == "LEVEL", \
        "exporting a level should not need the mode changed first"
    assert props["level_name"].default == "custom", \
        props["level_name"].default
    assert abs(props["global_scale"].default - 1.0) < 1e-9, \
        "unscaled must be the default, so no ENVSDSCL is written"


@test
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


def _vmdarray_peers(data):
    """Return the peer indices listed by each VMDARRAY, in file order."""
    result = []
    for payload in _all_chunk_payloads(data, "VMDARRAY"):
        count = struct.unpack_from("<I", payload, 0)[0]
        result.append([struct.unpack_from("<4i", payload, 4 + 16 * k)[0]
                       for k in range(count)])
    return result


def _adjmdlep_entries(data):
    """Return [(peer, flags, (x, y, z)), ...] for each ADJMDLEP."""
    result = []
    for payload in _all_chunk_payloads(data, "ADJMDLEP"):
        count = struct.unpack_from("<I", payload, 0)[0]
        entries = []
        for k in range(count):
            index, flags = struct.unpack_from("<2i", payload, 4 + 20 * k)
            point = struct.unpack_from("<3i", payload, 12 + 20 * k)
            entries.append((index, flags, point))
        result.append(entries)
    return result


@test
def test_visibility_link_to_a_missing_module_is_reported():
    """A Links entry naming a module that is gone is an error, not a silent drop.

    `_visibility_links` keeps only names that still match an exported module
    (`operators.py:2838`), so a renamed or deleted module costs the author a room that
    never draws from its neighbour. The validator has to be the thing that says so.
    """
    first, second = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    second.rif_ai_master = ""   # no cluster: this test is about visibility
    _ensure_link_properties()
    operators = load_operators()
    link = first.rif_module_links.add()
    link.target_name = second.name
    link = first.rif_module_links.add()
    link.target_name = "Room_That_Was_Deleted"

    objs = operators._gather_meshes(bpy.context, False)
    hierarchy = operators._build_hierarchy(objs, "OUTLINER")
    problems = operators._visibility_link_problems(bpy.context, objs, hierarchy)
    assert any("Room_That_Was_Deleted" in problem for problem in problems), problems
    # The link that does resolve must not be reported, and neither must the module on
    # the far side of it: `_visibility_links` makes the pair symmetric.
    assert not any(second.name in problem for problem in problems), problems
    print(f"    zgloszono {len(problems)} problem(ow), m.in. martwy link")


def _title_case(phrase):
    """Return the Title Case form of a phrase, by the panel's text contract."""
    small = {"a", "an", "and", "as", "at", "but", "by", "for", "from", "in",
             "into", "nor", "of", "on", "onto", "or", "per", "the", "to", "up",
             "via", "with"}
    acronyms = {"AI", "AvP", "FMV", "NPC", "RIM", "UV", "SMK", "RIF", "HUD", "ID"}
    words = phrase.split()
    last = len(words) - 1
    result = []
    for index, word in enumerate(words):
        bare = word.strip("()[]")
        if bare.upper() in acronyms:
            result.append(word.replace(bare, bare.upper()))
        elif 0 < index < last and word.lower() in small:
            result.append(word.lower())
        elif word[:1].isupper() or not word[:1].isalpha():
            result.append(word)
        else:
            result.append(word[:1].upper() + word[1:])
    return " ".join(result)


@test
def test_panel_titles_follow_the_text_contract():
    """Titles are Title Case, plain, and carry an icon.

    A label that opens a box is a title; everything else is a status or help line and is
    free to be a sentence. Checked on the source rather than through `draw()`, because
    the panel needs a real context and the contract is about the text itself.
    """
    import pathlib
    import re

    module = load_package_module("placeables")
    source = pathlib.Path(module.__file__).read_text(encoding="utf-8")
    lines = source.splitlines()
    box = re.compile(r"^\s*(\w+)\s*=\s*(\w+)\.box\(\)")
    label = re.compile(r'^\s*(\w+)\.label\(\s*text="([^"]+)"(.*)$')
    dynamic = re.compile(r'^\s*\w+\.label\(\s*text=f"')

    boxes = []
    titles = []
    for number, line in enumerate(lines, 1):
        match = box.match(line)
        if match:
            boxes.append(number)
            continue
        if dynamic.match(line) and boxes and boxes[-1] == number - 1:
            titles.append((number, "<f-string>", line))
            continue
        match = label.match(line)
        if match and boxes and boxes[-1] == number - 1:
            titles.append((number, match.group(2), match.group(3)))

    assert titles, "no box titles found: the pattern is out of date"
    problems = []
    for number, phrase, rest in titles:
        if _title_case(phrase) != phrase:
            problems.append(f"{number}: {phrase!r} is not Title Case "
                            f"({_title_case(phrase)!r})")
        if phrase == "<f-string>":
            problems.append(f"{number}: a title must be a constant, not an f-string")
            continue
        if any(character.isdigit() or character in "?:"
               for character in phrase) or phrase.endswith("."):
            problems.append(f"{number}: {phrase!r} carries a number or punctuation")
        # A label may put its icon on the next line, so the call is read as a whole.
        call = rest + (lines[number] if number < len(lines) else "")
        if "icon=" not in call:
            problems.append(f"{number}: {phrase!r} has no icon")
    assert not problems, "\n    ".join(problems)
    print(f"    {len(titles)} tytulow spelnia kontrakt")


@test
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


@test
def test_switch_target_uses_the_object_id():
    """A target carries MD5(level + name), not the virtual-object id.

    `Object_Chunk::CalculateID` (`OBCHUNK.CPP:394-425`) glues the level's RIFFNAME to the
    object's name and zeroes the eighth byte. Getting this wrong makes every switch point at
    an id no object has, so the request is delivered to nobody.
    """
    import hashlib

    trigger = load_package_module("rif.chunks.trigger")
    expected = bytearray(hashlib.md5(b"BugoutLamp").digest()[:8])
    expected[7] = 0
    actual = trigger.object_id("Bugout", "Lamp")
    assert actual == bytes(expected), actual.hex()
    assert actual != trigger.virtual_object_id("Lamp"), \
        "the target still uses the virtual-object id"
    print(f"    id = {actual.hex()}")


@test
def test_area_switch_can_target_a_lamp():
    """A lamp is addressable and the switch stores the lamp's own id.

    Retail switches drive lamps 872 times, so a lamp must be in the addressable set; an
    exporter that only offered kill volumes and other switches could not express the
    commonest trigger in the game.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    bpy.utils.register_class(placeables.RIF_SwitchTarget)
    bpy.utils.register_class(group)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        switch, lamp = _cubes_at([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
        switch.name = "AreaSwitch"
        lamp.name = "Lamp"
        switch[placeables.PLACEABLE_PROP] = placeables.KIND_AREA_SWITCH
        switch.rif_placeable.kind = placeables.KIND_AREA_SWITCH
        entry = switch.rif_placeable.switch_targets.add()
        entry.target_name = "Lamp"
        entry.target_request = "1"

        operators = load_operators()
        objs = operators._gather_meshes(bpy.context, False)
        switches, problems = operators._collect_area_switches(bpy.context, objs,
                                                             "Bugout")
        assert not problems, problems
        assert switches, "the area switch was not collected"
        trigger = load_package_module("rif.chunks.trigger")
        stored = switches[0].targets[0].target_id
        assert stored == trigger.object_id("Bugout", "Lamp"), stored.hex()
        print(f"    cel = {stored.hex()}")
    finally:
        del bpy.types.Object.rif_placeable


@test
def test_a_level_with_no_sound_choice_keeps_the_engine_explosion():
    """With "none" chosen, the exported level carries no FRGSOUND at all.

    That is the fallback: `Bh_debri.c:676-679` plays `SID_EXPLOSION` when the shape has no
    fragment sound, and plays nothing when a chunk names a file it cannot load.
    """
    _ensure_trigger_properties()
    _ensure_module_stub_properties()
    sounds = load_package_module("sounds")
    parent, piece = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    parent.rif_fragments = True
    piece.parent = parent
    if hasattr(parent, "rif_fragment_sound"):
        parent.rif_fragment_sound = sounds.NONE_CHOICE

    data = build_rif_level([parent], "lvl")
    assert b"SHPFRAGS" in data, "the pieces were not written at all"
    assert b"FRGSOUND" not in data, "a sound chunk was written for the none choice"
    print("    brak FRGSOUND, gra zagra SID_EXPLOSION")


@test
def test_a_plain_module_carries_no_simple_strategy():
    """A module is architecture: only a door, a track or a video screen gets a strategy.

    Writing a SimpleStrategy on every module shadowed the door's own strategy, so the
    loader never registered a single door in the level.
    """
    builder = load_package_module("rif.builder")

    class _Stub:
        """A module with nothing switched on."""

        rif_placed_light = False
        rif_placed_switch = False
        rif_pickup = False
        rif_module_plat_lift = False
        rif_module_fan = False
        rif_track_enabled = False
        rif_trigger_on_destroy = False
        rif_trigger_on_pickup = False
        rif_destructible = False
        rif_trigger_explosion = "0"
        rif_video_screen = False
        rif_trigger_target = None
        rif_switch_target = None

    assert builder._placed_object_strategy(_Stub(), placed=False) is None, \
        "a plain module should carry no strategy"

    class _Screen(_Stub):
        """A video screen needs its strategy even as a module."""

        rif_video_screen = True

    assert builder._placed_object_strategy(_Screen(), placed=False) is not None, \
        "a video screen needs its strategy even as a module"
    print("    modul bez strategii, ekran z strategia")


@test
def test_a_virtual_target_keeps_its_virtual_id():
    """A message is a VIOBJECT, so a switch aimed at it uses the virtual hash.

    Everything else -- a lamp, a door, a module -- is identified by the level name glued to
    the object name, which is why one rule for both sent the message trigger nowhere.
    """
    trigger = load_package_module("rif.chunks.trigger")

    assert (trigger.target_id("Bugout", "Play_FMV", "MESSAGE")
            == trigger.virtual_object_id("Play_FMV"))
    assert (trigger.target_id("Bugout", "Lamp.011", None)
            == trigger.object_id("Bugout", "Lamp.011"))
    assert (trigger.target_id("Bugout", "AreaSwitch", "AREA_SWITCH")
            == trigger.virtual_object_id("AreaSwitch"))
    assert (trigger.target_id("Bugout", "Steam.Fan.001", "PARTICLE_GENERATOR")
            == trigger.virtual_object_id("Steam.Fan.001"))
    print("    wiadomosc, przelacznik i emiter po wirtualnym, lampa po obiektowym")


@test
def test_both_switch_collectors_resolve_their_targets():
    """An area switch and a multi switch each find a lamp, and a message by its own id.

    Retail switches drive lamps 872 times, so a lamp has to be addressable; a message is a
    VIOBJECT and carries the virtual id. Both collectors share one addressable map, which is
    what a `set` in one of them used to break.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    for cls in (placeables.RIF_SwitchTarget, group):
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        lamp, area, multi, message = _cubes_at([
            (0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (4.0, 0.0, 0.0), (6.0, 0.0, 0.0)])
        lamp.name = "Lamp"
        area.name = "AreaSwitch"
        multi.name = "MultiSwitch"
        message.name = "Play_FMV"
        for obj, kind, target in ((area, placeables.KIND_AREA_SWITCH, "Lamp"),
                                  (multi, placeables.KIND_MULTI_SWITCH, "Lamp"),
                                  (multi, placeables.KIND_MULTI_SWITCH,
                                   "Play_FMV")):
            obj[placeables.PLACEABLE_PROP] = kind
            obj.rif_placeable.kind = kind
            entry = obj.rif_placeable.switch_targets.add()
            entry.target_name = target
            entry.target_request = "1"
        message[placeables.PLACEABLE_PROP] = placeables.KIND_MESSAGE

        operators = load_operators()
        trigger = load_package_module("rif.chunks.trigger")
        objs = operators._gather_meshes(bpy.context, False)
        area_switches, area_problems = operators._collect_area_switches(
            bpy.context, objs, "Bugout")
        multi_switches, multi_problems = operators._collect_multi_switches(
            bpy.context, objs, "Bugout")
        assert not area_problems, area_problems
        assert not multi_problems, multi_problems
        assert area_switches[0].targets[0].target_id == \
            trigger.object_id("Bugout", "Lamp")
        ids = [target.target_id for target in multi_switches[0].targets]
        assert ids[0] == trigger.object_id("Bugout", "Lamp"), ids[0].hex()
        assert ids[1] == trigger.virtual_object_id("Play_FMV"), ids[1].hex()
        print("    przelaczniki: lampa po obiektowym, wiadomosc po wirtualnym")
    finally:
        del bpy.types.Object.rif_placeable


@test
def test_destructible_integrity_is_clamped_to_twenty():
    """Above 20 the engine marks the object indestructible, so 50 hits must not be written.

    `PVISIBLE.C:1144` reads an integrity above 20 as `Indestructable = Yes`, which is the
    opposite of what the Destructible checkbox asks for; a crate set to 50 hits never broke.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")

    obj = _make_cube()
    obj.rif_destructible = True
    obj.rif_integrity = 50
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 20, f"50 hits exported as {integrity}"

    obj.rif_integrity = 3
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 3, integrity

    obj.rif_integrity = 0
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 0, f"zero should mean one hit, got {integrity}"

    obj.rif_integrity = 20
    _strategy_type, _type_id, _mass, integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert integrity == 20, integrity
    print("    0 i 20 zapisane bez zmian, 50 -> 20")


def _ensure_trigger_properties():
    """Register the destruction fields the strategy reads, as the addon does."""
    if not hasattr(bpy.types.Object, "rif_destructible"):
        bpy.types.Object.rif_destructible = bpy.props.BoolProperty(default=False)
    if not hasattr(bpy.types.Object, "rif_integrity"):
        bpy.types.Object.rif_integrity = bpy.props.IntProperty(default=1)
    if not hasattr(bpy.types.Object, "rif_trigger_explosion"):
        bpy.types.Object.rif_trigger_explosion = bpy.props.StringProperty(
            default="0")
    if not hasattr(bpy.types.Object, "rif_fragment_sound"):
        bpy.types.Object.rif_fragment_sound = bpy.props.StringProperty(
            default="")
    if not hasattr(bpy.types.Object, "rif_object_mass"):
        bpy.types.Object.rif_object_mass = bpy.props.IntProperty(default=50)
    if not hasattr(bpy.types.Object, "rif_video_screen"):
        bpy.types.Object.rif_video_screen = bpy.props.BoolProperty(default=False)
    if not hasattr(bpy.types.Object, "rif_light_indestructible"):
        bpy.types.Object.rif_light_indestructible = bpy.props.BoolProperty(
            default=False)


def _strategy_fields(chunk):
    """Return (strategy_type, type_id, mass, integrity) from an AVPSTRAT chunk."""
    payload = chunk.payload()
    integrity = _read_i32(payload, 32) & 0x7FFFFFFF
    return (_read_i32(payload, 8), _read_i32(payload, 20),
            _read_i32(payload, 28), integrity)


@test
def test_plain_object_is_static_and_indestructible():
    """A placed object with no options is written as type 0 with integrity 21.

    Without the chunk the engine takes `add_default_object`, which is furniture with
    mass 5 and two hit points -- so the object could be shot across the room and broken.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    chunk = builder._trigger_strategy(obj)
    assert chunk is not None, "a plain object still produces no strategy"
    strategy_type, type_id, mass, integrity = _strategy_fields(chunk)
    assert strategy_type == 62, strategy_type
    assert type_id == 0, f"type {type_id} is not IOT_Static"
    assert mass == 0, f"mass {mass} would let physics move it"
    assert integrity == 21, f"integrity {integrity} is not above 20 (indestructible)"
    print(f"    type={type_id} mass={mass} integrity={integrity}")


@test
def test_destructible_object_keeps_its_hit_count():
    """Destructible keeps the author's integrity and a normal mass."""
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_destructible = True
    obj.rif_integrity = 3
    chunk = builder._trigger_strategy(obj)
    _strategy_type, type_id, mass, integrity = _strategy_fields(chunk)
    assert type_id == 0, type_id
    assert mass != 0, "a destructible object should keep a mass"
    assert integrity == 3, f"integrity {integrity} lost the author's hit count"
    print(f"    mass={mass} integrity={integrity}")


@test
def test_fragment_sound_chunk_matches_the_engine_layout():
    """FRGSOUND is five ints then a padded name (`fragchnk.cpp:226-254`).

    `chunk_size` is 32 + ((len + 4) & ~3), so the payload is 20 + that much. Retail's own
    numbers are the defaults: 5 m of full volume, silence by 40 m, volume 127, pitch 0.
    """
    fragments = load_package_module("rif.chunks.fragments")
    chunk = fragments.FragmentSoundChunk("litebreak.wav")
    payload = chunk.payload()
    name_length = (len("litebreak.wav") + 4) & ~3
    assert len(payload) == 20 + name_length, len(payload)
    inner, outer, volume, pitch, pad = _read_i32(payload, 0), _read_i32(payload, 4), \
        _read_i32(payload, 8), _read_i32(payload, 12), _read_i32(payload, 16)
    assert (inner, outer, volume, pitch, pad) == (5000, 40000, 127, 0, 0), \
        (inner, outer, volume, pitch, pad)
    assert payload[20:].split(b"\x00")[0] == b"litebreak.wav", payload[20:]
    print(f"    FRGSOUND {len(payload)} B")


@test
def test_fragments_carry_a_sound_when_one_is_given():
    """A SHPFRAGS chunk carries its FRGSOUND after the pieces.

    The field is a list over the game's sound library, so the test reaches the writer
    directly: what matters is that the chunk lands inside `SHPFRAGS`, which is where
    `chnkload.cpp:940` looks for it.
    """
    fragments = load_package_module("rif.chunks.fragments")
    sound = fragments.FragmentSoundChunk("chairbreak.wav")
    chunk = fragments.build_fragments_chunk([], sound=sound)
    payload = chunk.payload()
    assert b"FRGSOUND" in payload, "the sound chunk is missing"
    at = payload.index(b"FRGSOUND") + 12
    name = payload[at + 20:].split(b"\x00")[0]
    assert name == b"chairbreak.wav", name
    print(f"    dzwiek w SHPFRAGS: {name.decode('latin-1')}")


@test
def test_the_empty_sound_choice_writes_nothing():
    """The list's empty entry means "no sound", not a file called __none__.

    An EnumProperty always holds something, so the writer has to compare against
    `sounds.NONE_CHOICE`; without that the engine would look for a file by that name,
    fail to load it, and play nothing at all instead of its own explosion.
    """
    _ensure_trigger_properties()
    _ensure_module_stub_properties()
    sounds = load_package_module("sounds")
    parent, piece = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    parent.rif_fragments = True
    piece.parent = parent

    builder = load_package_module("rif.builder")
    if hasattr(parent, "rif_fragment_sound"):
        parent.rif_fragment_sound = sounds.NONE_CHOICE
    payload = builder._fragments_for(parent).payload()
    assert b"FRGSOUND" not in payload, "the empty choice still wrote a sound chunk"


def _ensure_trigger_properties():
    """Register the destruction fields the strategy reads, as the addon does."""
    if not hasattr(bpy.types.Object, "rif_destructible"):
        bpy.types.Object.rif_destructible = bpy.props.BoolProperty(default=False)
    if not hasattr(bpy.types.Object, "rif_integrity"):
        bpy.types.Object.rif_integrity = bpy.props.IntProperty(default=1)
    if not hasattr(bpy.types.Object, "rif_trigger_explosion"):
        bpy.types.Object.rif_trigger_explosion = bpy.props.StringProperty(
            default="0")
    if not hasattr(bpy.types.Object, "rif_fragment_sound"):
        bpy.types.Object.rif_fragment_sound = bpy.props.StringProperty(
            default="")


def _strategy_fields(chunk):
    """Return (strategy_type, type_id, mass, integrity) from an AVPSTRAT chunk."""
    payload = chunk.payload()
    integrity = _read_i32(payload, 32) & 0x7FFFFFFF
    return (_read_i32(payload, 8), _read_i32(payload, 20),
            _read_i32(payload, 28), integrity)


@test
def test_plain_object_is_static_and_indestructible():
    """A placed object with no options is written as type 0 with integrity 21.

    Without the chunk the engine takes `add_default_object`, which is furniture with
    mass 5 and two hit points -- so the object could be shot across the room and broken.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    chunk = builder._trigger_strategy(obj)
    assert chunk is not None, "a plain object still produces no strategy"
    strategy_type, type_id, mass, integrity = _strategy_fields(chunk)
    assert strategy_type == 62, strategy_type
    assert type_id == 0, f"type {type_id} is not IOT_Static"
    assert mass == 0, f"mass {mass} would let physics move it"
    assert integrity == 21, f"integrity {integrity} is not above 20 (indestructible)"
    print(f"    type={type_id} mass={mass} integrity={integrity}")


@test
def test_destructible_object_keeps_its_hit_count():
    """Destructible keeps the author's integrity and a normal mass."""
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_destructible = True
    obj.rif_integrity = 3
    chunk = builder._trigger_strategy(obj)
    _strategy_type, type_id, mass, integrity = _strategy_fields(chunk)
    assert type_id == 0, type_id
    assert mass != 0, "a destructible object should keep a mass"
    assert integrity == 3, f"integrity {integrity} lost the author's hit count"
    print(f"    mass={mass} integrity={integrity}")


@test
def test_fragment_sound_chunk_matches_the_engine_layout():
    """FRGSOUND is five ints then a padded name (`fragchnk.cpp:226-254`).

    `chunk_size` is 32 + ((len + 4) & ~3), so the payload is 20 + that much. Retail's own
    numbers are the defaults: 5 m of full volume, silence by 40 m, volume 127, pitch 0.
    """
    fragments = load_package_module("rif.chunks.fragments")
    chunk = fragments.FragmentSoundChunk("litebreak.wav")
    payload = chunk.payload()
    name_length = (len("litebreak.wav") + 4) & ~3
    assert len(payload) == 20 + name_length, len(payload)
    inner, outer, volume, pitch, pad = _read_i32(payload, 0), _read_i32(payload, 4), \
        _read_i32(payload, 8), _read_i32(payload, 12), _read_i32(payload, 16)
    assert (inner, outer, volume, pitch, pad) == (5000, 40000, 127, 0, 0), \
        (inner, outer, volume, pitch, pad)
    assert payload[20:].split(b"\x00")[0] == b"litebreak.wav", payload[20:]
    print(f"    FRGSOUND {len(payload)} B")


@test
def test_object_mass_comes_from_the_field():
    """A destructible object's mass is the artist's number, and 0 keeps it still.

    `SimpleStrategy.mass` becomes `DynPtr->Mass` (`PVISIBLE.C:1167`), so this is what
    decides whether a shot shifts the object. Retail uses 50 for most things and
    1000-2000 for furniture.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_destructible = True

    obj.rif_object_mass = 1500
    _strategy_type, _type_id, mass, _integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert mass == 1500, mass

    obj.rif_object_mass = 0
    _strategy_type, _type_id, mass, _integrity = _strategy_fields(
        builder._trigger_strategy(obj))
    assert mass == 0, "mass 0 should leave a breakable object where it stands"
    print("    1500 g i 0 g zapisane")


@test
def test_a_lamp_breaks_in_one_hit_or_not_at_all():
    """The lamp's two states: integrity 0 (one hit) or 21 (indestructible).

    `add_placed_light` keeps only `integrity & 0xff`, and the loader reads 0 as "die
    immediately" and anything above 20 as indestructible, so a hit count would be a
    setting with no middle ground worth showing.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_placed_light = True

    _strategy_type, type_id, mass, integrity = _strategy_fields(
        builder._placed_light_strategy(obj))
    assert integrity == 0, f"a breakable lamp should break in one hit, got {integrity}"
    assert mass == 50, mass

    obj.rif_light_indestructible = True
    _strategy_type, type_id, mass, integrity = _strategy_fields(
        builder._placed_light_strategy(obj))
    assert integrity == 21, f"indestructible should write 21, got {integrity}"
    print("    jedno trafienie (0) i niezniszczalna (21)")


@test
def test_lamp_can_show_its_off_colour_instead_of_going_dark():
    """Switch a lamp off and it goes dark; SwapColourBright makes it the Off Color.

    `SendRequestToPlacedLight` sets LightBright to zero on a standard off request
    (`bh_light.c:692-707`), and only the flag uses the down colour instead
    (`:956-967`). The Off Color is otherwise only where a fade or a strobe ends.
    """
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_placed_light = True
    obj.rif_light_colour = (1.0, 0.0, 0.0)
    obj.rif_light_off_colour = (0.0, 1.0, 0.0)

    chunk = builder._placed_light_for(obj)
    assert chunk.flags & 0x1, hex(chunk.flags)          # On at Start
    assert not chunk.flags & 0x2, hex(chunk.flags)      # dark, as before
    assert chunk.down_colour == 0x00FF00, hex(chunk.down_colour)

    obj.rif_light_swap_colour = True
    chunk = builder._placed_light_for(obj)
    assert chunk.flags & 0x2, hex(chunk.flags)
    print("    SwapColourBright: off pokazuje Off Color zamiast gasnac")


@test
def test_lever_time_is_written_as_fixed_point_seconds():
    """Five seconds is 327680 in the chunk, not 5000.

    The engine counts `Time` in 65536ths of a second (`bh_binsw.c:682` subtracts
    `NormalFrameTime` from it), and retail's non-zero values are whole seconds. Writing
    milliseconds through unchanged made every delay 65 536 times too short.
    """
    _ensure_surface_properties()
    builder = load_package_module("rif.builder")
    obj = _make_cube()
    obj.rif_placed_switch = True
    obj.rif_switch_mode = "4"
    obj.rif_switch_time = 5.0

    chunk = builder._bin_switch_strategy(obj)
    assert chunk is not None, "a lever needs its strategy"
    assert chunk.time == 327680, f"5.0 s wrote {chunk.time}"

    obj.rif_switch_time = 0.25
    assert builder._bin_switch_strategy(obj).time == 16384
    obj.rif_switch_time = 0.0
    assert builder._bin_switch_strategy(obj).time == 0
    print("    5 s -> 327680, 0.25 s -> 16384, 0 s -> 0")


@test
def test_a_stale_autoexec_lever_is_written_as_time_delay():
    """The lever's list stops at four modes, and an older .blend holding a 5 writes 4.

    The engine maps 5 to 4 and starts the timer at load (`BH_BINSW.C:210-215`), so writing
    4 is the same behaviour without an identifier the panel cannot show. Retail uses
    autoexec only on the invisible Multi and Area switches, where a timer makes sense.
    """
    _ensure_surface_properties()
    payload = bpy.types.Object.bl_rna.properties.get("rif_switch_mode")
    if payload is not None and payload.type == "ENUM":
        used = [item.identifier for item in payload.enum_items]
        assert "5" not in used, f"the lever still offers autoexec: {used}"
        assert used == ["1", "2", "0", "4"], used

    class _Lever:
        """A lever carrying the value a pre-split .blend could hold."""

        rif_placed_switch = True
        rif_switch_mode = "5"
        rif_switch_time = 2.0
        rif_switch_security = 0
        rif_switch_starts_on = False
        rif_switch_off_same = False
        rif_switch_off_none = False
        rif_switch_press_state = False
        rif_switch_extra = 0
        rif_switch_target = None

    builder = load_package_module("rif.builder")
    chunk = builder._bin_switch_strategy(_Lever())
    assert chunk.mode == 4, f"a stale autoexec wrote mode {chunk.mode}"
    assert chunk.time == 131072, chunk.time

    _Lever.rif_switch_mode = "1"
    _Lever.rif_switch_time = 3.0
    chunk = builder._bin_switch_strategy(_Lever())
    assert chunk.mode == 1, chunk.mode
    assert chunk.time == 196608, chunk.time
    print("    dzwignia: 1, 2, 0, 4; stary 5 -> 4")


@test
def test_virtual_switch_rules_are_reported():
    """Starts On in Wait mode can never fire, and a lever that is also a switch is doubled.

    A volume sends only `I_request_on` (`bh_binsw.c:327`) and a switch that starts on
    ignores it (`:547-548`), so the first combination is a dead trigger. The second writes
    strategy 52 on the object and strategy 68 again as a VIOBJECT of its own.
    """
    _ensure_surface_properties()
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    for cls in (placeables.RIF_SwitchTarget, group):
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        dead, doubled = _cubes_at([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
        dead.name = "DeadVolume"
        doubled.name = "DoubledSwitch"
        for obj, kind in ((dead, placeables.KIND_AREA_SWITCH),
                          (doubled, placeables.KIND_MULTI_SWITCH)):
            obj[placeables.PLACEABLE_PROP] = kind
            obj.rif_placeable.kind = kind
        dead.rif_placeable.switch_mode = "1"
        dead.rif_placeable.switch_rest_on = True
        doubled.rif_placed_switch = True

        operators = load_operators()
        problems = operators._virtual_switch_problems(bpy.context, [dead, doubled])
        text = " | ".join(problems)
        assert "starts on while in Wait mode" in text, text
        assert "exported twice" in text, text

        # Turning the rest state off clears the first one.
        dead.rif_placeable.switch_rest_on = False
        rest = operators._virtual_switch_problems(bpy.context, [dead])
        assert not rest, rest
        print("    dwie reguly: Wait + Starts On, oraz dwoja strategia")
    finally:
        del bpy.types.Object.rif_placeable


def _ensure_surface_properties():
    """Give `bpy.types.Material` the surface flags the addon registers."""
    for name in ("rif_material_transparent", "rif_material_two_sided",
                 "rif_material_unlit", "rif_material_invisible"):
        if not hasattr(bpy.types.Material, name):
            setattr(bpy.types.Material, name, bpy.props.BoolProperty(default=False))


@test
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


@test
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


def _ensure_anim_properties():
    """Give `bpy.types.Object` the object-level animation properties."""
    if hasattr(bpy.types.Object, "rif_texanims"):
        return

    class _TestAnimFrame(bpy.types.PropertyGroup):
        """One frame: the name of its own UV layer."""

        uv_layer: bpy.props.StringProperty(default="")

    class _TestAnimTrack(bpy.types.PropertyGroup):
        """One object-level track bound to a material."""

        material: bpy.props.PointerProperty(type=bpy.types.Material)
        base_uv: bpy.props.StringProperty(default="")
        speed_fps: bpy.props.FloatProperty(default=2.0)
        uv_interpolation: bpy.props.BoolProperty(default=False)
        loop: bpy.props.BoolProperty(default=True)
        frames: bpy.props.CollectionProperty(type=_TestAnimFrame)
        preview_frame: bpy.props.IntProperty(default=0)

    bpy.utils.register_class(_TestAnimFrame)
    bpy.utils.register_class(_TestAnimTrack)
    bpy.types.Object.rif_texanims = bpy.props.CollectionProperty(
        type=_TestAnimTrack)


def _copy_uv_layer(obj, name, shift=(0.0, 0.0)):
    """Return a new UV layer holding the active layer plus a (u, v) shift."""
    source = obj.data.uv_layers.active
    values = [0.0] * (2 * len(obj.data.loops))
    source.data.foreach_get("uv", values)
    for index in range(0, len(values), 2):
        values[index] += shift[0]
        values[index + 1] += shift[1]
    layer = obj.data.uv_layers.new(name=name)
    layer.data.foreach_set("uv", values)
    return layer


def _animated_cube(frame_shifts, speed=2.0, uv_interpolation=False, loop=True):
    """Return a cube with an object-level track and one layer per given frame."""
    _ensure_anim_properties()
    _ensure_surface_properties()
    _ensure_trigger_properties()
    obj = _make_cube()
    material = bpy.data.materials.new("Animated")
    material.use_nodes = True
    obj.data.materials.clear()
    obj.data.materials.append(material)
    base = obj.data.uv_layers.active
    track = obj.rif_texanims.add()
    track.material = material
    track.base_uv = base.name
    track.speed_fps = speed
    track.uv_interpolation = uv_interpolation
    track.loop = loop
    for number, shift in enumerate(frame_shifts, start=1):
        layer = _copy_uv_layer(obj, f"RIF_Anim_{number:02d}", shift)
        frame = track.frames.add()
        frame.uv_layer = layer.name
    return obj, material, track


def _anim_records(payload):
    """Parse a TEXTANIM payload into `(poly, num_verts, sequences)` tuples."""
    count = _read_i32(payload, 0)
    at = 4
    records = []
    for _ in range(count):
        poly = _read_i32(payload, at)
        num_seq = _read_i32(payload, at + 8)
        num_verts = _read_i32(payload, at + 12)
        at += 24
        sequences = []
        for _seq in range(num_seq):
            speed = _read_i32(payload, at)
            flags = _read_i32(payload, at + 4)
            num_frames = _read_i32(payload, at + 8)
            at += 20
            textures = [_read_i32(payload, at + 4 * index)
                        for index in range(num_frames)]
            at += 4 * num_frames
            uvs = [_read_i32(payload, at + 4 * index)
                   for index in range(num_frames * 6)]
            at += 24 * num_frames
            sequences.append({"speed": speed, "flags": flags,
                              "num_frames": num_frames,
                              "textures": textures, "uvs": uvs})
        records.append((poly, num_verts, sequences))
    return records


@test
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


@test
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


@test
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


@test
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


@test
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


@test
def test_texture_animation_reports_a_frame_outside_the_texture():
    """A frame outside 0..1 is an error: the sampler would clamp to the edge."""
    obj, _material, track = _animated_cube([(0.0, 0.0)])
    layer = obj.data.uv_layers[track.frames[0].uv_layer]
    layer.data[0].uv = (1.5, 0.2)
    operators = load_operators()
    problems = operators._texture_anim_problems(bpy.context, [obj])
    assert any("outside" in problem for problem in problems), problems
    print(f"    zgloszone: {problems[0][:64]}...")


@test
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


@test
def test_texture_animation_export_keeps_the_base_uv_untouched():
    """Exporting animation reads the Base UV; it never rewrites its values."""
    obj, _material, track = _animated_cube([(0.1, 0.0)])
    base = obj.data.uv_layers[track.base_uv]
    before = [tuple(entry.uv) for entry in base.data]
    build_rif_bytes(
        obj.data, object_name="Cube",
        texture_animations=_builder._texture_animations_for(obj))
    assert [tuple(entry.uv) for entry in base.data] == before


@test
def test_texture_animation_editmode_addframe_and_panel_name():
    """Add Frame must copy through bmesh when the mesh's layer data is empty."""
    import inspect

    placeables = load_package_module("placeables")
    source = inspect.getsource(placeables.RIF_OT_anim_frame_add.execute)
    assert "bmesh.from_edit_mesh" in source
    assert '"EDIT"' in source
    assert placeables.RIF_PT_texture_animation.bl_label == "AvP Texture Animation"
    print("    Edit Mode copy przez bmesh; panel AvP Texture Animation")


def _ensure_link_properties():
    """Give `bpy.types.Object` the Links collection the addon normally registers."""
    if hasattr(bpy.types.Object, "rif_module_links"):
        return

    class _TestModuleLink(bpy.types.PropertyGroup):
        """Stand-in for the addon's link entry, which the panel edits by name."""

        target_name: bpy.props.StringProperty()
        hidden_rows: bpy.props.IntProperty(default=-1, min=-1)

    bpy.utils.register_class(_TestModuleLink)
    bpy.types.Object.rif_module_links = bpy.props.CollectionProperty(
        type=_TestModuleLink)
    bpy.types.Object.rif_links_as_listed = bpy.props.BoolProperty(
        default=False)


def _ensure_module_stub_properties():
    """Register the module properties the cluster filter reads.

    The harness imports the package instead of enabling the addon, so these do not
    exist; a stand-in with the same name and default is enough for the filter.
    """
    if not hasattr(bpy.types.Object, "rif_object_type"):
        bpy.types.Object.rif_object_type = bpy.props.StringProperty(
            default="MODULE")
    if not hasattr(bpy.types.Object, "rif_module_door"):
        bpy.types.Object.rif_module_door = bpy.props.BoolProperty(default=False)
    if not hasattr(bpy.types.Object, "rif_fragments"):
        bpy.types.Object.rif_fragments = bpy.props.BoolProperty(default=False)


@test
def test_ai_cluster_master_is_a_name_and_a_dead_name_is_reported():
    """The master is stored by name, and a name that matches no module is an error.

    A name is what makes the field cheap -- the pointer's dropdown listed every object
    in the .blend and hung the viewport -- and a dead name is what it costs: the loader
    drops such a slave without a word, so the validator has to say it.
    """
    _ensure_module_stub_properties()
    first, second = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    operators = load_operators()

    second.rif_ai_master = first.name
    objs = operators._gather_meshes(bpy.context, False)
    problems = operators._ai_cluster_problems(bpy.context, objs)
    assert not problems, f"a valid cluster reported problems: {problems}"

    second.rif_ai_master = "Module_That_Was_Deleted"
    problems = operators._ai_cluster_problems(bpy.context, objs)
    assert any("Module_That_Was_Deleted" in problem for problem in problems), problems
    print(f"    martwa nazwa zgloszona: {problems[0][:60]}...")


def _ensure_ai_master_property():
    """Give `bpy.types.Object` the cluster field the addon normally registers.

    The tests import the package by path instead of enabling the addon, so none of the
    `rif_*` properties exist. Production code reads them with `getattr` and a default,
    which is why that never mattered; a value has to be set, so the field has to exist.
    It holds the master's NAME, like the Links list.
    """
    if not hasattr(bpy.types.Object, "rif_ai_master"):
        bpy.types.Object.rif_ai_master = bpy.props.StringProperty(default="")


def _waypoint_marker(name, location, size=0.4):
    """Return a mesh object marked as an AvP waypoint marker.

    `_collect_waypoints` reads the box from the mesh and the centre from
    `matrix_world`, so a plain cube with the placeable property is enough.
    """
    placeables = load_package_module("placeables")
    half = size / 2.0
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(
        [(-half, -half, -half), (half, -half, -half), (half, half, -half),
         (-half, half, -half), (-half, -half, half), (half, -half, half),
         (half, half, half), (-half, half, half)],
        [], [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
             (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    obj[placeables.PLACEABLE_PROP] = placeables.KIND_WAYPOINT
    bpy.context.view_layer.update()
    return obj


@test
def test_ai_master_chunk_is_a_flag():
    """The head of a cluster carries a payload-less AIMODMAS.

    `AI_Module_Master_Chunk::size_chunk()` returns 12 -- the header alone
    (`wpchunk.cpp:398-410`) -- so anything in the payload would be a made-up field.
    """
    member, head = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    member.rif_ai_master = head.name
    data = build_rif_level([member, head], "lvl")
    masters = _all_chunk_payloads(data, "AIMODMAS")
    assert len(masters) == 1, masters
    assert masters[0] == b"", f"AIMODMAS payload should be empty: {masters[0]!r}"
    print("    AIMODMAS: 12 B, pusty payload")


@test
def test_ai_slave_names_the_master_index():
    """AIMODSLA holds the master's `index_num`, which is its place in the module list.

    The slave is first here, so an implementation that wrote its own index -- or the
    slave's position -- would write 0 and be caught.
    """
    member, head = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    member.rif_ai_master = head.name
    data = build_rif_level([member, head], "lvl")
    slaves = _all_chunk_payloads(data, "AIMODSLA")
    assert len(slaves) == 1, slaves
    assert len(slaves[0]) == 4, f"AIMODSLA payload is one int: {slaves[0]!r}"
    index = struct.unpack_from("<i", slaves[0], 0)[0]
    # The head was exported second, so its index_num is 1.
    assert index == 1, f"AIMODSLA should name the head at index 1, got {index}"
    print(f"    AIMODSLA nazywa mastera o indeksie {index}")


@test
def test_ai_cluster_drops_entry_points_inside_it():
    """Two modules of one cluster get no entry point between them.

    The loader throws such an entry away (`Projload.cpp:2431`), so writing it would be
    bytes that can never be read. A third module outside the cluster must still be
    linked, or the filter would have been too eager.
    """
    # `outside` sits on the head's other face, so it touches the head and not the
    # member: a side-facing pair would touch neither, and an edge-on one may not
    # count as shared volume at all.
    first, second, outside = _cubes_at(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)])
    _ensure_ai_master_property()
    _ensure_anim_properties()
    _ensure_module_stub_properties()
    _ensure_link_properties()
    second.rif_ai_master = first.name
    data = build_rif_level([first, second, outside], "lvl")
    entries = _adjmdlep_entries(data)
    assert len(entries) == 3, entries
    by_module = {index: [peer for peer, _f, _p in listed]
                 for index, listed in enumerate(entries)}
    # 0 and 1 are one node: neither names the other, and the head still names 2.
    assert 1 not in by_module[0], f"entry point inside the cluster: {by_module}"
    assert 0 not in by_module[1], f"entry point inside the cluster: {by_module}"
    assert 2 in by_module[0], by_module
    print(f"    wpisy: {by_module}")


@test
def test_ai_cluster_merges_waypoints_on_the_master():
    """The waypoints of both members end up in the master's chunk, and only there.

    A slave's own `WAYPOINT` is read and discarded (`Projload.cpp:2410`), which is how
    navigation disappears without a trace. Retail agrees: none of its 1711 slaves
    carries one, and 279 of its 285 masters do.
    """
    first, second = _cubes_at([(0.0, 0.0, 0.0), (1.2, 0.0, 0.0)])
    second.rif_ai_master = first.name
    _waypoint_marker("WP_A", (0.0, 0.0, 0.0))
    _waypoint_marker("WP_B", (1.2, 0.0, 0.0))
    operators = load_operators()
    specs, _orphaned, _rotated = operators._collect_waypoints(
        bpy.context, [first, second])
    assert set(specs) == {0}, f"only the head should own a chunk: {set(specs)}"
    assert len(specs[0]) == 2, f"both waypoints belong to the head: {specs[0]}"
    # The graph is rebuilt over the merged boxes, so both records exist and no link
    # points outside the list.
    for low, high, centre, flags, links in specs[0]:
        assert len(low) == 3 and len(high) == 3 and len(centre) == 3
        assert flags & 0x80000000, "the centre comes from the author"
        for index, _link_flags in links:
            assert 0 <= index < 2, f"link points outside the merged list: {index}"
    print(f"    master ma {len(specs[0])} waypointy, slav nie ma chunka")


@test
def test_ai_cluster_refuses_a_slave_as_master():
    """A chain is reported, because the engine would drop the second link silently."""
    first, second, third = _cubes_at(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
    second.rif_ai_master = first.name
    third.rif_ai_master = second.name     # second is already a slave
    operators = load_operators()
    problems = operators._ai_cluster_problems(bpy.context, [first, second, third])
    assert any("itself a slave" in problem for problem in problems), problems
    print(f"    zgloszono: {problems[0][:60]}...")


def _cubes_at(locations):
    """Create one unit cube per location; return them in order.

    _make_cube clears the scene, so building a multi-object level with it
    destroys each previous cube. Both cubes come from one _make_cubes call,
    then get moved, and the depsgraph is updated so matrix_world reflects the
    new positions.
    """
    objs = _make_cubes(len(locations))
    for obj, location in zip(objs, locations):
        obj.location = location
    bpy.context.view_layer.update()
    return objs


@test
def test_adjmdlep_links_modules_that_share_a_wall():
    """Abutting modules become neighbours, with an entry point on the seam.

    `ADJMDLEP` is the AI graph, separate from visibility. Without it NPCs have
    no path anywhere, which is the second half of why generators produced
    nothing: the chunk used to be written empty.
    """
    # Unit cubes at 0 and 1 m: their boxes meet at x = 0.5 m.
    first, second = _cubes_at([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    data = build_rif_level([first, second], "lvl")
    entries = _adjmdlep_entries(data)
    assert len(entries) == 2, entries
    for index, listed in enumerate(entries):
        peers = [peer for peer, _flags, _point in listed]
        other = 1 - index
        assert other in peers, f"module {index} did not link to {other}: {listed}"
    # The point is a place in the world and must land INSIDE the peer. The loader
    # subtracts the peer's position from it (`Projload.cpp:2604`), so writing it
    # already relative takes that away twice.
    # Two unit cubes centred 1 m apart abut at x = 500 mm, and a point exactly
    # on that plane is in the wall: an NPC sent there walks into masonry and
    # stops, which is what happened before the clamp existed.
    peer, flags, point = entries[0][0]
    assert peer == 1, entries[0]
    assert flags == 0, f"a plain link carries no flags, got {flags}"
    # Arrival is 100 mm inside cube B, whose origin is at (1000, 0, 0) mm. The
    # margin is IntEng's: step 7 of `FUN_00402ae0` puts the coordinate 100 beyond
    # the main module's innermost point on the side the peer lies, and that value
    # is what 95 % of the stock entry points agree with.
    assert point == (600, 0, 0), point  # cube B spans 500..1500 mm in x
    print(f"    przybycie do B: {point} mm (wewnatrz bryly B)")


@test
def test_a_creature_arrives_in_a_module_far_from_its_own_origin():
    """The arrival is right wherever the mesh stands from its object's origin.

    Does what the loader does (`Projload.cpp:2604`: point minus the module's
    place) and what a creature does with the result (plus the place again), for
    a shaft modelled 137 m away from its origin beside an ordinary room.
    """
    for middle, away in (((100.0, 0.0, 0.0), 137.0), ((100.0, 0.0, 0.0), 0.0),
                         ((0.0, 0.0, 0.0), 137.0)):
        room, shaft = _cubes_at([(middle[0] - 1.0, 0.0, 0.0),
                                 (middle[0] - away, 0.0, 0.0)])
        for vertex in shaft.data.vertices:
            vertex.co.x += away
        bpy.context.view_layer.update()
        data = build_rif_level([room, shaft], "lvl")
        places = [struct.unpack_from("<3i", payload, 20)
                  for payload in _all_chunk_payloads(data, "OBJHEAD1")]
        (peer, _flags, point), = _adjmdlep_entries(data)[0]
        loaded = [p - q for p, q in zip(point, places[peer])]
        arrival = [p + q for p, q in zip(loaded, places[peer])]
        # 100 mm past the wall between them, as for any other module.
        wanted = middle[0] * 1000 - 400
        print(f"    module at {middle[0]:.0f} m, mesh {away:.0f} m from its "
              f"origin: arrives at x = {arrival[0]}")
        assert arrival == [wanted, 0, 0], (middle, away, arrival)


@test
def test_a_way_straight_up_is_for_aliens_only():
    """Modules above each other get flag 0x8, modules side by side do not.

    The loader reads it as `alien_only` (`Projload.cpp:2452`). Without it a
    marine or predator is sent up the shaft.
    """
    low, beside, above = _cubes_at(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)])
    entries = _adjmdlep_entries(build_rif_level([low, beside, above], "lvl"))
    flags = {(index, peer): value for index, listed in enumerate(entries)
             for peer, value, _point in listed}
    print(f"    {flags}")
    assert flags[0, 1] == flags[1, 0] == 0, flags
    assert flags[0, 2] == flags[2, 0] == 0x8, flags


@test
def test_adjmdlep_leaves_out_what_is_not_a_module():
    """A pickup in a room is no neighbour: entry points lead to modules only.

    The loader skips an entry that names no module (`Projload.cpp:2425-2427`),
    so such an entry does nothing in the game and has no place in the file.
    """
    # Two rooms that share a wall, and a small box inside the first one, as a
    # mapper places a pickup.
    first, second, pickup = _cubes_at(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 0.0)])
    pickup.scale = (0.2, 0.2, 0.2)
    pickup.rif_object_type = "SIMPLE_OBJECT"
    bpy.context.view_layer.update()
    data = build_rif_level([first, second, pickup], "lvl")
    entries = _adjmdlep_entries(data)
    # The pickup carries no list of its own, and neither room lists it.
    peers = [[peer for peer, _flags, _point in listed] for listed in entries]
    assert peers == [[1], [0]], peers
    # Nor is it drawn from a room when the builder is handed a tree in which
    # it is that room's child: a placed object has no parent in the file.
    data = build_rif_level([first, second, pickup], "lvl",
                           hierarchy={pickup.name: first.name,
                                      second.name: first.name})
    assert _vmdarray_peers(data) == [[1], [0]], _vmdarray_peers(data)


@test
def test_vmdarray_leaves_out_what_is_not_a_module():
    """A Simple Object is never in a module's list of drawn modules.

    Whatever the Link Mode: parented to the module, named in its Links list, or
    the nearest thing it touches. The loader skips an entry that names no
    module (`Projload.cpp:2336-2338`).
    """
    operators = load_operators()
    # "the crate alone": a Links list that names nothing but the crate. The
    # module then links to nothing, and the crate is not its parent either.
    for case in ("OUTLINER", "LIST", "AUTO", "the crate alone"):
        mode = "LIST" if case == "the crate alone" else case
        first, second, crate = _cubes_at(
            [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 0.0)])
        crate.scale = (0.2, 0.2, 0.2)
        crate.rif_object_type = "SIMPLE_OBJECT"
        _ensure_link_properties()
        if case == "OUTLINER":
            second.parent = first
            crate.parent = first
        elif case == "LIST":
            # The crate comes first in the list, the room second.
            for module, names in ((first, (crate.name, second.name)),
                                  (second, (first.name,))):
                for name in names:
                    module.rif_module_links.add().target_name = name
        elif case == "the crate alone":
            first.rif_module_links.add().target_name = crate.name
        bpy.context.view_layer.update()
        objs = operators._gather_meshes(bpy.context, False)
        assert objs == [first, second, crate], [obj.name for obj in objs]
        hierarchy = operators._build_hierarchy(objs, mode)
        if case == "LIST":
            # A module's parent is the first name in its list that is a module.
            assert hierarchy == {first.name: second.name,
                                 second.name: first.name}, hierarchy
        elif case == "the crate alone":
            assert hierarchy is None, hierarchy
        # The links themselves name modules only, which is what the validator
        # reads: a module linked to nothing but a crate is linked to nothing.
        visibility = operators._visibility_links(objs, mode)
        assert crate.name not in visibility, (case, visibility)
        assert not any(crate.name in linked
                       for linked in visibility.values()), (case, visibility)
        data = build_rif_level(
            objs, "lvl", hierarchy=hierarchy, visibility=visibility)
        peers = _vmdarray_peers(data)
        wanted = [[], []] if case == "the crate alone" else [[1], [0]]
        assert peers == wanted, (case, peers)


@test
def test_auto_links_a_module_to_a_module_past_a_crate():
    """Under Auto a crate standing in a room does not take a real room's place.

    Auto gives each module one partner: the nearest thing before it in the
    export's order that it touches. A Simple Object inside the module is nearer
    than the room next door, and with it as the partner the two rooms were not
    linked at all, so neither was drawn from the other.
    """
    operators = load_operators()
    first, second, crate = _cubes_at(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 0.0, 0.0)])
    crate.scale = (0.2, 0.2, 0.2)
    crate.rif_object_type = "SIMPLE_OBJECT"
    # The export goes by name: the crate comes before the room it stands in.
    first.name, crate.name, second.name = "A", "Acrate", "B"
    bpy.context.view_layer.update()
    objs = operators._gather_meshes(bpy.context, False)
    assert objs == [first, crate, second], [obj.name for obj in objs]
    data = build_rif_level(
        objs, "lvl",
        hierarchy=operators._build_hierarchy(objs, "AUTO"),
        visibility=operators._visibility_links(objs, "AUTO"))
    # The two modules are objects 0 and 2, and each draws the other.
    assert _vmdarray_peers(data) == [[2], [0]], _vmdarray_peers(data)


@test
def test_entry_point_lands_inside_the_peer():
    """The algorithm puts the point a margin inside the module being entered.

    A port of IntEng's `FUN_00402ae0`, validated against the stock levels: flags
    agree on 99 to 100 % of their entry points and the point itself on 95 to 97 %
    of the levels that carry no AI groups.
    """
    from rif.entry_points import EntryModule, compute_entry_point

    # Two 1 m cubes centred on x = 0 and x = 2000 mm, so they do NOT touch: the
    # gap has to be reported rather than turned into a link.
    left = EntryModule(place=(0, 0, 0), min_extent=(-500, -500, -500),
                       max_extent=(500, 500, 500))
    right = EntryModule(place=(2000, 0, 0), min_extent=(-500, -500, -500),
                        max_extent=(500, 500, 500))
    apart = compute_entry_point(left, right, floor_below=0.0)
    assert apart.warned_no_touch, "a 1000 mm gap is not a passage"

    # Abutting: they share the plane at x = 500 mm.
    near = EntryModule(place=(1000, 0, 0), min_extent=(-500, -500, -500),
                       max_extent=(500, 500, 500))
    touching = compute_entry_point(left, near, floor_below=0.0)
    assert not touching.warned_no_touch, "the cubes abut, so they touch"
    assert touching.axis == 0, f"the way through is x, got {touching.axis}"
    assert touching.point == (600, 0, 0), touching.point
    assert not touching.failed_to_place, "the point must land in the peer"

    # A point already marked as set by hand is left alone.
    kept = compute_entry_point(left, near, flags_in=0x1, point_in=(7, 8, 9),
                               floor_below=0.0)
    assert kept.point == (7, 8, 9), kept.point
    assert kept.flags & 0x1, "the flag survives"


@test
def test_adjmdlep_ignores_geometry_that_only_grazes():
    """Edge and corner contacts are not passages.

    Two modules that touch along a line share no walkable opening, and linking
    them would let an NPC path through a wall.
    """
    # Offset diagonally: the boxes then meet along one axis only.
    first, corner = _cubes_at([(0.0, 0.0, 0.0), (1.0, 1.0, 0.0)])
    data = build_rif_level([first, corner], "lvl")
    for index, listed in enumerate(_adjmdlep_entries(data)):
        assert not listed, (
            f"module {index} linked across a corner contact: {listed}")

    # A module far away must not link either.
    near, far = _cubes_at([(0.0, 0.0, 0.0), (20.0, 0.0, 0.0)])
    data = build_rif_level([near, far], "lvl")
    for entries in _adjmdlep_entries(data):
        assert not entries, entries


@test
def test_vmdarray_follows_the_outliner_hierarchy():
    """Parenting in the Outliner is the visibility graph.

    A module sees its parent and its children, and never itself.
    """
    objs = _make_cubes(3)
    data = build_rif_level(objs, "lvl", hierarchy={"Cube0": "Cube1",
                                                   "Cube2": "Cube1"})
    peers = _vmdarray_peers(data)
    assert len(peers) == 3, peers
    assert sorted(peers[0]) == [1], f"Cube0: {peers[0]}"
    assert sorted(peers[1]) == [0, 2], f"Cube1: {peers[1]}"
    assert sorted(peers[2]) == [1], f"Cube2: {peers[2]}"
    print(f"    hierarchia -> widocznosc: {peers}")


@test
def test_module_never_lists_itself():
    """No module may list itself, which is what every retail module does.

    Across all 63 retail levels and 12,805 modules, not one lists itself. Our
    exporter used to put self first, and a module marked visible that way never
    receives a map, so it silently stops drawing. The engine marks the player's
    module on its own (MODULE.C:132).
    """
    objs = _make_cubes(3)
    data = build_rif_level(objs, "lvl", hierarchy={"Cube0": "Cube1",
                                                   "Cube2": "Cube1"})
    for index, listed in enumerate(_vmdarray_peers(data)):
        assert index not in listed, (
            f"module {index} lists itself: {listed}")


@test
def test_unlinked_module_lists_nothing():
    """A module outside the tree sees nothing and renders only from inside.

    That is how a generator space stays out of sight, and it matches retail:
    the list holds other visible modules, never the module's own index.
    """
    objs = _make_cubes(3)
    data = build_rif_level(objs, "lvl", hierarchy={"Cube0": "Cube1"})
    peers = _vmdarray_peers(data)
    assert peers[2] == [], f"an unlinked module lists nothing: {peers[2]}"
    for index in (0, 1):
        assert 2 not in peers[index], (
            f"module {index} must not list the unlinked module: {peers[index]}")
    print(f"    modul niepodpiety nie wymienia nikogo: {peers}")


@test
def test_no_hierarchy_leaves_every_module_with_no_list():
    """Without parenting no module names any other, so each draws alone.

    Exporting warns about it, because a level that used to draw in full would
    silently turn into single-room rendering.
    """
    objs = _make_cubes(3)
    data = build_rif_level(objs, "lvl")
    for index, listed in enumerate(_vmdarray_peers(data)):
        assert listed == [], (index, listed)


def _module_world_boxes(data):
    """Return [(origin, (min), (max))] per module, in world RIF mm.

    Origin comes from OBJHEAD1, bounds from SHPHEAD1, paired through
    shape_id_no. Used to prove that a change of representation leaves the
    module exactly where it was.
    """
    shapes = {}
    for payload in _all_chunk_payloads(data, "SHPHEAD1"):
        file_id = struct.unpack_from("<i", payload, 20)[0]
        bounds = struct.unpack_from("<6i", payload, 36)
        shapes[file_id] = ((bounds[1], bounds[3], bounds[5]),
                           (bounds[0], bounds[2], bounds[4]))
    out = []
    for payload in _all_chunk_payloads(data, "OBJHEAD1"):
        origin = struct.unpack_from("<3i", payload, 20)
        shape_id = struct.unpack_from("<i", payload, 56)[0]
        low, high = shapes[shape_id]
        out.append((origin,
                    tuple(origin[a] + low[a] for a in range(3)),
                    tuple(origin[a] + high[a] for a in range(3))))
    return out


@test
def test_parenting_does_not_move_modules():
    """The Outliner tree links visibility; it must not relocate geometry.

    Parenting changes an object's matrix_local, which is relative to its
    parent. Writing that as the module's world position puts the module
    somewhere else entirely, which is how Origin to Geometry on a parented
    object produced overlapping modules. Positions must come from
    matrix_world, so the exported boxes are identical with and without the
    tree.
    """
    objs = _make_cubes(3)
    positions = [(0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (4.0, 0.0, 0.0)]
    for obj, location in zip(objs, positions):
        obj.location = location
    bpy.context.view_layer.update()

    flat = _module_world_boxes(build_rif_level(objs, "lvl"))
    linked = _module_world_boxes(build_rif_level(
        objs, "lvl", hierarchy={"Cube0": "Cube1", "Cube2": "Cube1"}))
    assert flat == linked, (
        f"parenting moved geometry:\n  bez drzewa: {flat}\n  z drzewem : {linked}")


@test
def test_parented_module_export_keeps_its_world_position():
    """A child object is placed by its world transform, not its local one.

    The parent sits away from the origin, so a module that used the local
    transform would land next to its parent instead of where it belongs.
    """
    parent, child = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0)])
    child.parent = parent
    bpy.context.view_layer.update()

    boxes = _module_world_boxes(build_rif_level([parent, child], "lvl"))
    # Cubes are 1 m across, so the child spans 3500..4500 mm in x.
    child_low = boxes[1][1]
    assert child_low[0] == 3500, (
        f"child must stay at its world position, got {child_low}")
    print(f"    dziecko na {boxes[1][0]} (swiat), nie przy rodzicielu")


@test
def test_offcentre_mesh_is_recentred_into_the_retail_frame():
    """Geometry is stored around the origin, with the position in location.

    Retail always keeps shape vertices LOCAL and carries the module position in
    object_data.location. World-space vertices with a zero location make the
    engine read m_world as the world origin for every module, which is what
    stops a module drawing. The world box must not move.
    """
    first, second = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0)])
    # Move the MESH, not the object: vertices end up far from the origin while
    # matrix_world stays put, exactly like a world-space mesh.
    first.data.transform(Matrix.Translation(Vector((16.0, 0.0, 0.0))))
    bpy.context.view_layer.update()

    origin, low, high = _module_world_boxes(
        build_rif_level([first, second], "lvl"))[0]
    assert origin[0] == 16000, f"location must carry the position: {origin}"
    assert origin[0] - low[0] == high[0] - origin[0], (
        f"local bounds must straddle zero: {(low, high)}")
    local_low = tuple(low[a] - origin[a] for a in range(3))
    local_high = tuple(high[a] - origin[a] for a in range(3))
    assert local_low == (-500, -500, -500), local_low
    assert local_high == (500, 500, 500), local_high
    print(f"    lokalne {local_low}..{local_high}  location={origin}")


@test
def test_recentring_survives_parenting():
    """Recentring, world positions and the Outliner tree must all hold at once.

    The three interact: parenting changes matrix_local, recentring changes
    location, and only matrix_world keeps geometry where the artist put it.
    """
    trio = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (9.0, 0.0, 0.0)])
    parent, child = trio[0], trio[1]
    child.data.transform(Matrix.Translation(Vector((2.0, 0.0, 0.0))))
    child.parent = parent
    bpy.context.view_layer.update()

    flat = _module_world_boxes(build_rif_level(trio, "lvl"))
    linked = _module_world_boxes(build_rif_level(
        trio, "lvl", hierarchy={"Cube0": "Cube1"}))
    assert flat == linked, f"parenting moved geometry: {flat} vs {linked}"
    # The child sits at 4 m and its mesh is shifted a further 2 m.
    assert flat[1][0][0] == 6000, flat[1]
    assert flat[1][1][0] == 5500, flat[1]


@test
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


@test
def test_validator_reports_a_single_module_level():
    """One module matters only when something has to spawn in it.

    The engine will not create an NPC while the generator's module is visible,
    and with a single module everything is always visible -- so the caveat is
    real, but only when the scene holds a generator. A lone module is otherwise
    a level the engine loads and draws, so warning on it said "this is wrong"
    about a block-out that is merely unfinished.
    """
    operators = load_operators()
    _make_cube("Only")

    problems = operators._module_layout_problems(
        bpy.context, list(bpy.context.scene.objects), None)
    assert not problems, f"a lone module with no generator: {problems}"
    print("    sam modul, bez generatora: brak ostrzezen")


@test
def test_validator_reports_single_module_with_a_generator():
    """The spawn caveat appears once a generator exists to be blocked."""
    operators = load_operators()
    _make_cube("Only")
    # The marker is what `_has_generators` looks for; setting it directly keeps
    # the test about the validator rather than about a menu entry's name.
    placeables = load_package_module("placeables")
    bpy.data.objects["Only"][placeables.PLACEABLE_PROP] = placeables.KIND_NPC

    problems = operators._module_layout_problems(
        bpy.context, list(bpy.context.scene.objects), None)
    assert problems, "a one-module level with a generator must be reported"
    assert "one module" in problems[0].lower(), problems[0]
    print(f"    walidator: {problems[0][:90]}")


# ------------------------------------------------------------------ runner

def _suspend_viewport_shading():
    """Switch viewports to a shading mode that keeps no render batches.

    Returns a list of (space, previous_type) to hand back to
    `_restore_viewport_shading`.

    The suite creates and deletes hundreds of objects in a few seconds. In
    RENDERED or MATERIAL shading each one builds GPU render batches, and tearing
    those down while the viewport draws crashes Blender inside
    `DRW_cache_free_old_batches` / `DEG_iterator_objects_next` with no Python
    frame in the report. WIREFRAME keeps no such cache, so the churn becomes
    harmless. Blender in background mode has no viewports and this is a no-op.
    """
    saved = []
    try:
        windows = bpy.context.window_manager.windows
    except AttributeError:
        return saved
    for window in windows:
        for area in getattr(window.screen, "areas", []):
            if area.type != "VIEW_3D":
                continue
            for space in area.spaces:
                if getattr(space, "type", None) != "VIEW_3D":
                    continue
                try:
                    previous = space.shading.type
                    space.shading.type = "WIREFRAME"
                    saved.append((space, previous))
                except (AttributeError, TypeError):
                    continue
    return saved


def _restore_viewport_shading(saved):
    """Put each viewport's original shading mode back."""
    for space, previous in saved:
        try:
            space.shading.type = previous
        except (AttributeError, ReferenceError, TypeError):
            pass


# ---------------------------------------------- pickups: fragments and sound

def _ensure_fragment_sound_property():
    """Give `bpy.types.Object` the fields the importer fills in.

    The addon registers `rif_fragment_sound` as an enum and
    `rif_fragment_sound_wav` as the plain string beside it; the tests import the
    package by path, so a stand-in of each is registered here. The string stand-in
    is enough for both, because the builder only ever reads them as text.
    """
    if not hasattr(bpy.types.Object, "rif_fragment_sound"):
        bpy.types.Object.rif_fragment_sound = bpy.props.StringProperty(default="")
    if not hasattr(bpy.types.Object, "rif_fragment_sound_wav"):
        bpy.types.Object.rif_fragment_sound_wav = bpy.props.StringProperty(
            default="")
    if not hasattr(bpy.types.Object, "rif_fragment_copies"):
        bpy.types.Object.rif_fragment_copies = bpy.props.IntProperty(default=1)


def _shape_rifs_folder():
    """Return the installed shape_rifs folder, or None when the game is absent."""
    import os

    root = os.environ.get("RIF_EXPORTER_ROOT") or os.getcwd()
    folder = os.path.join(root, "game", "Aliens versus Predator Classic",
                          "shape_rifs")
    return folder if os.path.isdir(folder) else None


@test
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


@test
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


@test
def test_fragment_sound_prefers_the_name_the_model_carried():
    """The imported wav wins over the list, which may not even offer that name.

    The list is built from the scene's Sound Directory, so a retail wav can be
    missing from it; an enum cannot hold an identifier it was never given, which
    is why the model's own name travels in a plain string.
    """
    _ensure_module_stub_properties()
    _ensure_fragment_sound_property()
    builder = load_package_module("rif.builder")
    parent = _cubes_at([(0.0, 0.0, 0.0)])[0]
    parent.rif_fragment_sound = "__none__"
    parent.rif_fragment_sound_wav = "WeaponDestruct_01.wav"
    chunk = builder._fragment_sound_for(parent)
    assert chunk is not None, "the carried wav was dropped"
    assert b"WeaponDestruct_01.wav" in chunk.payload(), chunk.payload()
    print("    nazwa z pliku wygrywa z lista")


@test
def test_fragment_sound_falls_back_to_the_chosen_one():
    """With no name from the model, the sound the author picked is written.

    A plain stand-in is used rather than a Blender object: the enum registered by
    the add-on only offers what the game's own library contains, and the builder
    reads the field with `getattr` either way.
    """
    builder = load_package_module("rif.builder")

    class Stand_in:
        pass

    parent = Stand_in()
    parent.rif_fragment_sound = "MedpackDestruct.wav"
    parent.rif_fragment_sound_wav = ""
    chunk = builder._fragment_sound_for(parent)
    assert chunk is not None, "the chosen sound was dropped"
    assert b"MedpackDestruct.wav" in chunk.payload(), chunk.payload()
    parent.rif_fragment_sound = "__none__"
    assert builder._fragment_sound_for(parent) is None, "an empty choice wrote a sound"


@test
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


@test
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


# --------------------------------------------------- texture library images

def _write_png(path, colour):
    """Write a 1x1 PNG at `path` with the given RGBA bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    image = bpy.data.images.new(path.stem + "_src", width=1, height=1, alpha=True)
    image.pixels = [value / 255.0 for value in colour]
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()
    bpy.data.images.remove(image)


def _image_filepath(material):
    """Return the resolved file a material's image node points at, or ''."""
    node = next((entry for entry in material.node_tree.nodes
                 if entry.type == "TEX_IMAGE"), None)
    image = node.image if node is not None else None
    if image is None or not image.filepath:
        return ""
    return str(Path(bpy.path.abspath(image.filepath)).resolve())


@test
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


@test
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


@test
def test_add_menu_shows_the_game_folder_instead_of_launching_it():
    """The AvP menu ends with a folder shortcut, not a game launcher.

    Opening the folder is what an author needs after an export: the level file
    and its textures are inspected there, and it works when the game itself is
    not installed. The launcher needed the executable and could only ever do
    one thing with it.
    """
    import inspect as inspect_module

    operators = load_operators()
    assert hasattr(operators, "RIF_OT_show_directory"), \
        "the Show Directory operator is missing"
    assert not hasattr(operators, "RIF_OT_launch_game"), \
        "the game launcher is still defined"
    operator = operators.RIF_OT_show_directory
    assert operator.bl_idname == "object.rif_show_directory", operator.bl_idname
    assert operator.bl_label == "Show Directory", operator.bl_label

    source = inspect_module.getsource(operators.RIF_MT_add_avp.draw)
    assert "RIF_OT_show_directory.bl_idname" in source, source
    assert 'icon="FILE_FOLDER"' in source, source
    assert "rif_launch_game" not in source, source
    print("    menu pokazuje Show Directory, launcher usuniety")


@test
def test_every_ui_text_has_a_catalogue_entry():
    """Every label, tooltip and message the add-on draws is in strings.json.

    The catalogue is keyed by the English text, so a string that is not a key
    cannot be translated -- it just stays English and never shows up in the
    translator's list. `i18n.iter_source_strings` defines what counts as a UI
    string; this test fails the moment a new label slips past, which is the only
    way the file stays honest without someone remembering to re-run the tool.
    """
    import importlib.util as importlib_util

    package_dir = Path(__file__).resolve().parent.parent
    spec = importlib_util.spec_from_file_location(
        "rif_i18n", package_dir / "i18n.py")
    i18n = importlib_util.module_from_spec(spec)
    spec.loader.exec_module(i18n)

    drawn = set(i18n.iter_source_strings(package_dir))
    catalogue = i18n.catalogue_keys()
    missing = sorted(drawn - catalogue)
    assert not missing, (
        f"{len(missing)} UI string(s) are not in strings.json; run "
        f"avp_rif_exporter/tools/sync_strings.py:\n    "
        + "\n    ".join(text[:80] for text in missing[:8]))
    print(f"    {len(drawn)} tekstow UI, wszystkie w katalogu "
          f"({len(catalogue)} kluczy)")


# ------------------------------------------------------- track quaternions

def _ensure_track_properties():
    """Give `bpy.types.Object` the track fields the builder reads."""
    import bpy as _bpy

    defaults = {
        "rif_track_enabled": _bpy.props.BoolProperty(default=False),
        "rif_track_loop": _bpy.props.BoolProperty(default=False),
        "rif_track_playing_at_start": _bpy.props.BoolProperty(default=False),
        "rif_track_loop_back_forth": _bpy.props.BoolProperty(default=False),
        "rif_track_smoothing": _bpy.props.BoolProperty(default=False),
        "rif_track_seconds": _bpy.props.FloatProperty(default=1.0),
        "rif_track_object_offset": _bpy.props.FloatVectorProperty(size=3),
        "rif_track_end": _bpy.props.PointerProperty(type=_bpy.types.Object),
        "rif_module_fan": _bpy.props.BoolProperty(default=False),
        "rif_track_sections": _bpy.props.IntProperty(default=3),
        "rif_track_turn_degrees": _bpy.props.FloatProperty(default=120.0),
        "rif_fan_strength": _bpy.props.FloatProperty(default=1.0),
        "rif_fan_speed_seconds": _bpy.props.FloatProperty(default=10.0),
        "rif_fan_slow_seconds": _bpy.props.FloatProperty(default=10.0),
    }
    for name, prop in defaults.items():
        if not hasattr(_bpy.types.Object, name):
            setattr(_bpy.types.Object, name, prop)


def _fan_wind_direction(start, end):
    """Port of `GetFanWindDirection` (Objsetup.cpp:1120-1153) on runtime quats.

    `start` and `end` are `(x, y, z, w)` file quats; the conversion the loader
    does (negate x, y and z) is applied here, so the result is the world vector
    `Dynamics.c` pushes objects along.
    """
    import math

    def mul(a, b):
        return int(a * b / 65536)

    def trunc_div(a, b):
        quotient = abs(a) // abs(b)
        return quotient if (a >= 0) == (b >= 0) else -quotient

    def runtime(quat):
        x, y, z, w = quat
        return (int(-x * 65536), int(-y * 65536), int(-z * 65536),
                int(w * 65536))

    x1, y1, z1, w1 = runtime(start)
    x2, y2, z2, w2 = runtime(end)
    t1 = mul(z1 - y1, y2 - z2)
    t2 = mul(-w1 + x1, w2 + x2)
    t3 = mul(-w1 - x1, y2 + z2)
    t4 = mul(z1 + y1, w2 - x2)
    t5 = mul(z1 - x1, x2 - y2)
    t6 = mul(z1 + x1, x2 + y2)
    t7 = mul(-w1 + y1, w2 - z2)
    t8 = mul(-w1 - y1, w2 + z2)
    s = t6 + t7 + t8
    t = trunc_div(t5 + s, 2)
    vx, vy, vz = t2 + t - s, t3 + t - t8, t4 + t - t7
    if t1 + t - t6 > 0:
        vx, vy, vz = -vx, -vy, -vz
    length = math.sqrt(vx * vx + vy * vy + vz * vz)
    assert length > 1e-9, "zero-length wind direction"
    return (round(vx / length, 3), round(vy / length, 3), round(vz / length, 3))


@test
def test_track_quaternions_are_floats_and_the_fan_blows_along_plus_y():
    """A fan's track stores float quats and its wind follows the axle.

    `ChunkQuat` is four floats and the loader copies it raw, so the old 16.16
    ints read as denormal noise and every track lost its orientation. The wind
    is the axis of the rotation between two sections, taken as a world vector;
    with a step about the axle it lands on the fan's local +Y, which Blender
    calls forward.
    """
    _ensure_track_properties()
    _ensure_module_stub_properties()
    builder = load_package_module("rif.builder")
    fan = _cubes_at([(0.0, 0.0, 0.0)])[0]
    fan.rif_module_fan = True
    fan.rif_track_enabled = True
    fan.rif_track_sections = 3
    fan.rif_track_turn_degrees = 120.0

    chunk = builder._track_for(fan)
    payload = chunk.payload()
    count = struct.unpack_from("<i", payload, 0)[0]
    assert count == 3, count
    flags = struct.unpack_from("<i", payload, 4 + 76 * count)[0]
    assert flags & 0x80000000, hex(flags & 0xFFFFFFFF)   # quats already sorted
    assert flags & 0x3 == 0x3, hex(flags & 0xFFFFFFFF)    # loop + play at start

    for index in range(count):
        base = 4 + 76 * index
        start = struct.unpack_from("<4f", payload, base)
        end = struct.unpack_from("<4f", payload, base + 16)
        assert abs(sum(v * v for v in start) - 1.0) < 1e-4, start
        assert abs(sum(v * v for v in end) - 1.0) < 1e-4, end
        direction = _fan_wind_direction(start, end)
        assert direction == (0.0, 0.0, 1.0), direction

    # Turning the object has to turn the wind with it: that is what "local +Y"
    # means, and retail does it (`Genshd1 fan01` blows along its own axle).
    fan.rotation_euler = (0.0, 0.0, 1.5707963267948966)
    bpy.context.view_layer.update()
    turned = builder._track_for(fan).payload()
    start = struct.unpack_from("<4f", turned, 4)
    end = struct.unpack_from("<4f", turned, 4 + 16)
    turned_direction = _fan_wind_direction(start, end)
    assert turned_direction != (0.0, 0.0, 1.0), \
        "the wind ignored the object's rotation"
    # A quarter turn about Blender's Z (RIF Y) puts the axle on the X line. The
    # engine reads the axis of the turn with its own fixed-point arithmetic and
    # can land on either sign of it, so only the line is asserted here.
    assert abs(turned_direction[0]) > 0.99, turned_direction
    print("    floaty, 3 sekcje, wiatr +Z; po obrocie o 90 st. wiatr (1,0,0)")


@test
def test_track_end_point_rotation_sets_the_final_orientation():
    """A turned End Point aims the track: the object arrives in that rotation.

    The marker used to be read for its position only, so an author who rotated
    it saw nothing happen. For a fan the turn is split over its sections, which
    is how a fan is aimed by eye; for everything else the section simply ends in
    the marker's orientation.
    """
    import math

    _ensure_track_properties()
    _ensure_module_stub_properties()
    builder = load_package_module("rif.builder")
    fan, marker, lift = _cubes_at([(0.0, 0.0, 0.0), (3.0, 0.0, 0.0),
                                   (-3.0, 0.0, 0.0)])
    marker.rotation_euler = (0.0, 0.0, math.radians(180.0))
    bpy.context.view_layer.update()

    fan.rif_module_fan = True
    fan.rif_track_enabled = True
    fan.rif_track_sections = 3
    fan.rif_track_end = marker

    track = load_package_module("rif.chunks.track")
    expected = track.conjugate(track.quaternion_payload(marker.matrix_world))
    payload = builder._track_for(fan).payload()
    count = struct.unpack_from("<i", payload, 0)[0]
    assert count == 3, count
    last = struct.unpack_from("<4f", payload, 4 + 76 * (count - 1) + 16)
    # The last section ends where the marker points.
    difference = max(abs(a - b) for a, b in zip(last, expected))
    assert difference < 1e-3, (last, expected)

    # A lift has no spin: its single section just ends turned.
    lift.rif_track_enabled = True
    lift.rif_track_end = marker
    lift_payload = builder._track_for(lift).payload()
    lift_end = struct.unpack_from("<4f", lift_payload, 4 + 16)
    difference = max(abs(a - b) for a, b in zip(lift_end, expected))
    assert difference < 1e-3, (lift_end, expected)
    print("    koniec trasy ustawia orientacje, fan dzieli obrot na sekcje")


@test
def test_turning_a_fan_on_gives_it_the_track_it_requires():
    """A fan cannot exist without a track, so enabling one enables the other.

    `add_fan` asserts on a missing track (`Objsetup.cpp:1159`), which makes a
    fan without one a level that will not load. The panel used to hide the
    blades fields behind that same switch, so the one control a fan needs was
    invisible until the author found it.
    """
    placeables = load_package_module("placeables")

    class Stand_in:
        pass

    fan = Stand_in()
    fan.rif_module_fan = True
    fan.rif_track_enabled = False
    placeables._fan_enables_its_track(fan, None)
    assert fan.rif_track_enabled is True

    tracking = Stand_in()
    tracking.rif_module_fan = True
    tracking.rif_track_enabled = True
    placeables._fan_enables_its_track(tracking, None)
    assert tracking.rif_track_enabled is True

    plain = Stand_in()
    plain.rif_module_fan = False
    plain.rif_track_enabled = False
    placeables._fan_enables_its_track(plain, None)
    assert plain.rif_track_enabled is False
    print("    Fan wlacza track, zwykly obiekt nie")


@test
def test_end_point_is_not_reported_as_an_unexported_object():
    """A track's End Point is a marker, so it must not count as a skipped kind.

    It is read by the moving object's track (`rif_track_end`) and never becomes a
    chunk of its own. Missing from the "handled elsewhere" list, it made every
    level with a track warn about an object that was working exactly as intended.
    """
    import inspect as inspect_module

    operators = load_operators()
    source = inspect_module.getsource(operators._collect_spawns)
    assert "placeables.KIND_TRACK_END" in source, \
        "the End Point is not in the handled-elsewhere list"
    # It has to sit in that tuple, near the other handled kinds, and not in some
    # unrelated branch of the same function.
    marker = source.find("KIND_PARTICLE_GENERATOR")
    window = source[max(0, marker - 900):marker + 200]
    assert "KIND_TRACK_END" in window, window[-300:]
    print("    End Point nie jest zglaszany jako niewyeksportowany")


@test
def test_a_negative_fan_strength_draws_things_in():
    """The strength keeps its sign: negative is the same push the other way.

    The loader keeps the magnitude and flips the wind direction when the
    strength is negative (`Objsetup.cpp:1196-1203`), so suction is a signed
    number and not a second field -- 37 of retail's 95 fans are written that way,
    and 16 more have zero strength and only spin.
    """
    _ensure_track_properties()
    builder = load_package_module("rif.builder")
    fan = _cubes_at([(0.0, 0.0, 0.0)])[0]
    fan.rif_module_fan = True

    fan.rif_fan_strength = -0.5
    drawn = struct.unpack_from(
        "<i", builder._build_fan_strategy_chunk(fan).payload(), 28)[0]
    assert drawn == -50, drawn

    fan.rif_fan_strength = 0.5
    blown = struct.unpack_from(
        "<i", builder._build_fan_strategy_chunk(fan).payload(), 28)[0]
    assert blown == 50, blown

    fan.rif_fan_strength = 0.0
    still = struct.unpack_from(
        "<i", builder._build_fan_strategy_chunk(fan).payload(), 28)[0]
    assert still == 0, still
    print("    -0.5 -> -50, 0.5 -> 50, 0 -> 0")


@test
def test_pargenda_puts_the_inactive_flag_right_after_type():
    """The engine reads PARGENDA flags right after type, not after the two spares.

    `AVP_Particle_Generator_Data_Chunk`'s loader reads type, flags, the four shorts,
    the two spares (`AVPCHUNK.CPP:827-844`); the header struct lists the shorts first.
    The writer followed the struct, so `time` and `probability` landed where the engine
    reads `flags`: a silent pair (0, 0) read as active, and the Bugout Fan emitters
    fired from level load instead of waiting for the switch.
    """
    particle = load_package_module("rif.chunks.particle")
    trigger = load_package_module("rif.chunks.trigger")

    off = particle.ParticleGenerator(
        name="Sparks.Fan.001", position=(1000, 2000, 3000),
        particle_type=particle.PARGEN_TYPE_SPARK, frequency_seconds=2.0,
        probability=80, quantity=0, speed_metres=0.0, active=False)
    payload = off.chunk().data.payload()
    ptype, flags = struct.unpack_from("<2i", payload, 0)
    time_t, prob, speed, qty = struct.unpack_from("<4H", payload, 8)
    spare1, spare2 = struct.unpack_from("<2i", payload, 16)
    assert ptype == particle.PARGEN_TYPE_SPARK, ptype
    assert flags == particle.PARGEN_FLAG_INACTIVE, flags
    assert (time_t, prob, speed, qty) == (20, 80, 0, 0), (time_t, prob, speed, qty)
    assert (spare1, spare2) == (0, 0), (spare1, spare2)
    assert payload[24:32] == trigger.virtual_object_id("Sparks.Fan.001")
    assert payload[68:].split(b"\x00")[0] == b"Sparks.Fan.001"

    on = particle.ParticleGenerator(
        name="Steam.Fan.001", position=(0, 0, 0),
        particle_type=particle.PARGEN_TYPE_STEAM, quantity=50,
        speed_metres=4.0, active=True)
    payload = on.chunk().data.payload()
    ptype, flags = struct.unpack_from("<2i", payload, 0)
    time_t, prob, speed, qty = struct.unpack_from("<4H", payload, 8)
    assert (ptype, flags) == (particle.PARGEN_TYPE_STEAM, 0), (ptype, flags)
    assert (time_t, prob, speed, qty) == (0, 0, 400, 50), (time_t, prob, speed, qty)
    print("    PARGENDA: typ, flags, czas, szansa, szybkosc, ilosc")


@test
def test_particle_presets_carry_the_retail_sound():
    """Each emitter type ships with the sound combination retail uses most.

    Sparks are a one-shot crackle at 5/15 m, steam a loop with no pitch shift,
    smoke the same loop pitched down to 63 and -640, fire a low roar out to
    30 m. The applier itself is exercised by the preset operators, which need
    the game's sound directory -- this pins the table they read.
    """
    placeables = load_package_module("placeables")
    expected = {
        "0": ("sparks.wav", 5.0, 15.0, 127, 0, False),
        "1": ("edsteam.wav", 5.555, 16.666, 127, 0, True),
        "2": ("edsteam.wav", 5.0, 20.0, 63, -640, True),
        "3": ("fireroar.wav", 5.0, 30.0, 127, 0, True),
    }
    for kind, values in expected.items():
        entry = placeables.PARGEN_DEFAULTS[kind]
        found = (entry["sound"], entry["inner"], entry["outer"],
                 entry["volume"], entry["pitch"], entry["loop"])
        assert found == values, (kind, found)
    print("    4 presety: sparks/edsteam/edsteam/fireroar z wartosciami retail")

    """INDSOUND has held `max_volume` and `pitch` all along; the panel did not.

    `Indexed_Sound_Chunk::fill_data_block` (`SNDCHUNK.CPP:288-300`) writes the
    index, the padded name, then inner, outer, volume, pitch, flags and the
    extra array, and the engine copies both values into its sound table
    (`Projload.cpp:501-502`). Retail tunes emitter sounds per emitter, which is
    why the two fields belong in the panel.
    """
    particle = load_package_module("rif.chunks.particle")
    emitter = particle.ParticleGenerator(
        name="Steam", position=(0, 0, 0), sound_name="steamrelease01.wav",
        sound_inner_mm=1250, sound_outer_mm=18750, sound_volume=50,
        sound_pitch=384, sound_loop=True)

    chunk = emitter.chunk()
    assert chunk.sound is not None, "the emitter lost its sound"
    payload = chunk.sound.payload()
    index = struct.unpack_from("<i", payload, 0)[0]
    name = payload[4:].split(b"\x00")[0].decode("latin-1")
    position = 4 + ((len(name) + 4) & ~3)
    inner, outer, volume, pitch, flags = struct.unpack_from(
        "<5i", payload, position)
    assert index == 0, index
    assert name == "steamrelease01.wav", name
    assert (inner, outer) == (1250, 18750), (inner, outer)
    assert volume == 50, volume
    assert pitch == 384, pitch
    assert flags & 1, "the loop flag must survive"
    print("    INDSOUND: volume 50, pitch 384, 1250/18750 mm")

    """Three slots, one chunk each, and only the loop is flagged as a loop.

    `setup_track_sound` sorts the chunks by `index` (`Objsetup.cpp:174-185`):
    0 loops while the track moves, 1 plays at the start, 2 at the end. The
    layout is `OBCHUNK.CPP:1318-1347`: six integers, then the padded name.
    """
    builder = load_package_module("rif.builder")

    # The slot names are enum properties, and their items come from the game's
    # sound library, which a factory-startup run does not have. The builder only
    # reads attributes, so a stand-in carries them just as well.
    class Stand_in:
        pass

    fan = Stand_in()
    fan.rif_track_enabled = True
    fan.rif_track_sound_start = "lift_start.wav"
    fan.rif_track_sound_loop = "FAN1.WAV"
    fan.rif_track_sound_end = "lift_end.wav"
    fan.rif_track_sound_volume = 127
    fan.rif_track_sound_inner = 0.5   # half of Outer Range (10 m) = 5 m
    fan.rif_track_sound_outer = 10.0

    chunks = builder._track_sounds_for(fan)
    assert len(chunks) == 3, len(chunks)
    by_index = {}
    for chunk in chunks:
        payload = chunk.payload()
        inner, outer, volume, pitch, flags, index = struct.unpack_from(
            "<6i", payload, 0)
        name = payload[24:].split(b"\x00")[0].decode("latin-1")
        by_index[index] = (inner, outer, volume, pitch, flags, name)
    assert set(by_index) == {0, 1, 2}, by_index
    loop = by_index[0]
    assert loop[5] == "FAN1.WAV", loop
    assert loop[4] & 1, "the loop sound must carry the loop flag"
    assert not by_index[1][4] & 1, "a start sound never loops"
    assert not by_index[2][4] & 1, "an end sound never loops"
    assert loop[:4] == (5000, 10000, 127, 0), loop[:4]

    # No name, no chunk: an empty slot must stay out of the file.
    fan.rif_track_sound_start = ""
    assert len(builder._track_sounds_for(fan)) == 2
    print("    3 sloty: index 0/1/2, petla tylko na 0, 5000/10000 mm, 127")

    """Track plus destruction is strategy 80, not a SimpleObject.

    `TrackDestructStrategy` (`Strachnk.hpp:795-805`) is a track with an
    `integrity`, a `target_request` and a `targetID`: the object drives its track
    and can be shot until it breaks. Retail's six moving props are exactly this
    -- a rolling barrel, a locker door (five hits), a flywheel, dropships.
    """
    _ensure_track_properties()
    _ensure_module_stub_properties()
    _ensure_trigger_properties()
    builder = load_package_module("rif.builder")
    box = _cubes_at([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
    moving, target = box
    moving.rif_track_enabled = True
    moving.rif_destructible = True
    moving.rif_integrity = 5
    moving.rif_trigger_on_destroy = True
    moving.rif_trigger_target = target
    moving.rif_trigger_state = True

    chunk = builder._placed_object_strategy(moving)
    payload = chunk.payload()
    assert len(payload) == 48, len(payload)
    assert struct.unpack_from("<i", payload, 8)[0] == 80
    assert struct.unpack_from("<i", payload, 32)[0] == 5, "integrity"
    assert struct.unpack_from("<i", payload, 36)[0] == 1, "target request"
    assert struct.unpack_from("<Q", payload, 40)[0] != 0, "target id"

    # Without any destruction setting the same object is a plain track.
    moving.rif_destructible = False
    moving.rif_trigger_on_destroy = False
    plain = builder._placed_object_strategy(moving).payload()
    assert struct.unpack_from("<i", plain, 8)[0] == 72, "should be StratTrack"
    print("    ruchomy + niszczalny = 80, sam track = 72")


def run_all():
    """Run all registered tests, printing PASS/FAIL/SKIP per test.

    Deliberately does NOT call _clear_scene() in a finally block: deleting
    Blender objects that may still be referenced by a running operator can
    trigger an access violation in MSVCP140.dll. Each test helper does its
    own scene cleanup at the start instead.

    Viewport shading is suspended for the duration because the object churn
    otherwise crashes Blender while it draws; see `_suspend_viewport_shading`.
    """
    if not HAS_BPY:
        print("bpy not importable — run this script inside Blender.")
        return False

    # The tests import the package by path rather than enabling the addon, so the
    # object properties the addon registers do not exist. Production code reads them
    # defensively; a pointer has to be set, so it has to be registered.
    _ensure_ai_master_property()

    saved_shading = _suspend_viewport_shading()

    passed = 0
    failed = 0
    skipped = 0
    start = time.time()

    for test_fn in _TESTS:
        name = test_fn.__name__
        try:
            test_fn()
            print(f"  PASS  {name}")
            passed += 1
        except SkipTest as exc:
            print(f"  SKIP  {name}: {exc}")
            skipped += 1
        except AssertionError as exc:
            print(f"  FAIL  {name}: {exc}")
            failed += 1
        except Exception as exc:
            print(f"  ERROR {name}: {exc}")
            traceback.print_exc()
            failed += 1

    duration = time.time() - start
    total = len(_TESTS)
    _restore_viewport_shading(saved_shading)
    print(f"\n{passed}/{total} passed, {failed} failed, "
          f"{skipped} skipped ({duration:.2f}s)")
    return failed == 0


@test
def test_particle_inner_is_a_fraction_of_outer():
    """The emitter's Inner is a 0..1 fraction of Outer, like the Sound object.

    The chunk still holds two millimetre distances, so the conversion has to
    happen on export. Clamping matters for scenes saved while Inner was a
    metre distance: without it such a value would push the full-volume radius
    past Outer.
    """
    operators = load_operators()

    class Settings:
        pass

    settings = Settings()
    settings.particle_sound_outer = 20.0
    settings.particle_sound_inner = 0.25
    assert operators._particle_sound_mm(settings) == (5000, 20000)

    settings.particle_sound_outer = 18.75
    settings.particle_sound_inner = 0.0
    assert operators._particle_sound_mm(settings) == (0, 18750)

    settings.particle_sound_inner = 1.0
    assert operators._particle_sound_mm(settings) == (18750, 18750)

    settings.particle_sound_inner = 5.0
    assert operators._particle_sound_mm(settings) == (18750, 18750)

    placeables = load_package_module("placeables")
    for kind, chosen in placeables.PARGEN_DEFAULTS.items():
        settings.particle_sound_outer = chosen["outer"]
        settings.particle_sound_inner = chosen["inner"] / chosen["outer"]
        assert operators._particle_sound_mm(settings)[0] == int(
            round(chosen["inner"] * 1000.0)), kind
    print("    Inner 0..1 x Outer -> mm; stare metry sa przycinane")


@test
def test_a_mesh_without_uvs_is_reported():
    """A mesh with no UV layer is named, because its texture is projected flat.

    The projection is deliberate -- a surface with something on it beats an
    untextured one -- but it never matches Blender, and the difference only shows
    up in game. A mesh whose whole UV layer is one point is reported too: that
    draws a single texel.
    """
    _ensure_alt_properties()
    operators = load_operators()

    # A primitive cube ships with a UV map, so the unmapped one is built by hand.
    def quad(name):
        """Return a one-quad object with no UV layer at all."""
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                          (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)], [], [(0, 1, 2, 3)])
        mesh.update()
        created = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(created)
        return created

    plain = quad("Plain")
    mapped = quad("Mapped")
    mapped.data.uv_layers.new(name="UVMap")
    layer = mapped.data.uv_layers.active
    for index, entry in enumerate(layer.data):
        entry.uv = (0.25 * (index % 3), 0.5 * (index % 2))
    bpy.context.view_layer.update()

    problems = operators._uv_problems(bpy.context, [plain, mapped])
    text = " ".join(problems)
    assert plain.name in text, problems
    assert mapped.name not in text, problems
    print("    brak UV zgloszony, warstwa UV pominiety")

    # A marker's mesh is a handle, not a model: an Area Switch is a trigger
    # volume and is never drawn, so it needs no mapping.
    placeables = load_package_module("placeables")
    switch = quad("Area Switch")
    _ensure_alt_properties()
    switch[placeables.PLACEABLE_PROP] = placeables.KIND_AREA_SWITCH
    bpy.context.view_layer.update()
    problems = operators._uv_problems(bpy.context, [switch])
    text = " ".join(problems)
    assert switch.name not in text, problems
    print("    znacznik (Area Switch) pominiety")

    # Now collapse the mapping: every corner of every polygon is the same point.
    for entry in layer.data:
        entry.uv = (0.5, 0.5)
    bpy.context.view_layer.update()
    problems = operators._uv_problems(bpy.context, [plain, mapped])
    text = " ".join(problems)
    assert "one texel" in text, problems
    assert mapped.name in text, problems
    print("    zwiniete UV zgloszone")


@test
def test_auto_and_link_modules_drop_rows_that_name_nothing():
    """Both linking operators clean the list of names that no longer exist.

    A link is a name, not a pointer, so a renamed or deleted module leaves a row
    that the engine drops without a word. An empty row is left alone: that is one
    the author is in the middle of filling in.
    """
    import inspect

    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    operators = load_operators()

    module = _cubes_at([(0.0, 0.0, 0.0)])[0]
    neighbour = _cubes_at([(1.0, 0.0, 0.0)])[1] if False else None
    for name in ("GoneForever", "", module.name):
        link = module.rif_module_links.add()
        link.target_name = name

    removed = operators._prune_stale_links([module], {module.name})
    left = [link.target_name for link in module.rif_module_links]
    assert removed == 1, removed
    assert left == ["", module.name], left
    print("    usuniety tylko nieistniejacy wpis; pusty i istniejacy zostaly")

    # The two buttons that fill a list both do the clean-up first.
    for operator in (placeables.RIF_OT_module_link_auto,
                     operators.RIF_OT_link_modules):
        source = inspect.getsource(operator.execute)
        assert "_prune_stale_links" in source, operator.bl_idname
    print("    Auto i Link Modules wolaja czyszczenie")

    # A fragment piece is not a module, so a link to one is stale too. The
    # pruner and the validator have to answer that question the same way, or a
    # cleaned list still gets reported.
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(2.0, 0.0, 0.0))
    piece = bpy.context.active_object
    piece.name = "Piece"
    piece.parent = module
    module.rif_fragments = True
    bpy.context.view_layer.update()

    link = module.rif_module_links.add()
    link.target_name = piece.name
    valid = {obj.name for obj in operators._module_meshes(bpy.context.scene.objects)}
    assert piece.name not in valid, "a fragment piece is not a module"
    removed = operators._prune_stale_links([module], valid)
    assert removed == 1, removed
    left = [row.target_name for row in module.rif_module_links]
    assert piece.name not in left, left
    print("    link do kawalka fragmentu usuniety")


@test
def test_autolink_ignores_a_simple_object_and_a_fragment_piece():
    """Auto links modules only: a placed object and a fragment piece are not.

    A piece is a mesh child of a fragmenting object with the default
    `rif_object_type` of "MODULE", so the type test alone let it through -- and a
    module linked to a piece is linked to geometry that never reaches the level.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    operators = load_operators()

    module = _cubes_at([(0.0, 0.0, 0.0)])[0]
    neighbours = _cubes_at([(1.0, 0.0, 0.0)])[0] if False else None
    # A second module, touching the first, to prove the rule still finds one.
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(1.0, 0.0, 0.0))
    second = bpy.context.active_object
    second.name = "Neighbour"
    # A Simple Object of the same size, also touching.
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 1.0, 0.0))
    simple = bpy.context.active_object
    simple.name = "Simple"
    simple.rif_object_type = placeables.OBJECT_TYPE_SIMPLE
    # A fragment piece: a mesh child of an object that breaks into pieces.
    bpy.ops.mesh.primitive_cube_add(size=0.5, location=(0.0, 0.0, 1.0))
    piece = bpy.context.active_object
    piece.name = "Piece"
    piece.parent = module
    module.rif_fragments = True
    bpy.context.view_layer.update()

    assert not operators._is_module(simple), "a Simple Object is not a module"
    assert not operators._is_module(piece), "a fragment piece is not a module"
    assert operators._is_module(second), "a plain mesh is a module"
    print("    Simple Object i kawalek pominiete, modul rozpoznany")


@test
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


@test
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


@test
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


@test
def test_a_simple_object_is_not_asked_for_links():
    """Linking is a module rule; a placed object has no visibility list at all.

    The link validators ran over every mesh, so a Simple Object with no Links
    list was told it "is drawn only while the player stands inside it" -- a rule
    that means nothing for an object that has no MODULEDT.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    operators = load_operators()

    module, _spare = _cubes_at([(0.0, 0.0, 0.0), (8.0, 0.0, 0.0)])
    simple = bpy.data.objects.new("Simple", _new_cube_mesh("SimpleMesh"))
    bpy.context.collection.objects.link(simple)
    simple.rif_object_type = placeables.OBJECT_TYPE_SIMPLE
    bpy.context.view_layer.update()

    hierarchy = {}
    problems = operators._visibility_link_problems(
        bpy.context, [module, simple], hierarchy)
    complaints = [text for text in problems if "Simple" in text]
    assert not complaints, complaints

    # The module itself is still expected to be linked, so the rule is alive.
    assert any(module.name in text for text in problems), problems
    print("    Simple Object pominiety, modul nadal sprawdzany")


@test
def test_the_validator_reports_each_problem_separately():
    """Validate Level sends one report per problem, not one joined line.

    Blender keeps a history in the Info editor, and a joined message is cut at
    500 characters -- so in a long list the last problems were the ones lost.
    """
    _ensure_alt_properties()
    operators = load_operators()

    first, second = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0)])
    first.scale = (-1.0, 1.0, 1.0)
    second.scale = (-1.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    for obj in (first, second):
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)

    captured = []

    class Stand_in:
        """Stands in for the operator: it only has to be able to report."""

        def report(self, levels, message):
            """Record one report."""
            captured.append((tuple(levels), message))

    # The class is imported by `load_operators` but not registered here, so the
    # operator is driven directly, with a stand-in that collects its reports.
    operators.RIF_OT_validate_level.execute(Stand_in(), bpy.context)

    warnings = [text for levels, text in captured if "WARNING" in levels]
    assert len(warnings) >= 2, captured
    assert all(" | " not in text for text in warnings), warnings
    assert any(first.name in text for text in warnings), warnings
    assert any(second.name in text for text in warnings), warnings
    print(f"    {len(warnings)} ostrzezen, kazde osobno")


@test
def test_a_negative_scale_is_reported_before_the_export():
    """A mirrored object is reported, because nothing in the file can fix it.

    The winding has to stay as Blender has it or the renderer culls the faces
    from the wrong side, and the stored normal is the engine's collision plane --
    a mirrored mesh cannot satisfy both. The author is asked to apply the scale
    instead, and the object's panel says so as soon as it is selected.
    """
    _ensure_alt_properties()
    operators = load_operators()

    first, second = _cubes_at([(0.0, 0.0, 0.0), (4.0, 0.0, 0.0)])
    first.scale = (-1.0, 1.0, 1.0)
    # Two flipped axes make a rotation, not a mirror, so this one stays quiet.
    second.scale = (-1.0, -1.0, 1.0)
    bpy.context.view_layer.update()

    problems = operators._negative_scale_problems(bpy.context, [first, second])
    assert len(problems) == 1, problems
    assert repr(first.name) in problems[0], problems[0]
    assert "-1.00" in problems[0], problems[0]
    print("    zgloszony 1 z 2 (dwie ujemne osie to obrot)")


@test
def test_a_mirrored_object_keeps_the_winding_blender_gave_it():
    """A mirrored object's faces keep their order; only the normal is turned.

    Reversing the winding of a det < 0 object made those modules lose faces in
    game, so the renderer culls by the vertex order, not by the stored normal.
    The winding therefore stays as authored, and the stored normal comes from
    Blender's own polygon normal, turned by the object's transform -- for a
    uniform mirror that is the negated source normal, which is what the old code
    produced and what looks right in game.
    """
    _ensure_alt_properties()
    _clear_scene()
    mesh = bpy.data.meshes.new("Mirror")
    half = 0.5
    vertices = [(x * half, y * half, z * half) for x in (-1, 1)
                for y in (-1, 1) for z in (-1, 1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6),
             (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("Mirror", mesh)
    bpy.context.collection.objects.link(obj)
    obj.scale = (-1.0, 1.0, 1.0)
    bpy.context.view_layer.update()

    data = build_rif_level([obj], "lvl")
    shapes = [start for kind, start, end in _walk_chunks(data)
              if kind == "REBSHAPE"]
    assert len(shapes) == 1, len(shapes)
    inside = {name: (begin, finish) for name, begin, finish
              in _walk_chunks(data, shapes[0], len(data))}
    poly_start, _poly_end = inside["SHPPOLYS"]
    normal_begin = inside["SHPPNORM"][0]
    _type, normal_index, _flags, _colour = struct.unpack_from(
        "<iiIi", data, poly_start)
    indices = [value for value in
               struct.unpack_from("<5i", data, poly_start + 16) if value >= 0]
    assert tuple(indices) == tuple(mesh.polygons[0].vertices), \
        f"the winding changed: {indices} vs {tuple(mesh.polygons[0].vertices)}"

    stored = struct.unpack_from("<3f", data, normal_begin + normal_index * 12)
    length = sum(value * value for value in stored) ** 0.5
    assert abs(length - 1.0) < 0.001, stored
    # What the face looks like is decided by the winding, so the stored normal
    # must point the same way as the file-space winding.
    first, second, third = (mesh.vertices[index].co for index in indices[:3])
    edge1 = second - first
    edge2 = third - first
    winding = edge1.cross(edge2)
    winding.normalize()
    expected = blender_to_rif_axis(winding.x, winding.y, winding.z)
    dot = sum(stored[axis] * expected[axis] for axis in range(3))
    assert abs(dot) > 0.999, (stored, expected)
    print("    kolejnosc wierzcholkow bez zmian, normalna osiowa")


@test
def test_a_scaled_placed_object_exports_its_scale():
    """A placed object keeps its rotation in OBJHEAD1, but its scale must be baked.

    The rotation is applied by the engine, so baking it as well would turn the
    object twice; the scale has nowhere else to go. Leaving it out exported a
    window at the size of its un-scaled mesh, so the glass no longer filled the
    hole it was made for.
    """
    _ensure_alt_properties()
    _clear_scene()
    mesh = bpy.data.meshes.new("Glass")
    mesh.from_pydata([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                      (1.0, 0.0, 1.0), (0.0, 0.0, 1.0)], [], [(0, 1, 2, 3)])
    mesh.update()
    glass = bpy.data.objects.new("Glass", mesh)
    bpy.context.collection.objects.link(glass)
    glass.rif_object_type = "SIMPLE_OBJECT"
    glass.scale = (1.9327, 1.0, 1.0)
    bpy.context.view_layer.update()

    data = build_rif_level([glass], "lvl")
    shapes = [start for kind, start, end in _walk_chunks(data)
              if kind == "REBSHAPE"]
    assert len(shapes) == 1, len(shapes)
    inside = {name: (begin, finish) for name, begin, finish
              in _walk_chunks(data, shapes[0], len(data))}
    begin, finish = inside["SHPRAWVT"]
    points = [struct.unpack_from("<3i", data, begin + 12 * i)
              for i in range((finish - begin) // 12)]
    # Blender (x, y, z) becomes RIF (x, -z, y), so the plane's height lands on
    # the file's Y axis, not its Z.
    width = max(point[0] for point in points) - min(point[0] for point in points)
    height = max(point[1] for point in points) - min(point[1] for point in points)
    assert abs(width - 1933) <= 2, width
    assert abs(height - 1000) <= 2, height
    print(f"    szyba {width} x {height} mm")


@test
def test_a_skewed_quad_is_split_into_two_triangles():
    """A quad that is not flat is written as two triangles, as retail's own are.

    The engine's collision plane is the polygon's stored normal, but "is the
    point inside" is answered from the vertices, so a quad whose fourth corner
    stands off that plane reports a surface nobody can stand on. Retail keeps its
    quads flat (98.6% of the slanted ones are within 1 mm) and splits the rest.
    """
    _clear_scene()
    mesh = bpy.data.meshes.new("Ramp")
    # A 4 x 4 m quad lying in Z = 0, then one corner lifted 500 mm: a surface a
    # modeller makes by dragging a vertex, which is exactly the case that breaks.
    vertices = [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 4.0, 0.0),
                (0.0, 4.0, 0.5)]
    mesh.from_pydata(vertices, [], [(0, 1, 2, 3)])
    mesh.update()
    ramp = bpy.data.objects.new("Ramp", mesh)
    bpy.context.collection.objects.link(ramp)

    def vertex_counts(data):
        shapes = [start for kind, start, end in _walk_chunks(data)
                  if kind == "REBSHAPE"]
        assert len(shapes) == 1, len(shapes)
        inside = {name: (begin, finish) for name, begin, finish
                  in _walk_chunks(data, shapes[0], len(data))}
        begin, end = inside["SHPPOLYS"]
        counts = []
        for offset in range(begin, end - 35, 36):
            indices = [value for value in
                       struct.unpack_from("<5i", data, offset + 16)[0:5]
                       if value >= 0]
            counts.append(len(indices))
        return counts

    assert vertex_counts(build_rif_level([ramp], "lvl")) == [3, 3], \
        "the skewed quad was not split"

    # Flatten the corner again: the same quad must survive as one polygon.
    mesh.vertices[3].co.z = 0.0
    mesh.update()
    bpy.context.view_layer.update()
    assert vertex_counts(build_rif_level([ramp], "lvl")) == [4], \
        "a flat quad must stay a quad"
    print("    skosny czworokat -> 2 trojkaty, plaski -> 1 czworokat")


@test
def test_an_alternate_location_chunk_holds_its_places():
    """ALTLOCAT is a header and 36 bytes per place, with the orientation as floats.

    `Object_Alternate_Locations_Chunk::fill_data_block` (`OBCHUNK.CPP:1389`)
    writes the group, a spare, the count, then records of a millimetre position,
    a float quaternion and two spares. The orientation is the conjugate of the
    rotation, as everywhere in the file.
    """
    alt = load_package_module("rif.chunks.alt_locations")
    chunk = alt.AlternateLocationsChunk(
        group=7,
        locations=[((1000, 2000, 3000), (0.0, 0.0, 0.0, 1.0)),
                   ((-4000, 500, 6000), (0.0, 0.0, 1.0, 0.0))])

    payload = chunk.payload()
    assert len(payload) == 12 + 36 * 2, len(payload)
    group, spare2, count = struct.unpack_from("<3i", payload, 0)
    assert (group, spare2, count) == (7, 0, 2), (group, spare2, count)
    position = struct.unpack_from("<3i", payload, 12)
    orientation = struct.unpack_from("<4f", payload, 24)
    spare = struct.unpack_from("<2i", payload, 40)
    assert position == (1000, 2000, 3000), position
    assert orientation == (0.0, 0.0, 0.0, 1.0), orientation
    assert spare == (0, 0), spare
    second = struct.unpack_from("<3i", payload, 12 + 36)
    assert second == (-4000, 500, 6000), second
    print("    ALTLOCAT: 12 + 36 x 2, pozycja i quat float")


@test
def test_two_markers_write_altlocat_under_the_placed_object():
    """Two marker children become an ALTLOCAT child of the object, numbered in order.

    The chunk belongs to the object: `add_newsimpleobject` looks it up there
    (`Objsetup.cpp:2181`). A single marker writes nothing, because the engine
    returns before reading a list shorter than two (`:358`), and the marker's
    own position is what reaches the file -- the object's is replaced at load.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    owner = _cubes_at([(0.0, 0.0, 0.0)])[0]
    owner.rif_object_type = "SIMPLE_OBJECT"
    owner.rif_alt_group = 2

    # Names decide the order, and the second one is deliberately "Alt 10": a
    # plain string sort would put it before "Alt 2" and the roll would index a
    # list the author did not see in that order.
    for x, name in ((4.0, "Alt 2"), (-6.0, "Alt 10")):
        marker = bpy.data.objects.new(name, None)
        marker[placeables.PLACEABLE_PROP] = placeables.KIND_ALT_LOCATION
        bpy.context.collection.objects.link(marker)
        marker.parent = owner
        marker.matrix_parent_inverse.identity()
        marker.location = (x, 1.0, 0.5)
    bpy.context.view_layer.update()

    data = build_rif_level([owner], "lvl")
    payload = _chunk_payload(data, "ALTLOCAT")
    assert payload, "the object did not write ALTLOCAT"
    group, spare2, count = struct.unpack_from("<3i", payload, 0)
    assert (group, spare2, count) == (2, 0, 2), (group, spare2, count)
    # Blender (x, y, z) becomes RIF (x, -z, y) in millimetres.
    first = struct.unpack_from("<3i", payload, 12)
    second = struct.unpack_from("<3i", payload, 12 + 36)
    assert first == (4000, -500, 1000), first
    assert second == (-6000, -500, 1000), second
    print(f"    2 lokalizacje: {first} i {second}")

    # One marker is written as nothing at all: the engine ignores such a list.
    bpy.data.objects.remove(bpy.data.objects["Alt 2"], do_unlink=True)
    bpy.context.view_layer.update()
    assert not _chunk_payload(build_rif_level([owner], "lvl"), "ALTLOCAT"), \
        "a single location must not write a chunk"
    print("    1 lokalizacja: brak chunku")


@test
def test_alt_location_markers_are_not_reported_as_unexported():
    """A marker is read by its parent, so it is not an object the export skipped.

    Same trap the End Point had: missing from the "handled elsewhere" list, every
    level with a marker warned about it.
    """
    import inspect as inspect_module

    operators = load_operators()
    source = inspect_module.getsource(operators._collect_spawns)
    assert "placeables.KIND_ALT_LOCATION" in source, \
        "the Alternate Location marker is not in the handled-elsewhere list"
    print("    marker nie jest zglaszany jako niewyeksportowany")


@test
def test_two_markers_in_one_place_are_reported():
    """A duplicate place is a warning, not an error: two outcomes collapse.

    The engine picks an entry by index, so two entries at one spot make the roll
    land in the same place twice and the list looks longer than it behaves.
    Retail has 11 such pairs across its 399 chunks -- the level still loads -- so
    the validator warns instead of refusing.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    operators = load_operators()
    owner = _cubes_at([(0.0, 0.0, 0.0)])[0]
    owner.rif_object_type = "SIMPLE_OBJECT"

    for name, offset in (("Alt 1", (3.0, 0.0, 0.0)),
                         ("Alt 2", (3.0, 0.0, 0.0)),
                         ("Alt 3", (9.0, 0.0, 0.0))):
        marker = bpy.data.objects.new(name, None)
        marker[placeables.PLACEABLE_PROP] = placeables.KIND_ALT_LOCATION
        bpy.context.collection.objects.link(marker)
        marker.parent = owner
        marker.matrix_parent_inverse.identity()
        marker.location = offset
    bpy.context.view_layer.update()

    problems = operators._alt_location_problems(bpy.context, [owner])
    duplicates = [text for text in problems if "same place" in text]
    assert len(duplicates) == 1, problems
    assert "'Alt 1'" in duplicates[0] and "'Alt 2'" in duplicates[0], duplicates[0]
    print("    duplikat zgloszony:", duplicates[0][:60])

    # Moving one of them apart clears the warning.
    bpy.data.objects["Alt 2"].location = (3.0, 0.0, 4.0)
    bpy.context.view_layer.update()
    problems = operators._alt_location_problems(bpy.context, [owner])
    assert not [text for text in problems if "same place" in text], problems
    print("    po rozsunieciu: brak ostrzezenia")


@test
def test_alt_locations_are_offered_only_where_they_work():
    """The panel promises the list only for the behaviours that read it.

    `add_fan`, `add_newsimpleobject` and the rest take separate paths, and only
    some pass the chunk on (`Objsetup.cpp:2083-3823`). A fan or a tracked object
    would drop the list silently, so it is not offered there.
    """
    _ensure_alt_properties()
    placeables = load_package_module("placeables")

    plain = _cubes_at([(0.0, 0.0, 0.0)])[0]
    plain.rif_object_type = "SIMPLE_OBJECT"
    assert placeables.alt_locations_supported(plain), "a plain object lost its list"

    plain.rif_module_fan = True
    assert not placeables.alt_locations_supported(plain), "a fan offered the list"
    plain.rif_module_fan = False

    plain.rif_track_enabled = True
    assert not placeables.alt_locations_supported(plain), \
        "a tracked object offered the list"
    plain.rif_track_enabled = False

    plain.rif_module_plat_lift = True
    assert not placeables.alt_locations_supported(plain), "a lift offered the list"
    print("    zwykly obiekt: tak; fan, track, winda: nie")


def _ensure_alt_properties():
    """Give `bpy.types.Object` the alternate location fields the builder reads."""
    if not hasattr(bpy.types.Object, "rif_alt_group"):
        bpy.types.Object.rif_alt_group = bpy.props.IntProperty(default=0)
    for name, default in (("rif_module_fan", False),
                          ("rif_track_enabled", False),
                          ("rif_module_plat_lift", False),
                          ("rif_placed_switch", False)):
        if not hasattr(bpy.types.Object, name):
            setattr(bpy.types.Object, name,
                    bpy.props.BoolProperty(default=default))


# ------------------------------------------------------------ .rim writer

def _rim_rgba(width, height, transparent=()):
    """Return top-down RGBA8 bytes, with holes where (x, y) is in transparent."""
    out = bytearray()
    for y in range(height):
        for x in range(width):
            if (x, y) in transparent:
                out += bytes((0, 0, 0, 0))
            else:
                out += bytes((x * 20 % 256, y * 40 % 256, 90, 255))
    return bytes(out)


@test
def test_rim_writer_roundtrip_keeps_the_picture():
    """A written .rim reads back through the retail reader with the same pixels.

    The container must be the LIST/ILBM the game expects: the PROP section with
    TRAN, the FORM with BMHD, CMAP and BODY. Pixels are top row first and the
    first pixel sits in the top bit, so a row-order or bit-order mistake shows
    up as a changed picture instead of hiding in a flat fill.
    """
    from rif import iff

    width, height = 9, 5
    source = _rim_rgba(width, height, {(0, 0), (4, 2), (8, 4)})
    data = iff.encode_rim(source, width, height, compress=True)
    assert data[:4] == b"LIST" and data[8:12] == b"ILBM", data[:12]
    picture = iff.parse_ilbm(data)
    assert (picture.width, picture.height) == (width, height)
    assert 1 <= picture.planes <= 8, picture.planes
    assert len(picture.palette) == 1 << picture.planes
    assert picture.masking == iff.MASKING_HAS_TRANSPARENT_COLOUR
    assert picture.uses_transparency and picture.has_transparency_chunk
    assert picture.transparent_index == 0
    assert picture.palette.count(picture.palette[0]) == 1, \
        "the transparent key is also an opaque colour"

    rgba = picture.rgba()
    for position in range(width * height):
        offset = position * 4
        if source[offset + 3] < 128:
            assert rgba[offset + 3] == 0, position
            continue
        assert rgba[offset:offset + 4] == source[offset:offset + 4], position
    print("    .rim: kontener, kolejnosc wierszy i przezroczystosc zgodne")


@test
def test_rim_writer_without_transparency_has_no_colour_key():
    """An opaque picture exports with masking 0 and an all-zero TRAN chunk."""
    from rif import iff

    source = _rim_rgba(8, 8)
    data = iff.encode_rim(source, 8, 8, compress=False)
    picture = iff.parse_ilbm(data)
    assert picture.masking == iff.MASKING_NONE
    assert not picture.uses_transparency
    assert picture.rgba() == source

    list_size = struct.unpack_from(">I", data, 4)[0]
    chunks = {chunk_id: (start, end) for chunk_id, start, end
              in iff.iter_chunks(data, 12, 8 + list_size)}
    form_start, form_end = chunks["FORM"]
    prop_start, prop_end = chunks["PROP"]
    bmhd = iff.find_chunk(data, "BMHD", form_start + 4, form_end)
    fields = iff._read_bmhd(data, *bmhd)
    assert (fields["x_origin"], fields["y_origin"]) == (0, 0)
    assert (fields["x_aspect"], fields["y_aspect"]) == (1, 1)
    assert (fields["page_width"], fields["page_height"]) == (8, 8)
    assert fields["transparent_index"] == 0
    tran = iff.find_chunk(data, "TRAN", prop_start + 4, prop_end)
    assert data[tran[0]:tran[1]] == bytes(8)
    print("    bez alfy: masking 0, TRAN zerowe, BMHD jak w retalu")


@test
def test_rim_writer_quantises_more_colours_than_a_palette_holds():
    """A true-colour picture is reduced to 256 colours with the alpha key kept.

    A 64 x 64 gradient has thousands of colours; the written picture may only
    carry 256 palette entries (255 opaque plus the transparent key), each
    opaque pixel must stay a palette colour, and the key must not collide with
    any of them because the engine's masking compares colours.
    """
    from rif import iff

    width = height = 64
    source = bytearray()
    for y in range(height):
        for x in range(width):
            if (x + y) % 17 == 0:
                source += bytes((0, 0, 0, 0))
            else:
                source += bytes((x * 4, y * 4, (x * 3 + y * 5) % 256, 255))
    source = bytes(source)

    data = iff.encode_rim(source, width, height, compress=True)
    picture = iff.parse_ilbm(data)
    assert picture.planes == 8, picture.planes
    assert len(picture.palette) == 256
    assert picture.palette.count(picture.palette[0]) == 1
    rgba = picture.rgba()
    total = 0
    channels = 0
    for position in range(width * height):
        offset = position * 4
        if source[offset + 3] < 128:
            assert rgba[offset + 3] == 0, position
            continue
        assert rgba[offset + 3] == 255, position
        total += sum(abs(rgba[offset + channel] - source[offset + channel])
                     for channel in range(3))
        channels += 3
    average = total / channels
    assert average < 20, f"average channel error {average:.1f}"
    print(f"    kwantyzacja: 256 kolorow, sredni blad kanalu {average:.1f}")


@test
def test_rim_writer_packbits_shrinks_and_still_reads():
    """ByteRun1 rows are smaller than the raw bitplanes and decode back exactly."""
    from rif import iff

    width, height = 64, 8
    source = bytearray()
    for y in range(height):
        for x in range(width):
            colour = (200, 30, 40, 255) if x < 32 else (10, 20, 200, 255)
            source += bytes(colour)
    source = bytes(source)

    plain = iff.parse_ilbm(iff.encode_rim(source, width, height,
                                         compress=False))
    packed_data = iff.encode_rim(source, width, height, compress=True)
    packed = iff.parse_ilbm(packed_data)
    assert plain.rgba() == packed.rgba() == source
    raw_size = ((width + 7) // 8) * plain.planes * height
    list_size = struct.unpack_from(">I", packed_data, 4)[0]
    form = next((start, end) for chunk_id, start, end
                in iff.iter_chunks(packed_data, 12, 8 + list_size)
                if chunk_id == "FORM")
    body = iff.find_chunk(packed_data, "BODY", form[0] + 4, form[1])
    packed_size = body[1] - body[0]
    assert packed_size < raw_size, (packed_size, raw_size)
    print(f"    ByteRun1: {raw_size} B -> {packed_size} B")


@test
def test_save_rim_image_writes_the_picture_with_the_top_row_first():
    """The image helper turns Blender's bottom-up pixels into a top-down .rim.

    Blender stores the bottom row first; the reader's RGBA is top row first.
    A 2 x 2 picture with a red bottom row and a green top row would come out
    upside down if the flip were missing.
    """
    from rif import iff

    operators = load_operators()
    image = bpy.data.images.new("RimSaveProbe", width=2, height=2, alpha=True)
    image.pixels = [1.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0,
                    0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0]
    path = Path(__file__).resolve().parent / "_rim_save_probe.rim"
    try:
        data = operators._write_rim_image(image, str(path), compress=True)
        assert path.read_bytes() == data
        picture = iff.parse_ilbm(data)
        assert (picture.width, picture.height) == (2, 2)
        rgba = picture.rgba()
        assert rgba[:4] == bytes((0, 255, 0, 255)), rgba[:4]
        assert rgba[8:12] == bytes((255, 0, 0, 255)), rgba[8:12]
    finally:
        if path.exists():
            path.unlink()
        bpy.data.images.remove(image)
    print("    zapis z obrazu: gorny wiersz pierwszy")


@test
def test_open_rim_image_roundtrip_and_packs_the_picture():
    """Opening a .rim gives an image with the same pixels, packed for the .blend.

    The picture is written by the add-on's own encoder and read back by the
    operator's loader: the image must have the right size, keep the opaque
    pixels and the holes, and be packed. Blender cannot read .rim itself, and
    an unpacked image loses its pixels when the .blend is reopened.
    """
    from rif import iff

    operators = load_operators()
    width, height = 8, 4
    source = bytearray(_rim_rgba(width, height, {(0, 0), (7, 3)}))
    # The reader reports a hole as RGB (0, 0, 0) with alpha 0, so make the
    # source holes black for an exact comparison.
    for position in range(width * height):
        if source[position * 4 + 3] < 128:
            source[position * 4:position * 4 + 3] = bytes(3)
    source = bytes(source)
    path = Path(__file__).resolve().parent / "_rim_open_probe.rim"
    path.write_bytes(iff.encode_rim(source, width, height, compress=True))
    try:
        image = operators._load_rim_image(str(path))
        assert tuple(image.size) == (width, height), image.size
        assert image.packed_file is not None, "not packed"
        assert image.use_fake_user, "image would be dropped as an orphan"
        buffer = [0.0] * (width * height * 4)
        image.pixels.foreach_get(buffer)
        got = bytearray(len(buffer))
        for y in range(height):
            source_row = (height - 1 - y) * width * 4
            target_row = y * width * 4
            for offset in range(width * 4):
                got[source_row + offset] = int(
                    round(buffer[target_row + offset] * 255.0))
        assert bytes(got) == source, "pixels changed on the way through the image"
        bpy.data.images.remove(image)
    finally:
        if path.exists():
            path.unlink()
    print("    open: obraz z .rim zgodny, spakowany, fake user")


@test
def test_open_rim_image_refuses_eleven_planes_with_a_readable_message():
    """A picture the reader cannot decode fails with a sentence, not a crash.

    The one retail texture with 11 bitplanes (gamersedition.rim) needs more
    than the byte-wide palette index the reader holds; patching a valid file's
    BMHD plane count proves that the loader refuses it and says why.
    """
    from rif import iff

    operators = load_operators()
    width, height = 4, 2
    path = Path(__file__).resolve().parent / "_rim_open_bad.rim"
    path.write_bytes(iff.encode_rim(_rim_rgba(width, height), width, height,
                                    compress=False))
    try:
        data = bytearray(path.read_bytes())
        bmhd = data.find(b"BMHD")
        assert bmhd > 0, "BMHD not found in our own picture"
        data[bmhd + 16] = 11       # the planes byte is 8 bytes into BMHD's payload
        path.write_bytes(bytes(data))
        assert bpy.data.images.get("_rim_open_bad") is None
        try:
            operators._load_rim_image(str(path))
        except ValueError as error:
            # IffError subclasses ValueError; the operator's module may hold
            # its own copy of the reader, so catch the base class.
            text = str(error)
            assert "bitplane" in text.lower(), text
            assert "11" in text, text
        else:
            raise AssertionError("an 11-bitplane picture was opened")
        assert bpy.data.images.get("_rim_open_bad") is None, \
            "a half-built image was left behind"
    finally:
        if path.exists():
            path.unlink()
    print("    open: 11 bitplanow odrzucone z czytelnym komunikatem")


@test
def test_single_player_gizmo_looks_like_the_multiplayer_spawn():
    """The single-player start uses the same marker as a multiplayer spawn.

    Both are player-start points and the developer asked for one look: the
    viewport display (Empty display type, set from `display` when the menu
    entry creates the object) and the menu icon must match the multiplayer
    spawn's.
    """
    placeables = load_package_module("placeables")
    specs = {spec.key: spec for spec in placeables.PLACEABLES}
    single = specs["player_start_sp"]
    multi = specs["player_start_mp"]
    assert single.display == multi.display == "CONE", \
        (single.display, multi.display)
    assert single.icon == multi.icon == "EMPTY_SINGLE_ARROW", \
        (single.icon, multi.icon)
    assert placeables.DISPLAY_BY_KIND[placeables.KIND_PLAYER_START_SP] == \
        placeables.DISPLAY_BY_KIND[placeables.KIND_PLAYER_START_MP]
    print("    Single Player: CONE + EMPTY_SINGLE_ARROW jak Multiplayer Spawn")


@test
def test_fmv_case_check_only_looks_at_the_open_scene():
    """The FMV case check inspects the open scene's materials only.

    A .blend carries the texture gallery and the shape gallery as scenes of
    their own, using the unpacked library materials whose paths spell `fmvs`
    in lower case. Those screens are not part of the level, so the validator
    must not report them; a flagged material the open scene does use is still
    reported.
    """
    from rif.texture_library import RIM_PATH_PROP

    operators = load_operators()
    _clear_scene()

    open_material = bpy.data.materials.new("OpenFmv")
    open_material[RIM_PATH_PROP] = "graphics\\fmvs\\open.RIM"
    open_mesh = bpy.data.meshes.new("OpenFmvMesh")
    open_object = bpy.data.objects.new("OpenFmvObject", open_mesh)
    bpy.context.scene.collection.objects.link(open_object)
    open_mesh.materials.append(open_material)

    other_scene = bpy.data.scenes.new("FmvOtherScene")
    other_material = bpy.data.materials.new("OtherFmv")
    other_material[RIM_PATH_PROP] = "graphics\\fmvs\\other.RIM"
    other_mesh = bpy.data.meshes.new("OtherFmvMesh")
    other_object = bpy.data.objects.new("OtherFmvObject", other_mesh)
    other_scene.collection.objects.link(other_object)
    other_mesh.materials.append(other_material)
    bpy.context.view_layer.update()
    try:
        problems = operators._fmv_case_problems(bpy.context)
        text = " ".join(problems)
        assert "open.RIM" in text, problems
        assert "other.RIM" not in text, problems
        assert len(problems) == 1, problems
    finally:
        bpy.data.scenes.remove(other_scene)
        bpy.data.objects.remove(other_object, do_unlink=True)
        bpy.data.objects.remove(open_object, do_unlink=True)
        for material in (open_material, other_material):
            bpy.data.materials.remove(material)
        for mesh in (open_mesh, other_mesh):
            bpy.data.meshes.remove(mesh)
    print("    FMV: tylko materialy z otwartej sceny")


@test
def test_message_and_switch_checks_only_look_at_the_open_scene():
    """Film numbers and virtual switches are judged on the open scene alone.

    A .blend also holds the texture gallery and the shape gallery as scenes of
    their own, with messages and switches that are not the level. Those must
    not be reported while another scene is open.
    """
    placeables = load_package_module("placeables")
    operators = load_operators()
    for cls in (placeables.RIF_SwitchTarget, placeables.RIF_PlaceableSettings):
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(
        type=placeables.RIF_PlaceableSettings)
    import importlib

    # The validator's `from . import placeables` is the package copy, a
    # different module object from the top-level one loaded above.
    package_placeables = importlib.import_module(
        operators.__package__ + ".placeables")
    saved_films = list(package_placeables.FILM_NUMBERS)
    package_placeables.FILM_NUMBERS[:] = [1, 2]
    _clear_scene()
    scene = bpy.context.scene
    other_scene = bpy.data.scenes.new("ScopeOther")

    def placeable(name, kind, parent_scene):
        """Create one empty of `kind` in `parent_scene` and return it."""
        obj = bpy.data.objects.new(name, None)
        parent_scene.collection.objects.link(obj)
        obj[placeables.PLACEABLE_PROP] = kind
        obj.rif_placeable.kind = kind
        return obj

    try:
        level_message = placeable("LevelMessage", placeables.KIND_MESSAGE, scene)
        level_message.rif_placeable.film = 7
        other_message = placeable("OtherMessage", placeables.KIND_MESSAGE,
                                  other_scene)
        other_message.rif_placeable.film = 9

        level_switch = placeable("LevelSwitch", placeables.KIND_AREA_SWITCH, scene)
        level_switch.rif_placeable.switch_mode = "1"
        level_switch.rif_placeable.switch_rest_on = True
        other_switch = placeable("OtherSwitch", placeables.KIND_AREA_SWITCH,
                                 other_scene)
        other_switch.rif_placeable.switch_mode = "1"
        other_switch.rif_placeable.switch_rest_on = True

        problems = operators._film_number_problems(bpy.context)
        text = " ".join(problems)
        assert "LevelMessage" in text and "film 7" in text, problems
        assert "OtherMessage" not in text, problems

        switches = operators._virtual_switch_problems(bpy.context)
        text = " ".join(switches)
        assert "LevelSwitch" in text, switches
        assert "OtherSwitch" not in text, switches
    finally:
        package_placeables.FILM_NUMBERS[:] = saved_films
        for obj in list(scene.objects):
            if obj.name in ("LevelMessage", "LevelSwitch"):
                bpy.data.objects.remove(obj, do_unlink=True)
        for obj in list(other_scene.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.scenes.remove(other_scene)
        del bpy.types.Object.rif_placeable
    print("    film i virtual switch: tylko otwarta scena")


@test
def test_message_text_only_does_not_need_a_film():
    """A message with Film Number None may use any text number.

    The engine still calls the film starter with the text number, but it returns
    at once when FMVs/message<N>.smk is missing (smacker.c:273-281) and the line
    prints. Validate Level must not treat that text-only message as a missing
    film. It does report a chosen Film Number whose file is missing, and a text
    number that also has a film (one field carries both, so the film would play
    with the line).
    """
    import importlib

    placeables = load_package_module("placeables")
    operators = load_operators()
    for cls in (placeables.RIF_SwitchTarget, placeables.RIF_PlaceableSettings):
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(
        type=placeables.RIF_PlaceableSettings)
    package_placeables = importlib.import_module(
        operators.__package__ + ".placeables")
    saved_films = list(package_placeables.FILM_NUMBERS)
    package_placeables.FILM_NUMBERS[:] = [25, 100]
    try:
        _clear_scene()
        message = bpy.data.objects.new("TextOnly", None)
        bpy.context.collection.objects.link(message)
        message[placeables.PLACEABLE_PROP] = placeables.KIND_MESSAGE
        message.rif_placeable.kind = placeables.KIND_MESSAGE
        message.rif_placeable.film = 0
        message.rif_placeable.message_string = 48
        assert not operators._film_number_problems(bpy.context), \
            "a text-only message must not be checked against the film list"

        message.rif_placeable.film = 999
        problems = operators._film_number_problems(bpy.context)
        assert problems and "film 999" in problems[0], problems

        message.rif_placeable.film = 0
        message.rif_placeable.message_string = 25   # this number also has a film
        problems = operators._film_number_problems(bpy.context)
        assert problems and "Film Number None" in problems[0], problems
        print("    text-only bez filmu: brak warningu; numer tekstu z filmem ostrzega")
    finally:
        package_placeables.FILM_NUMBERS[:] = saved_films
        del bpy.types.Object.rif_placeable


@test
def test_message_text_preview_uses_the_language_table():
    """The Message panel's preview is entry n of the game's language.txt.

    The catalogue is the cached one the film names already use, keyed by number
    (1-based, the same number message_string holds).  No game directory means
    no preview, and an unknown number shows nothing rather than raising.
    """
    placeables = load_package_module("placeables")
    assert placeables._message_text("", 48) is None
    saved = placeables._scan_film_names
    try:
        placeables._scan_film_names = lambda game_directory: {
            48: "Genshd1 - COM: You made it marine, let's get this APC prepped and moving."}
        assert placeables._message_text("game", 48) == \
            "Genshd1 - COM: You made it marine, let's get this APC prepped and moving."
        assert placeables._message_text("game", 49) is None
    finally:
        placeables._scan_film_names = saved
    print("    podglad Message: wpis numeru z language.txt, cache")


@test
def test_link_switch_links_come_from_the_switches_that_target_it():
    """A Link Switch's linked switches are the switches whose target it is.

    Retail wires the gate the other way round: each condition switch sends its
    target at the Link Switch, and the 61 record's LinkedSwitches is exactly
    that set (all 121 retail gates agree, with no gate waiting for a switch that
    never targets it). The list is derived from the scene, so a rename keeps
    the link; only Area, Multi and Link Switches and Levers count, and the
    request code on the row is ignored. Multi and Area switches carry no links.
    """
    import struct

    _ensure_alt_properties()
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    for cls in (placeables.RIF_SwitchTarget, group):
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Object, "rif_switch_target"):
        bpy.types.Object.rif_switch_target = bpy.props.PointerProperty(
            type=bpy.types.Object)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        gate, gate2, sensor, multi, lever, lamp = _cubes_at([
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0),
            (3.0, 0.0, 0.0), (4.0, 0.0, 0.0), (5.0, 0.0, 0.0)])
        for obj, name in zip((gate, gate2, sensor, multi, lever, lamp),
                             ("Gate", "Gate2", "Sensor", "Multi", "Lever",
                              "Lamp")):
            obj.name = name
        for obj, kind in ((gate, placeables.KIND_LINK_SWITCH),
                          (gate2, placeables.KIND_LINK_SWITCH),
                          (sensor, placeables.KIND_AREA_SWITCH),
                          (multi, placeables.KIND_MULTI_SWITCH)):
            obj[placeables.PLACEABLE_PROP] = kind
            obj.rif_placeable.kind = kind
        lever.rif_placed_switch = True
        lever.rif_switch_target = gate
        gate.rif_placeable.switch_targets.add().target_name = "Lamp"
        gate.rif_placeable.switch_targets[0].target_request = "3"
        gate.rif_placeable.switch_targets.add().target_name = "Sensor"
        # An "off" request code still makes the switch a condition.
        sensor.rif_placeable.switch_targets.add().target_name = "Gate"
        sensor.rif_placeable.switch_targets[0].target_request = "0"
        multi.rif_placeable.switch_targets.add().target_name = "Gate"
        gate2.rif_placeable.switch_targets.add().target_name = "Gate"

        operators = load_operators()
        trigger = load_package_module("rif.chunks.trigger")
        objs = operators._gather_meshes(bpy.context, False)
        names = [other.name for other, _kind in
                 placeables.switch_contributors(gate, bpy.context)]
        assert names == ["Gate2", "Lever", "Multi", "Sensor"], names
        switches, problems = operators._collect_link_switches(
            bpy.context, objs, "Bugout")
        collected = next(spec for spec in switches if spec.name == "Gate")
        assert any("row 2" in text for text in problems), problems
        assert collected.links == [
            trigger.virtual_object_id("Gate2"),
            trigger.object_id("Bugout", "Lever"),
            trigger.virtual_object_id("Multi"),
            trigger.virtual_object_id("Sensor"),
        ], collected.links
        assert collected.target.request == 3, collected.target.request
        assert collected.target.target_id == trigger.object_id("Bugout", "Lamp")
        payload = collected.chunk().children[1].payload()
        assert len(payload) == 52 + 8 * 4, len(payload)   # 84 with four links
        assert payload[36:44] == collected.target.target_id
        assert struct.unpack_from("<i", payload, 44)[0] == 3
        assert struct.unpack_from("<i", payload, 48)[0] == 4
        assert payload[52:60] == collected.links[0]

        # Renaming a condition switch keeps it in the list (the id follows).
        sensor.name = "Sensor2"
        switches, _p = operators._collect_link_switches(
            bpy.context, objs, "Bugout")
        renamed = next(spec for spec in switches if spec.name == "Gate")
        assert renamed.links[-1] == trigger.virtual_object_id("Sensor2"), \
            renamed.links

        # Multi and Area switches write NumLinks = 0.
        area_switches, _p = operators._collect_area_switches(
            bpy.context, objs, "Bugout")
        multi_switches, _p = operators._collect_multi_switches(
            bpy.context, objs, "Bugout")
        for spec in list(area_switches) + list(multi_switches):
            body = spec.chunk().children[1].payload()
            count = struct.unpack_from("<i", body, 36)[0]
            assert struct.unpack_from("<i", body, 40 + 12 * count)[0] == 0, \
                spec.name
            assert not hasattr(spec, "links"), spec.name

        # A gate whose target is itself is reported, and so is the extra row.
        gate.rif_placeable.switch_targets[0].target_name = "Gate"
        text = " ".join(operators._virtual_switch_problems(bpy.context))
        assert "sends its target to itself" in text, text
        assert "one target only" in text, text
        print("    Link Switch: linki z obiektow celujacych w bramke; "
              "rename dziala; walidator")
    finally:
        del bpy.types.Object.rif_placeable

@test
def test_switch_target_to_a_sound_uses_md5_of_its_name():
    """A placed sound's id is md5(snd_name), not md5(level + name).

    `Sound_Object_Chunk::CalculateID` (`SNDCHUNK.CPP:116-125`) hashes only
    `snd_name` and zeroes the eighth byte, and switch targets are matched by
    that eight-byte id (`FindSBWithName`, `STRATDEF.C:273-308`). Writing an
    object id kept the sound from stopping: 223 retail switch targets across 29
    levels equal a sound's md5(snd_name).
    """
    import hashlib

    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    for cls in (placeables.RIF_SwitchTarget, group):
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        multi, sound = _cubes_at([(0.0, 0.0, 0.0), (2.0, 0.0, 0.0)])
        multi.name = "Multi Switch.Fan.001"
        sound.name = "Sound.Fan1"
        multi[placeables.PLACEABLE_PROP] = placeables.KIND_MULTI_SWITCH
        multi.rif_placeable.kind = placeables.KIND_MULTI_SWITCH
        sound[placeables.PLACEABLE_PROP] = placeables.KIND_SOUND
        entry = multi.rif_placeable.switch_targets.add()
        entry.target_name = "Sound.Fan1"
        entry.target_request = "0"

        operators = load_operators()
        trigger = load_package_module("rif.chunks.trigger")
        expected = bytearray(hashlib.md5(b"Sound.Fan1").digest())
        expected[7] = 0
        assert trigger.sound_id("Sound.Fan1") == bytes(expected[:8]), \
            trigger.sound_id("Sound.Fan1").hex()
        assert trigger.target_id("Bugout", "Sound.Fan1", "SOUND") == \
            trigger.sound_id("Sound.Fan1")
        assert trigger.sound_id("Sound.Fan1") != trigger.object_id(
            "Bugout", "Sound.Fan1"), "a sound id must not carry the level name"

        objs = operators._gather_meshes(bpy.context, False)
        switches, problems = operators._collect_multi_switches(
            bpy.context, objs, "Bugout")
        assert not problems, problems
        spec = next(s for s in switches if s.name == "Multi Switch.Fan.001")
        assert spec.targets[0].target_id == trigger.sound_id("Sound.Fan1"), \
            spec.targets[0].target_id.hex()
        assert spec.targets[0].request == 0
        print("    cel dzwieku = md5(snd_name), nie md5(poziom+nazwa)")
    finally:
        del bpy.types.Object.rif_placeable


@test
def test_mission_objective_flags_follow_objective_possible():
    """The goal's flags: Visible stays on, Possible is the bit the panel controls.

    MissionFlag_Visible (0x1) is an internal state of the old mission-profile
    system with no in-game effect, so the panel no longer offers it -- the writer
    keeps it set. The Possible box owns MissionFlag_CurrentlyPossible (0x2):
    flags 3 when the goal can be completed, 1 when a switch must send MakePossible
    first. The record stays the 56-byte one.
    """
    objective = load_package_module("rif.chunks.objective")
    assert objective.OBJECTIVE_FLAG_VISIBLE == 0x1
    assert objective.OBJECTIVE_FLAG_POSSIBLE == 0x2
    assert objective.DEFAULT_OBJECTIVE_FLAGS == 3

    for possible, expected in ((True, 3), (False, 1)):
        flags = objective.OBJECTIVE_FLAG_VISIBLE
        if possible:
            flags |= objective.OBJECTIVE_FLAG_POSSIBLE
        chunk = objective.MissionObjectiveStrategyChunk(0, 0, 0, flags=flags)
        payload = chunk.payload()
        assert len(payload) == objective.OBJECTIVE_BYTES, len(payload)
        assert struct.unpack_from("<i", payload, 32)[0] == expected, expected

    for flags in (3, 1):
        record = objective.MissionObjective("Goal", (0, 0, 0), flags=flags).chunk()
        strategy = record.children[1]
        assert struct.unpack_from("<i", strategy.payload(), 32)[0] == flags
    print("    Possible on -> flags 3, off -> flags 1")


@test
def test_mission_objective_collector_reads_objective_possible():
    """The collector writes flags from the Possible box; the old fields keep going.

    A fresh goal has Possible on and writes flags 3 -- the same bytes the old
    fixed flags gave, so an old scene exports identically. Clearing it writes 1.
    Complete Text is no longer drawn (the goal ends the level in the same frame)
    but the stored property is still written, so old scenes do not lose it.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    for cls in (placeables.RIF_SwitchTarget, group):
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        _clear_scene()
        goal = bpy.data.objects.new("Goal", None)
        bpy.context.collection.objects.link(goal)
        goal[placeables.PLACEABLE_PROP] = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.kind = placeables.KIND_MISSION_OBJECTIVE
        assert goal.rif_placeable.objective_possible is True

        operators = load_operators()
        objective, problems = operators._collect_mission_objective(bpy.context, [])
        assert not problems, problems
        payload = objective.chunk().children[1].payload()
        assert struct.unpack_from("<i", payload, 32)[0] == 3

        goal.rif_placeable.objective_complete = 48
        objective, problems = operators._collect_mission_objective(bpy.context, [])
        payload = objective.chunk().children[1].payload()
        assert struct.unpack_from("<i", payload, 24)[0] == 48, \
            "the hidden Complete Text property must still be written"
        goal.rif_placeable.objective_complete = 0

        goal.rif_placeable.objective_possible = False
        objective, problems = operators._collect_mission_objective(bpy.context, [])
        payload = objective.chunk().children[1].payload()
        assert struct.unpack_from("<i", payload, 32)[0] == 1
        print("    collector: Possible on -> 3, off -> 1")
    finally:
        del bpy.types.Object.rif_placeable


@test
def test_mission_objective_possible_off_needs_a_makepossible_switch():
    """A goal that starts not possible is ignored until a switch sends MakePossible.

    The only way out is a request carrying the code bit (`on, code 6` = 13, or
    `on, code 2` = 5), or a lever whose Extra Info has bit 2. Validate Level now
    says so when no switch in the scene does it.
    """
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    for cls in (placeables.RIF_SwitchTarget, group):
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        _clear_scene()
        goal = bpy.data.objects.new("Goal", None)
        bpy.context.collection.objects.link(goal)
        goal[placeables.PLACEABLE_PROP] = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.kind = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.objective_possible = False
        operators = load_operators()
        problems = operators._mission_objective_problems(bpy.context)
        assert problems and "Goal" in problems[0] and "MakePossible" in problems[0], \
            problems

        switch = bpy.data.objects.new("Gate", None)
        bpy.context.collection.objects.link(switch)
        switch[placeables.PLACEABLE_PROP] = placeables.KIND_MULTI_SWITCH
        switch.rif_placeable.kind = placeables.KIND_MULTI_SWITCH
        row = switch.rif_placeable.switch_targets.add()
        row.target_name = "Goal"
        row.target_request = "1"
        problems = operators._mission_objective_problems(bpy.context)
        assert problems, "a plain on cannot make the goal possible"
        row.target_request = "3"
        assert operators._mission_objective_problems(bpy.context), \
            "MakeVisible alone does not make it possible"
        row.target_request = "12"
        assert operators._mission_objective_problems(bpy.context), \
            "an off request is ignored by the objective"
        row.target_request = "13"
        assert not operators._mission_objective_problems(bpy.context)
        row.target_request = "5"
        assert not operators._mission_objective_problems(bpy.context)

        row.target_request = "1"
        lever = bpy.data.objects.new("Lever", None)
        bpy.context.collection.objects.link(lever)
        lever.rif_placed_switch = True
        lever.rif_switch_target = goal
        lever.rif_switch_extra = 0
        assert operators._mission_objective_problems(bpy.context)
        lever.rif_switch_extra = 2
        assert not operators._mission_objective_problems(bpy.context)
        lever.rif_switch_press_state = False
        lever.rif_switch_off_none = True
        assert operators._mission_objective_problems(bpy.context), \
            "a lever that only ever sends off never makes the goal possible"
        print("    Possible off: only MakePossible (5, 13 or a lever) clears the warning")
    finally:
        del bpy.types.Object.rif_placeable


@test
def test_mission_objective_complete_text_is_not_reported():
    """Complete Text is valid now; the old statistics-screen warning is gone."""
    placeables = load_package_module("placeables")
    group = placeables.RIF_PlaceableSettings
    for cls in (placeables.RIF_SwitchTarget, group):
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Object.rif_placeable = bpy.props.PointerProperty(type=group)
    try:
        _clear_scene()
        goal = bpy.data.objects.new("Goal", None)
        bpy.context.collection.objects.link(goal)
        goal[placeables.PLACEABLE_PROP] = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.kind = placeables.KIND_MISSION_OBJECTIVE
        goal.rif_placeable.objective_complete = 48
        operators = load_operators()
        assert not operators._mission_objective_problems(bpy.context), \
            "Complete Text must no longer be reported"
    finally:
        del bpy.types.Object.rif_placeable


# ------------------------------------------------------- animated hierarchies

def _hierarchy_export():
    """Return the add-on's `hierarchy_export` module, from the add-on package."""
    load_operators()
    return sys.modules[f"{PACKAGE_NAME}.hierarchy_export"]


def _key_part(obj, path, keys):
    """Key one property on whole frames, with straight lines between."""
    for frame, value in keys:
        setattr(obj, path, value)
        obj.keyframe_insert(path, frame=frame)
    for curve in _hierarchy_curves(obj):
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR"


def _hierarchy_curves(obj):
    """Return the curves of an object's action in any Blender version."""
    action = obj.animation_data.action
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    return [curve for layer in action.layers for strip in layer.strips
            for bag in strip.channelbags for curve in bag.fcurves]


def _two_sticks(name="sticks"):
    """Return (collection, upper, lower): two sticks, one hung on the other.

    The upper stick turns about its end, 2 m up. The lower one hangs from the
    upper one's free end, 1 m further down, and turns about that end.
    """
    _clear_scene()
    for old in list(bpy.data.collections):
        bpy.data.collections.remove(old)
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = 24, 1.0
    scene.frame_set(1)
    collection = bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    sticks = []
    for part in ("upper", "lower"):
        # 0.1 x 0.06 x 1 m, hanging down from its own origin.
        corners = [(x, y, z) for z in (0.0, -1.0)
                   for x, y in ((-0.05, -0.03), (0.05, -0.03),
                                (0.05, 0.03), (-0.05, 0.03))]
        faces = [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2),
                 (2, 6, 7, 3), (3, 7, 4, 0)]
        mesh = bpy.data.meshes.new(part)
        mesh.from_pydata(corners, [], faces)
        mesh.materials.append(bpy.data.materials.get("sticks.RIM")
                              or bpy.data.materials.new("sticks.RIM"))
        obj = bpy.data.objects.new(part, mesh)
        obj.rotation_mode = "XYZ"
        collection.objects.link(obj)
        sticks.append(obj)
    upper, lower = sticks
    upper.location = (0.0, 0.0, 2.0)
    lower.parent = upper
    lower.location = (0.0, 0.0, -1.0)
    bpy.context.view_layer.update()
    return collection, upper, lower


def _hierarchy_keys(data):
    """Return {part: [(number, sub, ms, [(turn, place, start, flags)])]}."""
    result, names = {}, []
    for ident, start, end in _walk_chunks(data):
        if ident == "OBJHIERD":
            names.append((start, data[start + 4:end].split(b"\0")[0].decode()))
        if ident != "OBANALLS":
            continue
        offset = start + 4
        sequences = []
        for _index in range(struct.unpack_from("<i", data, start)[0]):
            count, number, sub, time_ms = struct.unpack_from("<4i", data, offset)
            offset += 16
            frames = []
            for _frame in range(count):
                record = struct.unpack_from("<4f3iiI", data, offset)
                frames.append((record[:4], record[4:7], record[7], record[8]))
                offset += 36
            sequences.append((number, sub, time_ms, frames))
        assert offset == end, "OBANALLS holds more than its sequences"
        # A part's keys come after its children, so its name is the first one of
        # the smallest OBJCHIER around them.
        owner = min((stop - begin, begin) for kind, begin, stop
                    in _walk_chunks(data)
                    if kind == "OBJCHIER" and begin <= start < stop)[1]
        name = next(label for where, label in names if where > owner)
        result[name] = sequences
    return result


def _bake_file(collection, **settings):
    """Bake a collection; return (bytes, notes, problems)."""
    module = _hierarchy_export()
    builder = sys.modules[f"{PACKAGE_NAME}.rif.builder"]
    parts, sequences, notes, problems = module.bake_hierarchy(
        bpy.context, collection, **settings)
    return (builder.build_rif_hierarchy(collection.name, parts, sequences,
                                        "sticks"), notes, problems)


def _close(found, expected, tolerance=1e-5):
    """True when every number is within the tolerance."""
    return all(abs(a - b) <= tolerance for a, b in zip(found, expected))


@test
def test_hierarchy_keys_bytes():
    """OBANALLS and OBASEQHD match bytes written out by hand."""
    chunks = load_package_module("rif.chunks.hierarchy_anim")
    keys = chunks.HierarchyKeysChunk([
        (7, 1, 1500, [((0.0, 0.0, 0.0, 1.0), (300, -700, 1100), 0, 0),
                      ((0.5, -0.5, 0.5, 0.5), (-1, 0, 2), 65530, 0x80000001)])])
    assert keys.serialize() == bytes.fromhex(
        "4f42414e414c4c53" "68000000"             # OBANALLS, 104 bytes
        "01000000" "02000000" "07000000" "01000000" "dc050000"
        "00000000" "00000000" "00000000" "0000803f"
        "2c010000" "44fdffff" "4c040000" "00000000" "00000000"
        "0000003f" "000000bf" "0000003f" "0000003f"
        "ffffffff" "00000000" "02000000" "faff0000" "01000080")
    header = chunks.HierarchySequenceHeaderChunk(22, 0, "land")
    assert header.serialize() == bytes.fromhex(
        "4f42415345514844" "24000000"             # OBASEQHD, 36 bytes
        "00000100" "16000000" "00000000" "00000000" "6c616e6400000000")


@test
def test_hierarchy_two_sticks():
    """Two sticks come out as one tree with the places worked out by hand."""
    collection, upper, lower = _two_sticks()
    quarter = 1.5707963267948966
    _key_part(upper, "rotation_euler", [(1, (0, 0, 0)), (25, (quarter, 0, 0))])
    _key_part(lower, "rotation_euler", [(1, (0, 0, 0)), (25, (0, 0, quarter))])
    data, notes, problems = _bake_file(collection)
    assert not problems, problems

    order = [ident for ident, _start, _end in _walk_chunks(data)]
    assert order[0] == "REBINFF2" and order[1] == "RIFVERIN", order
    assert order.count("RBOBJECT") == 2 and order.count("REBSHAPE") == 2
    assert "SHPVTINT" not in order, "a moving model must not have baked light"
    for header in _all_chunk_payloads(data, "SHPHEAD1"):
        assert struct.unpack_from("<i", header, 0)[0] == 0, "shape flags"
    tail = order[order.index("OBJCHIER"):]
    assert tail == ["OBJCHIER", "OBJCHIER", "OBJHIERD", "OBJCHIER", "OBJHIERD",
                    "OBANALLS", "OBANALLS", "OBHIERNM", "OBANSEQS", "OBANSEQC",
                    "OBASEQHD"], tail
    assert _chunk_payload(data, "OBHIERNM") == b"sticks\0\0"

    keys = _hierarchy_keys(data)
    half = 0.7071067811865476
    ((number, sub, time_ms, top),) = keys["upper"]
    assert (number, sub, time_ms) == (0, 0, 1000), (number, sub, time_ms)
    # The first part: 2 m up is y = -2000 in the file, and the quarter turn
    # about X from Blender's axes to the file's comes before its own.
    assert top[0][1] == (0, -2000, 0) and top[-1][1] == (0, -2000, 0), top
    assert _close(top[0][0], (half, 0, 0, half)), top[0]
    assert _close(top[-1][0], (1, 0, 0, 0)), top[-1]
    assert (top[0][2], top[-1][2]) == (0, 65530), "it holds its last pose"

    # The second part is measured inside the first, in the parts' own axes.
    ((_number, _sub, _time, low),) = keys["lower"]
    assert low[0][1] == (0, 0, -1000) and low[-1][1] == (0, 0, -1000), low
    assert _close(low[0][0], (0, 0, 0, 1)), low[0]
    assert _close(low[-1][0], (0, 0, half, half)), low[-1]
    # The vertices too: 1 m down is z = -1000, not the file's y.
    vertices = _chunk_payload(data, "SHPRAWVT")
    assert struct.unpack_from("<3i", vertices, 0) == (-50, -30, 0)
    assert struct.unpack_from("<3i", vertices, 48) == (-50, -30, -1000)
    print(f"    {notes[0]}")


@test
def test_hierarchy_loop_leaves_its_end_out():
    """A movement that ends as it began goes round; any other holds."""
    collection, upper, _lower = _two_sticks()
    _key_part(upper, "rotation_euler",
              [(1, (0, 0, 0)), (13, (0.5, 0, 0)), (25, (0, 0, 0))])
    for loop, last in (("AUTO", None), ("NEVER", 65530)):
        data, _notes, _problems = _bake_file(collection, loop=loop)
        starts = [frame[2] for frame in _hierarchy_keys(data)["upper"][0][3]]
        assert starts[0] == 0 and 32768 in starts or last, starts
        assert (starts[-1] == last) if last else (starts[-1] < 65530), starts
        # A part that never moves keeps one key in a loop, two when it holds.
        still = _hierarchy_keys(data)["lower"][0][3]
        assert len(still) == (2 if last else 1), still


@test
def test_hierarchy_follows_what_drives_a_part():
    """Keys, a constraint and a driver that move a part alike give equal bytes."""
    results = []
    for way in ("keys", "constraint", "driver"):
        collection, upper, lower = _two_sticks()
        rig = bpy.data.objects.new("rig", None)
        bpy.context.scene.collection.objects.link(rig)
        rig.location = lower.location
        moved = lower if way == "keys" else rig
        _key_part(moved, "location", [(1, (0, 0, -1)), (25, (0.4, 0, -1))])
        if way == "constraint":
            lower.location = (0, 0, 0)
            follow = lower.constraints.new("COPY_LOCATION")
            follow.target = rig
            follow.owner_space = follow.target_space = "LOCAL"
        elif way == "driver":
            driver = lower.driver_add("location", 0).driver
            driver.type = "AVERAGE"
            variable = driver.variables.new()
            variable.targets[0].id = rig
            variable.targets[0].data_path = "location.x"
        data, _notes, problems = _bake_file(collection)
        assert not problems, (way, problems)
        results.append(_hierarchy_keys(data))
        last = results[-1]["lower"][0][3][-1]
        assert last[1] == (400, 0, -1000), (way, last)
    assert results[0] == results[1] == results[2], "the three ways differ"


@test
def test_hierarchy_parent_size_is_not_lost():
    """A child of a part twice the size is as far away as it looks."""
    collection, upper, lower = _two_sticks()
    upper.scale = (2.0, 2.0, 2.0)
    data, _notes, problems = _bake_file(collection, mode="SCENE")
    assert not problems, problems
    assert _hierarchy_keys(data)["lower"][0][3][0][1] == (0, 0, -2000)
    for vertices in _all_chunk_payloads(data, "SHPRAWVT"):
        assert struct.unpack_from("<3i", vertices, 48) == (-100, -60, -2000)


@test
def test_hierarchy_tracks_are_sequences():
    """Each track name is a sequence, and a part without the track stands still."""
    collection, upper, lower = _two_sticks()
    for obj, name, angle in ((upper, "seq3_sub1", 0.5), (upper, "wave", 0.9),
                             (lower, "seq3_sub1", 0.7)):
        _key_part(obj, "rotation_euler", [(1, (0, 0, 0)), (11, (angle, 0, 0))])
        action = obj.animation_data.action
        obj.animation_data.action = None
        track = obj.animation_data.nla_tracks.new()
        track.name = name
        track.strips.new(name, 1, action)
        obj.rotation_euler = (0, 0, 0)
    data, _notes, problems = _bake_file(collection)
    keys = _hierarchy_keys(data)
    assert [entry[:2] for entry in keys["upper"]] == [(0, 0), (3, 1)], keys
    assert [entry[:2] for entry in keys["lower"]] == [(0, 0), (3, 1)], keys
    names = [payload[16:].split(b"\0")[0]
             for payload in _all_chunk_payloads(data, "OBASEQHD")]
    assert names == [b"wave", b"seq3_sub1"], names
    from math import sin
    still = keys["lower"][0][3]
    assert all(_close(frame[0], (0, 0, 0, 1)) for frame in still), still
    assert _close(keys["lower"][1][3][-1][0], (sin(0.35), 0, 0,
                                               (1 - sin(0.35) ** 2) ** 0.5))
    assert len(problems) == 1 and "'lower'" in problems[0], problems


@test
def test_hierarchy_long_turn_keeps_its_way():
    """270 degrees between two keys stays 270, in steps under half a circle."""
    keyframes = load_package_module("rif.keyframes")
    collection, upper, lower = _two_sticks()
    _key_part(lower, "rotation_euler",
              [(1, (0, 0, 0)), (25, (0, 0, 4.71238898038469))])
    data, _notes, problems = _bake_file(collection)
    assert not problems, problems
    frames = _hierarchy_keys(data)["lower"][0][3]
    steps = [keyframes.turn_between(a[0], b[0])
             for a, b in zip(frames, frames[1:])]
    assert max(steps) < 180.0 and abs(sum(steps) - 270.0) < 0.1, steps


@test
def test_hierarchy_spin_never_leaves_half_a_turn():
    """A steady full turn from a tilted start keeps its keys well under 180."""
    keyframes = load_package_module("rif.keyframes")
    from mathutils import Quaternion
    tilt = Quaternion((1.0, 0.0, 0.0), 0.5)
    for steps in (24, 25, 30, 60, -24, -60):
        samples = []
        way, steps = 1 if steps > 0 else -1, abs(steps)
        for step in range(steps + 1):
            turn = tilt @ Quaternion((0.0, 0.0, 1.0),
                                     way * 6.283185307179586 * step / steps)
            samples.append((step / steps, (0.0, 0.0, 0.0),
                            (turn.x, turn.y, turn.z, turn.w)))
        frames = keyframes.frames_from_samples(samples, True)
        turns = [frame[0] for frame in frames] + [frames[0][0]]
        gaps = [keyframes.turn_between(a, b) for a, b in zip(turns, turns[1:])]
        assert max(gaps) < 121.0, (steps, gaps)
        assert abs(sum(gaps) - 360.0) < 0.1, (steps, gaps)
        assert len(frames) < 6, (steps, len(frames))


@test
def test_hierarchy_radius_reaches_from_the_hinge():
    """The radius of a shape is measured from its origin, not its middle."""
    collection, _upper, _lower = _two_sticks()
    data, _notes, _problems = _bake_file(collection)
    # The stick hangs 1 m down from its hinge and is 0.1 x 0.06 m wide.
    reach = (50 ** 2 + 30 ** 2 + 1000 ** 2) ** 0.5
    headers = _all_chunk_payloads(data, "SHPHEAD1")
    assert len(headers) == 2, len(headers)
    for header in headers:
        assert abs(struct.unpack_from("<f", header, 32)[0] - reach) < 0.01
    for centre in _all_chunk_payloads(data, "SHPCENTR"):
        assert abs(struct.unpack_from("<f", centre, 12)[0] - reach) < 0.01


@test
def test_piece_radius_reaches_from_its_origin():
    """A piece that hangs from its origin has the radius measured from there."""
    collection, upper, lower = _two_sticks()
    upper.rif_fragments = True
    chunk = sys.modules[f"{PACKAGE_NAME}.rif.builder"]._fragments_for(upper)
    reach = (50 ** 2 + 30 ** 2 + 1000 ** 2) ** 0.5
    (header,) = _all_chunk_payloads(chunk.serialize(), "SUBSHPHD")
    assert abs(struct.unpack_from("<f", header, 16)[0] - reach) < 0.01


@test
def test_hierarchy_finds_every_rig():
    """What moves a part through a pole, a bone list or a path is found."""
    module = _hierarchy_export()
    collection, upper, lower = _two_sticks()
    scene = bpy.context.scene

    def helper(name, data=None):
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        obj.keyframe_insert("location", frame=1)
        return obj

    upper.constraints.new("IK").pole_target = helper("pole")
    upper.constraints.new("ARMATURE").targets.new().target = helper(
        "bones", bpy.data.armatures.new("bones"))
    curve = bpy.data.curves.new("path", "CURVE")
    curve.keyframe_insert("eval_time", frame=1)
    lower.constraints.new("FOLLOW_PATH").target = helper("track", curve)
    found = {owner.name for owner in module._animated_owners(
        module.hierarchy_parts(collection))}
    assert found == {"pole", "bones", "path", "track"}, found


@test
def test_hierarchy_path_plays_its_own_track():
    """A part on a path moves only in the sequence whose track moves it."""
    collection, upper, lower = _two_sticks()
    curve = bpy.data.curves.new("path", "CURVE")
    curve.dimensions, curve.use_path, curve.path_duration = "3D", True, 100
    points = curve.splines.new("POLY").points
    points.add(1)
    points[1].co = (1.0, 0.0, 0.0, 1.0)
    path = bpy.data.objects.new("path", curve)
    bpy.context.scene.collection.objects.link(path)
    upper.location = (0.0, 0.0, 0.0)
    upper.constraints.new("FOLLOW_PATH").target = path
    for name, end in (("seq0_sub0", 100.0), ("seq1_sub0", 50.0)):
        for frame, value in ((1, 0.0), (11, end)):
            curve.eval_time = value
            curve.keyframe_insert("eval_time", frame=frame)
        action = curve.animation_data.action
        curve.animation_data.action = None
        track = curve.animation_data.nla_tracks.new()
        track.name = name
        track.strips.new(name, 1, action)
    data, _notes, _problems = _bake_file(collection)
    keys = _hierarchy_keys(data)["upper"]
    assert [entry[3][-1][1][0] for entry in keys] == [1000, 500], keys


@test
def test_hierarchy_names_an_action_left_off_the_tracks():
    """With tracks present, an action that is on none of them is reported."""
    collection, upper, lower = _two_sticks()
    _key_part(upper, "rotation_euler", [(1, (0, 0, 0)), (11, (0.5, 0, 0))])
    action = upper.animation_data.action
    upper.animation_data.action = None
    track = upper.animation_data.nla_tracks.new()
    track.name = "seq0_sub0"
    track.strips.new("seq0_sub0", 1, action)
    _data, _notes, problems = _bake_file(collection)
    assert not problems, problems
    _key_part(lower, "rotation_euler", [(1, (0, 0, 0)), (11, (0.5, 0, 0))])
    _data, _notes, problems = _bake_file(collection)
    assert len(problems) == 1 and "'lower' has an action" in problems[0], problems


@test
def test_hierarchy_refuses_a_mirrored_part():
    """A mirrored part would show its inside, so it is refused by name."""
    collection, _upper, lower = _two_sticks()
    lower.scale = (-1.0, 1.0, 1.0)
    try:
        _bake_file(collection)
    except ValueError as exc:
        assert "'lower' is mirrored" in str(exc), exc
    else:
        raise AssertionError("a mirrored part went through")


@test
def test_hierarchy_key_between_frames_is_kept():
    """The tip of a movement keyed between two frames is not cut off."""
    collection, _upper, lower = _two_sticks()
    _key_part(lower, "location",
              [(1, (0, 0, -1)), (7.5, (0.3, 0, -1)), (25, (0, 0, -1))])
    data, _notes, _problems = _bake_file(collection)
    frames = _hierarchy_keys(data)["lower"][0][3]
    assert (300, 0, -1000) in [frame[1] for frame in frames], frames
    assert [frame[2] for frame in frames] == [0, round(6.5 / 24 * 65536)], frames


@test
def test_hierarchy_thinning_stays_within_its_limits():
    """Dropped samples are still where the keys around them draw the part."""
    from math import cos, sin
    keyframes = load_package_module("rif.keyframes")
    samples = []
    for step in range(121):
        when = step / 120.0
        angle = 2.0 * sin(when * 6.0)
        samples.append((when, (900.0 * sin(when * 4.0), 40.0 * when, 0.0),
                        (sin(angle / 2), 0.0, 0.0, cos(angle / 2))))
    kept = keyframes.thin_samples(samples, keep=(17,))
    assert samples[17] in kept and len(kept) < len(samples), len(kept)
    for sample in samples:
        before = max((key for key in kept if key[0] <= sample[0]),
                     key=lambda key: key[0])
        after = min((key for key in kept if key[0] >= sample[0]),
                    key=lambda key: key[0])
        assert keyframes._miss(sample, before, after) <= 1.0, sample
    print(f"    {len(samples)} samples, {len(kept)} keys")


@test
def test_hierarchy_export_leaves_the_scene_alone():
    """Frame, action, mute and pose are the same after a bake, and a failed one."""
    collection, upper, lower = _two_sticks()
    _key_part(upper, "location", [(1, (0, 0, 2)), (30, (0, 0, 3))])
    walk = upper.animation_data.action
    for name in ("seq0_sub0", "seq1_sub0"):
        track = upper.animation_data.nla_tracks.new()
        track.name = name
        track.strips.new(name, 1, walk)
    upper.animation_data.nla_tracks[0].mute = True
    lower.rotation_euler = (0.1, 0.2, 0.3)
    scene = bpy.context.scene
    scene.frame_set(12, subframe=0.25)

    def state():
        data = upper.animation_data
        return (scene.frame_current, round(scene.frame_subframe, 4),
                data.action, [(t.mute, t.is_solo) for t in data.nla_tracks],
                [round(v, 5) for v in (*upper.location, *lower.rotation_euler)])

    before = state()
    _bake_file(collection)
    assert state() == before, (before, state())
    scene.render.fps, saved = 1, scene.render.fps
    track = upper.animation_data.nla_tracks[1]
    track.strips[0].frame_end = 200
    before = state()
    try:
        _bake_file(collection)
        raise AssertionError("a movement of over 65 seconds was accepted")
    except ValueError as exc:
        assert "'seq1_sub0'" in str(exc), exc
    finally:
        scene.render.fps = saved
    assert state() == before, (before, state())


@test
def test_hierarchy_puts_back_every_keyed_value():
    """A keyed influence or property does not leak, nor stay after export."""
    collection, upper, lower = _two_sticks()
    goal = bpy.data.objects.new("goal", None)
    goal.location = (1.0, 0.0, 2.0)
    bpy.context.scene.collection.objects.link(goal)
    pull = upper.constraints.new("COPY_LOCATION")
    pull.name, pull.target, pull.influence = "a.pull", goal, 0.0
    upper["power"] = 0.25
    for frame, value in ((1, 0.0), (11, 1.0)):
        pull.influence, upper["power"] = value, value
        pull.keyframe_insert("influence", frame=frame)
        upper.keyframe_insert('["power"]', frame=frame)
    action = upper.animation_data.action
    upper.animation_data.action = None
    track = upper.animation_data.nla_tracks.new()
    track.name = "seq0_sub0"
    track.strips.new("seq0_sub0", 1, action)
    track.mute = True
    pull.influence, upper["power"] = 0.0, 0.25
    _key_part(lower, "rotation_euler", [(1, (0, 0, 0)), (11, (0.5, 0, 0))])
    action = lower.animation_data.action
    lower.animation_data.action = None
    track = lower.animation_data.nla_tracks.new()
    track.name = "seq1_sub0"
    track.strips.new("seq1_sub0", 1, action)
    data, _notes, _problems = _bake_file(collection)
    first, second = _hierarchy_keys(data)["upper"]
    assert first[3][-1][1][0] == 1000, first
    assert {frame[1][0] for frame in second[3]} == {0}, second
    assert (pull.influence, upper["power"]) == (0.0, 0.25), (
        pull.influence, upper["power"])


@test
def test_hierarchy_refuses_one_number_for_two_tracks():
    """seq1_sub0 and seq01_sub0 are the same sequence to the game."""
    collection, upper, _lower = _two_sticks()
    for name in ("seq1_sub0", "seq01_sub0"):
        _key_part(upper, "rotation_euler", [(1, (0, 0, 0)), (11, (0.5, 0, 0))])
        action = upper.animation_data.action
        upper.animation_data.action = None
        track = upper.animation_data.nla_tracks.new()
        track.name = name
        track.strips.new(name, 1, action)
    try:
        _bake_file(collection)
    except ValueError as exc:
        assert "'seq1_sub0' and 'seq01_sub0'" in str(exc), exc
    else:
        raise AssertionError("two tracks went out under one number")


@test
def test_hierarchy_refuses_a_name_longer_than_the_game_holds():
    """49 letters fit the game's 50 bytes. One more writes past them."""
    module = _hierarchy_export()
    builder = sys.modules[f"{PACKAGE_NAME}.rif.builder"]
    collection, _upper, lower = _two_sticks()

    def build(part, model, file_name):
        lower["avp_tag"] = part
        parts, sequences, _notes, _problems = module.bake_hierarchy(
            bpy.context, collection)
        return builder.build_rif_hierarchy(model, parts, sequences, file_name)

    fits, too_long = "x" * 49, "y" * 50
    data = build(fits, fits, fits)
    for ident, skip in (("OBJHEAD1", 60), ("OBHIERNM", 0), ("RIFFNAME", 0)):
        names = [payload[skip:].split(b"\0")[0]
                 for payload in _all_chunk_payloads(data, ident)]
        assert fits.encode() in names, (ident, names)
    for names in ((too_long, "a", "b"), ("a", too_long, "b"),
                  ("a", "b", too_long)):
        try:
            build(*names)
        except ValueError as exc:
            assert "50 letters long" in str(exc), exc
        else:
            raise AssertionError(f"a name of 50 letters went through: {names}")


@test
def test_a_piece_without_a_material_is_named():
    """Its faces have no texture of their own, and the export says which."""
    module = _hierarchy_export()
    collection, upper, lower = _two_sticks()
    problems = module.bake_hierarchy(bpy.context, collection)[3]
    assert not problems, problems
    upper.data.materials.clear()
    lower.data.materials[0] = None
    problems = module.bake_hierarchy(bpy.context, collection)[3]
    assert len(problems) == 2, problems
    for name, problem in zip(("lower", "upper"), problems):
        assert problem.startswith(f"{name!r} has faces without a material"), (
            problems)


@test
def test_the_camera_part_is_measured_as_the_game_reads_it():
    """The game reads the place of "Camera Root" without the turn above it."""
    from math import pi
    module = _hierarchy_export()
    collection, upper, _lower = _two_sticks()
    camera = bpy.data.objects.new("Camera Root", None)
    collection.objects.link(camera)
    camera.parent = upper
    camera.location = (0.0, 0.0, 0.252)
    bpy.context.view_layer.update()
    sequences = module.bake_hierarchy(bpy.context, collection)[1]
    turn, place, _start, _flags = sequences[0]["frames"]["Camera Root"][0]
    # 252 mm up in Blender is 252 mm against the file's y, which points down.
    assert place == (0, -252, 0), place
    assert _close(turn, (0.7071068, 0.0, 0.0, 0.7071068)), turn
    # A model opened from a file has its first part turned into the file's
    # axes already, and its camera part reads as it did.
    upper.rotation_euler = (-pi / 2.0, 0.0, 0.0)
    camera.location = (0.0, 0.252, 0.0)
    bpy.context.view_layer.update()
    sequences = module.bake_hierarchy(bpy.context, collection)[1]
    turn, place, _start, _flags = sequences[0]["frames"]["Camera Root"][0]
    assert place == (0, 252, 0), place
    assert _close(turn, (0.0, 0.0, 0.0, 1.0)), turn


@test
def test_hierarchy_puts_back_a_property_with_a_bracket_in_its_name():
    """The path of a custom property is cut where its name begins."""
    module = _hierarchy_export()
    _collection, upper, _lower = _two_sticks()
    names = ('a[b', 'a["b', "a]b", "a[", 'a"]')
    for name in names:
        upper[name] = 1.0
        upper.keyframe_insert(f'["{bpy.utils.escape_identifier(name)}"]',
                              frame=1)
        upper[name] = 0.5
    pose = module._read_pose(upper)
    for name in names:
        upper[name] = 0.0
    module._write_pose(upper, pose)
    assert [upper[name] for name in names] == [0.5] * len(names)


@test
def test_hierarchy_refuses_what_the_game_cannot_load():
    """Two roots, a repeated name, a hidden part: each is refused by name."""
    module = _hierarchy_export()

    def refusal(collection):
        try:
            module.bake_hierarchy(bpy.context, collection)
        except ValueError as exc:
            return str(exc)
        raise AssertionError("it was accepted")

    collection, _upper, lower = _two_sticks()
    lower.parent = None
    assert "exactly one part" in refusal(collection)
    collection, _upper, lower = _two_sticks()
    lower["avp_tag"] = "UPPER"
    assert "both the part" in refusal(collection)
    collection, _upper, lower = _two_sticks()
    lower.hide_viewport = True
    assert "'lower' is disabled" in refusal(collection)
    collection, _upper, lower = _two_sticks()
    collection.hide_viewport = True
    assert "'lower' is disabled" in refusal(collection)
    collection, _upper, lower = _two_sticks()
    lower.modifiers.new("bend", "ARMATURE")
    assert "bent by an armature" in refusal(collection)
    collection, _upper, lower = _two_sticks()
    _key_part(lower, "hide_viewport", [(1, False), (11, True)])
    lower.hide_viewport = False
    assert "disabled in the viewport by a key" in refusal(collection)
    collection, _upper, lower = _two_sticks("st\u0142up")
    assert "cannot hold" in refusal(collection)
    empty = bpy.data.collections.new("nothing")
    assert "nothing to export" in refusal(empty)


@test
def test_hierarchy_says_what_is_left_out():
    """Shape keys, a modifier and a keyed hide are each named; the eye is not."""
    collection, upper, lower = _two_sticks()
    upper.shape_key_add(name="Basis")
    lower.modifiers.new("smooth", "SUBSURF")
    lower.keyframe_insert("hide_render", frame=5)
    upper.hide_set(True)
    _data, _notes, problems = _bake_file(collection)
    assert len(problems) == 3, problems
    assert "(smooth)" in problems[0], problems
    assert "'lower' is hidden or coloured" in problems[1], problems
    assert "'upper' has shape keys" in problems[2], problems


@test
def test_hierarchy_parts_on_bones():
    """Pieces that follow the bones of a rig outside the collection come out."""
    from math import cos, sin
    collection, upper, lower = _two_sticks()
    armature = bpy.data.armatures.new("rig")
    rig = bpy.data.objects.new("rig", armature)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    first = armature.edit_bones.new("a")
    first.head, first.tail = (0, 0, 0), (0, 0, 1)
    second = armature.edit_bones.new("b")
    second.head, second.tail, second.parent = (0, 0, 1), (0, 0, 2), first
    bpy.ops.object.mode_set(mode="OBJECT")
    for part, bone in ((upper, "a"), (lower, "b")):
        follow = part.constraints.new("COPY_TRANSFORMS")
        follow.target, follow.subtarget = rig, bone
    pose = rig.pose.bones["b"]
    pose.rotation_mode = "XYZ"
    for name, angle in (("seq0_sub0", 0.5), ("seq1_sub0", 1.0)):
        for frame, value in ((1, 0.0), (11, angle)):
            pose.rotation_euler = (value, 0, 0)
            pose.keyframe_insert("rotation_euler", frame=frame)
        action = rig.animation_data.action
        rig.animation_data.action = None
        track = rig.animation_data.nla_tracks.new()
        track.name = name
        track.strips.new(name, 1, action)
    data, _notes, problems = _bake_file(collection)
    assert not problems, problems
    # A bone points along its own Y, so the second starts 1 m along that, and
    # turns about its own X by the angle that was keyed.
    for entry, angle in zip(_hierarchy_keys(data)["lower"], (0.5, 1.0)):
        for frame, turn in ((entry[3][0], 0.0), (entry[3][-1], angle)):
            assert frame[1] == (0, 1000, 0), frame
            assert _close(frame[0], (sin(turn / 2), 0, 0, cos(turn / 2))), frame


@test
def test_hierarchy_baked_physics():
    """A stick that falls in a baked simulation falls as far in the file."""
    collection, upper, lower = _two_sticks()
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end, saved = 1, 13, scene.frame_end
    try:
        bpy.context.view_layer.objects.active = lower
        bpy.ops.rigidbody.world_add()
        bpy.ops.rigidbody.object_add()
        lower.rigid_body.linear_damping = 0.0
        scene.rigidbody_world.point_cache.frame_start = 1
        scene.rigidbody_world.point_cache.frame_end = 13
        bpy.ops.ptcache.bake_all(bake=True)
        data, _notes, problems = _bake_file(collection, mode="SCENE",
                                            loop="NEVER")
        assert not problems, problems
        frames = _hierarchy_keys(data)["lower"][0][3]
        fallen = frames[0][1][2] - frames[-1][1][2]
        # Half a second of free fall is 1226 mm. The solver takes 10 steps a
        # frame and moves after it speeds up, which adds one part in 120.
        assert abs(fallen - 1226) < 25, (fallen, frames)
        assert frames[-1][2] == 65530, frames[-1]
        print(f"    fell {fallen} mm in half a second, {len(frames)} keys")
    finally:
        if scene.rigidbody_world is not None:
            bpy.ops.ptcache.free_bake_all()
            bpy.ops.rigidbody.world_remove()
        scene.frame_end = saved


@test
def test_hierarchy_empty_carries_its_children():
    """An empty between two parts keeps its keys and writes no shape."""
    collection, upper, lower = _two_sticks()
    joint = bpy.data.objects.new("joint", None)
    collection.objects.link(joint)
    joint.parent = upper
    joint.location = (0, 0, -1)
    lower.parent = joint
    lower.location = (0, 0, 0)
    data, _notes, problems = _bake_file(collection, mode="SCENE")
    assert not problems, problems
    keys = _hierarchy_keys(data)
    assert set(keys) == {"upper", "joint", "lower"}, set(keys)
    assert keys["joint"][0][3][0][1] == (0, 0, -1000)
    assert keys["lower"][0][3][0][1] == (0, 0, 0)
    assert len(_all_chunk_payloads(data, "RBOBJECT")) == 2

@test
def test_the_player_start_keeps_its_heading_and_no_tilt():
    """AVPSTART's matrix turns with the marker, about the vertical only.

    The third row is where the player looks, in the file's axes (x right, y
    down, z forward). A quarter turn to the left looks along Blender's -X.
    """
    operators = load_operators()
    _clear_scene()
    room = _make_cube()
    start = bpy.data.objects.new("Start", None)
    start[operators.MARKER_PROP] = operators.PLAYER_START_MARKER
    bpy.context.collection.objects.link(start)

    def matrix(turn):
        """Return AVPSTART's nine numbers with the marker turned like this."""
        start.rotation_euler = turn
        bpy.context.view_layer.update()
        data = build_rif_level(
            [room], "lvl", player_start=(0.0, 0.0, 0.0),
            player_orientation=operators._resolve_player_orientation(
                bpy.context))
        at, _size = _find_chunk(data, "AVPSTART")
        return [round(_read_i32(data, at + 24 + 4 * i) / 65536.0, 3) + 0.0
                for i in range(9)]

    identity = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
    quarter = 1.5707963
    assert matrix((0.0, 0.0, 0.0)) == identity
    assert matrix((quarter, 0.0, 0.0)) == identity, "a tipped arrow tilts"
    turned = matrix((0.0, 0.0, quarter))
    print(f"    a quarter turn: {turned}")
    assert turned[6:] == [-1.0, 0.0, 0.0], turned
    assert turned[3:6] == [0.0, 1.0, 0.0], turned


# ------------------------------------------------ convert to AvP objects

def _load_convert():
    """Return the add-on's `convert` module, with the properties it fills in."""
    import importlib

    operators = load_operators()
    for name in ("rif_module_airduct", "rif_module_stairs", "rif_module_sky",
                 "rif_module_fog"):
        if not hasattr(bpy.types.Object, name):
            setattr(bpy.types.Object, name,
                    bpy.props.BoolProperty(default=False))
    return importlib.import_module(f"{operators.__package__}.convert")


def _opened_cube(name, **props):
    """Return a cube carrying the Custom Properties BlendRIF would leave."""
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    obj = bpy.context.active_object
    obj.name = name
    for key, value in props.items():
        obj[key] = value
    return obj


@test
def test_convert_tells_modules_from_placed_objects_and_loose_shapes():
    """Bit 0x400 of OBJHEAD1's flags is a placed object; without it, a module.

    The game asks for that bit alone, so an object with no bit at all is a
    module to it. A loose piece has the flags of the object it belongs to, so
    its type has to be asked first. A mesh of the user's own has no `avp_`
    property and stays.
    """
    convert = _load_convert()
    _clear_scene()
    room = _opened_cube("Lvl_Room", avp_obj_flags=0x300, avp_tag="Room",
                        avp_mod_flags=-0x80000000 | 0x20000000)
    crate = _opened_cube("Lvl_Crate", avp_obj_flags=0x500, avp_tag="Crate")
    bare = _opened_cube("Lvl_Bare", avp_obj_flags=0, avp_tag="Bare")
    piece = _opened_cube("Lvl_Room_frag0", avp_obj_flags=0x300,
                         avp_tag="Room_frag0", avp_type="fragment")
    leaf = _opened_cube("Lvl_Room_morph0", avp_tag="Room_morph0",
                        avp_type="morph")
    own = _opened_cube("Own")
    chosen = _opened_cube("Lvl_Chosen", avp_obj_flags=0x300)
    chosen.rif_object_type = "NO_EXPORT"

    done, names_kept, waiting = convert.convert_objects(
        list(bpy.context.scene.objects))
    assert room.rif_object_type == "MODULE" and room.name == "Room"
    assert room.rif_module_airduct and room.rif_module_sky
    assert not room.rif_module_stairs and not room.rif_module_fog
    assert crate.rif_object_type == "SIMPLE_OBJECT", crate.rif_object_type
    assert bare.rif_object_type == "MODULE", bare.rif_object_type
    assert piece.rif_object_type == leaf.rif_object_type == "NO_EXPORT"
    assert not own.is_property_set("rif_object_type") and own.name == "Own"
    assert chosen.rif_object_type == "NO_EXPORT", "a chosen type was replaced"
    assert dict(done) == {"MODULE": 2, "SIMPLE_OBJECT": 1, "NO_EXPORT": 3}, done
    assert not names_kept and not waiting, (names_kept, waiting)
    print(f"    {dict(done)}")


def _object_flags(data):
    """Return `{name: flags}` from every OBJHEAD1."""
    found = {}
    at = data.find(b"OBJHEAD1")
    while at >= 0:
        size = _read_i32(data, at + 8)
        name = data[at + 72:at + size].split(b"\0")[0].decode("ascii")
        found[name] = _read_i32(data, at + 12)
        at = data.find(b"OBJHEAD1", at + size)
    return found


@test
def test_converted_objects_keep_who_gets_them():
    """An object goes out with the flags it came with.

    0x43FC00 leaves an object out at one difficulty, and the usual number
    would put it in every game. A module that came with 0 keeps 0, and it is
    written as a module, with no strategy of a placed object. Flags that no
    longer fit the type are not used.
    """
    convert = _load_convert()
    _clear_scene()
    room = _opened_cube("Lvl_Room", avp_obj_flags=0x300, avp_tag="Room")
    rack = _opened_cube("Lvl_Rack", avp_obj_flags=0x43FC00, avp_tag="Rack")
    unused = _opened_cube("Lvl_Unused", avp_obj_flags=0, avp_tag="Unused")
    changed = _opened_cube("Lvl_Changed", avp_obj_flags=0x200,
                           avp_tag="Changed")
    own = _opened_cube("Own")
    objects = [room, rack, unused, changed, own]
    convert.convert_objects(objects)
    changed.rif_object_type = own.rif_object_type = "SIMPLE_OBJECT"
    data = build_rif_level(objects, "lvl")
    flags = _object_flags(data)
    assert flags == {"Room": 0x300, "Rack": 0x43FC00, "Unused": 0,
                     "Changed": 0xFC00, "Own": 0xFC00}, flags
    # One strategy for each of the three placed objects, none for the modules.
    assert data.count(b"AVPSTRAT") == 3, data.count(b"AVPSTRAT")


@test
def test_the_floor_of_a_room_from_a_file_is_not_turned():
    """The lowest face of an opened room keeps the way it looks.

    A room drawn in Blender still gets its floor turned up.
    """
    convert = _load_convert()

    def upward(room):
        """Return how many faces of the exported room look up (-Y in the file)."""
        data = build_rif_level([room], "lvl", include_prelight=False)
        at, size = _find_chunk(data, "SHPPNORM")
        return sum(struct.unpack_from("<3f", data, offset)[1] < -0.9
                   for offset in range(at + 12, at + size, 12))

    found = {}
    for name, props in (("Drawn", {}), ("Lvl_Opened", {"avp_obj_flags": 0x200})):
        _clear_scene()
        room = _opened_cube(name, **props)
        # A box seen from inside, but for the floor, which looks down.
        room.data.transform(Matrix.Scale(8.0, 4))
        room.data.flip_normals()
        for face in room.data.polygons:
            if face.center.z < -1.0:
                face.flip()
        room.data.update()
        convert.convert_objects([room])
        found[name] = upward(room)
    assert found["Drawn"] > 0 and found["Lvl_Opened"] == 0, found


@test
def test_convert_keeps_the_brightness_and_reach_of_a_light():
    """A converted light exports the numbers its Custom Properties came with.

    BlendRIF sets 100 W for full brightness (65536) and keeps the reach as the
    cut-off distance. The two lamps share their data, which is scaled once.
    """
    convert = _load_convert()
    operators = load_operators()
    _clear_scene()
    data = bpy.data.lights.new("Lvl_light", "POINT")
    data.energy = 28446 / 65536.0 * 100.0
    data.cutoff_distance = 6.9
    for name in ("Lvl_light_000", "Lvl_light_001"):
        lamp = bpy.data.objects.new(name, data)
        lamp["avp_type"] = "light"
        bpy.context.collection.objects.link(lamp)
    before, _skipped, _dark = operators._collect_scene_lights(bpy.context, 25.0)
    assert before[0]["brightness"] < 4100 and before[0]["range"] == 25000, before

    for _press in range(2):
        convert.convert_objects(list(bpy.context.scene.objects))
        lights, _skipped, _dark = operators._collect_scene_lights(
            bpy.context, 25.0)
        assert [(light["brightness"], light["range"]) for light in lights] \
            == [(28446, 6900)] * 2, lights
    print(f"    {before[0]['brightness']} -> {lights[0]['brightness']}")


@test
def test_a_converted_light_keeps_its_flags():
    """A light from a file keeps its flags, and 0x40 keeps it off the walls.

    0x10 lets a light reach moving things. A lamp placed in Blender gets it, a
    light that came without it does not.
    """
    convert = _load_convert()
    operators = load_operators()
    _clear_scene()
    cube = _make_cube()
    for name, flags in (("Lvl_baked", 0x01), ("Lvl_live", 0x51), ("Own", None)):
        lamp = bpy.data.objects.new(name, bpy.data.lights.new(name, "POINT"))
        lamp.data.energy = 100.0
        lamp.data.cutoff_distance = 20.0
        lamp.location = (0.0, 0.0, 4.0)
        if flags is not None:
            lamp["avp_type"] = "light"
            lamp["avp_engine_flags"] = 0x800
            lamp["avp_local_flags"] = flags
        bpy.context.collection.objects.link(lamp)
    bpy.context.view_layer.update()
    convert.convert_objects(list(bpy.context.scene.objects))
    lights, _skipped, _dark = operators._collect_scene_lights(bpy.context, 25.0)
    data = build_rif_level([cube], "lvl", lights=lights,
                           emit_runtime_lights=True)
    found = []
    at = data.find(b"STDLIGHT")
    while at >= 0:
        found.append(struct.unpack_from("<2i", data, at + 12 + 68))
        at = data.find(b"STDLIGHT", at + 8)
    assert sorted(found) == [(0, 0x10), (0x800, 0x01), (0x800, 0x51)], found

    live = [light for light in lights if light["name"] == "Lvl_live"]
    baked = [light for light in lights if light["name"] == "Lvl_baked"]
    dark = operators._bake_object_lights([cube], [], 0)
    assert operators._bake_object_lights([cube], live, 0) == dark
    assert operators._bake_object_lights([cube], baked, 0) != dark


@test
def test_convert_makes_the_arrow_the_player_start():
    """The arrow becomes the marker, and is turned round once.

    BlendRIF shows a start that looks along Blender's -X as one along +X.
    """
    convert = _load_convert()
    operators = load_operators()
    _clear_scene()
    arrow = bpy.data.objects.new("Lvl_pstart_000", None)
    arrow["avp_type"] = "player_start"
    arrow.location = (1.0, 2.0, 3.0)
    arrow.rotation_euler = (0.0, 0.0, -1.5707963)
    bpy.context.collection.objects.link(arrow)
    bpy.context.view_layer.update()
    assert operators._resolve_player_start(bpy.context) is None

    for _press in range(2):
        convert.convert_objects([arrow])
        bpy.context.view_layer.update()
        assert operators._resolve_player_start(bpy.context) == (1.0, 2.0, 3.0)
        looks = (operators._resolve_player_orientation(bpy.context)
                 @ Vector((0.0, 1.0, 0.0)))
        assert (looks - Vector((-1.0, 0.0, 0.0))).length < 1e-5, looks


@test
def test_convert_leaves_an_arrow_alone_that_already_faces_right():
    """BlendRIF 1.8.10 and later turns the arrow itself, and marks it."""
    convert = _load_convert()
    operators = load_operators()
    _clear_scene()
    arrow = bpy.data.objects.new("Lvl_pstart_000", None)
    arrow["avp_type"] = "player_start"
    arrow["avp_forward_from_row"] = True
    arrow.rotation_euler = (0.0, 0.0, -1.5707963)
    bpy.context.collection.objects.link(arrow)
    bpy.context.view_layer.update()
    convert.convert_objects([arrow])
    bpy.context.view_layer.update()
    looks = (operators._resolve_player_orientation(bpy.context)
             @ Vector((0.0, 1.0, 0.0)))
    assert (looks - Vector((1.0, 0.0, 0.0))).length < 1e-5, looks


@test
def test_converting_again_keeps_the_users_changes():
    """The second press touches nothing it has already converted."""
    convert = _load_convert()
    _clear_scene()
    room = _opened_cube("Lvl_Room", avp_obj_flags=0x300, avp_tag="Room",
                        avp_mod_flags=0x20000000)
    convert.convert_objects([room])
    room.name = "Kitchen"
    room.rif_module_sky = False
    room.rif_object_type = "SIMPLE_OBJECT"
    done, _names_kept, _waiting = convert.convert_objects([room])
    assert not done, done
    assert room.name == "Kitchen" and not room.rif_module_sky
    assert room.rif_object_type == "SIMPLE_OBJECT", room.rif_object_type


@test
def test_convert_reports_a_taken_name_and_what_it_leaves():
    """A name somebody else has is reported, and so is every kind left over."""
    convert = _load_convert()
    _clear_scene()
    _opened_cube("Room")
    room = _opened_cube("Lvl_Room", avp_obj_flags=0x300, avp_tag="Room",
                        avp_strat_type=1)
    sound = bpy.data.objects.new("Lvl_sound", None)
    sound["avp_type"] = "sound"
    bpy.context.collection.objects.link(sound)

    _done, names_kept, waiting = convert.convert_objects(
        list(bpy.context.scene.objects))
    assert room.name == "Lvl_Room" and names_kept == ["Lvl_Room"], names_kept
    assert waiting == {"behavior": 1, "sound": 1}, waiting


def _opened_rooms(seen):
    """Return cubes as BlendRIF leaves modules, one per (modules, branches)."""
    rooms = []
    for number, lists in enumerate(seen):
        room = _opened_cube(f"Lvl_Room{number}", avp_obj_flags=0x200,
                            avp_tag=f"Room{number}", avp_index=number + 10)
        if lists:
            room["avp_visible_modules"], room["avp_visible_branches"] = lists
        rooms.append(room)
    return rooms


def _visible(objs, mode="OUTLINER"):
    """Return {name: [(name, branch), ...] or None} as an export writes it."""
    operators = load_operators()
    data = build_rif_level(objs, "lvl",
                           visibility=operators._visibility_links(objs, mode))
    result = {}
    lists = iter(_all_chunk_payloads(data, "VMDARRAY"))
    for obj, module in zip(objs, _all_chunk_payloads(data, "MODULEDT")):
        result[obj.name] = None
        if b"VMDARRAY" in module:
            payload = next(lists)
            rows = [struct.unpack_from("<2i", payload, 4 + 16 * row)
                    for row in range(struct.unpack_from("<i", payload)[0])]
            result[obj.name] = [(objs[peer].name, branch)
                                for peer, branch in rows]
    return result


@test
def test_a_converted_level_draws_the_modules_its_file_lists():
    """Same modules, same order, one way only, and none for a lone module."""
    _ensure_link_properties()
    _ensure_module_stub_properties()
    convert = _load_convert()
    _clear_scene()
    # Module 99 is not in the file. The door is Room1: shut, the game goes on
    # at the fourth place, which is Room3.
    rooms = _opened_rooms([([11, 99, 12, 13, 12], [3, 0, 0, 0, 0]),
                           ([10], [0]), None, ([11], [1])])
    done, _names_kept, waiting = convert.convert_objects(rooms)
    said = convert._summary(done, waiting)
    assert "1 module(s) hide others" in said, said

    assert _visible(rooms) == {
        "Room0": [("Room1", 0), ("Room2", 0), ("Room3", 0), ("Room2", 0)],
        "Room1": [("Room0", 0)], "Room2": None, "Room3": [("Room1", 0)]}
    # Until Room1 is a door nothing can open it, so it must not hide anything.
    rooms[1].rif_module_door = True
    listed = _visible(rooms)
    print(f"    {listed}")
    assert listed["Room0"] == [("Room1", 2), ("Room2", 0), ("Room3", 0),
                               ("Room2", 0)], listed
    assert listed["Room3"] == [("Room1", 1)], listed


@test
def test_convert_gives_the_world_the_sky_and_abilities_of_the_level():
    """The export writes them back as the file had them, and once only."""
    operators = load_operators()
    convert = _load_convert()
    from rif.chunks.environment_settings import unpack_bits

    for name in ("rif_stars_in_sky", "rif_predator_grappling_hook",
                 "rif_marine_jetpack"):
        if not hasattr(bpy.types.World, name):
            setattr(bpy.types.World, name,
                    bpy.props.BoolProperty(default=False))
    if not hasattr(bpy.types.World, "rif_sky_colour"):
        bpy.types.World.rif_sky_colour = bpy.props.FloatVectorProperty(
            subtype="COLOR", size=3, min=0.0, max=1.0,
            default=(0.0129, 0.0129, 0.0129))
    _clear_scene()
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("Sky")
    scene.world.use_nodes = True
    level = bpy.data.collections.new("Lvl")
    scene.collection.children.link(level)
    level["avp_env_level_name"] = "Lvl"
    for name, value in (("sky_red", 30), ("sky_green", 30), ("sky_blue", 60),
                        ("stars_in_sky", 1), ("predator_grappling_hook", 1),
                        ("marine_jetpack", 0)):
        level[f"avp_env_avpenvir_{name}"] = value
    # 256 to one step of 255, so this is 3.
    level["avp_env_ambience_value"] = 655
    try:
        # A World without a Background node takes all but the general light.
        bare = bpy.data.worlds.new("Bare")
        bare.use_nodes = True
        for node in list(bare.node_tree.nodes):
            if node.type == "BACKGROUND":
                bare.node_tree.nodes.remove(node)
        whole = scene.world
        scene.world = bare
        given = convert.convert_level_settings(scene)
        assert given == ("sky", "abilities"), given
        scene.world = whole
        assert convert.convert_level_settings(scene) == (
            "sky", "abilities", "general light")
        general = rif_lighting.world_ambient_level(
            *operators._world_color_strength(bpy.context))
        assert general == 3, general
        settings = operators._envir_settings(bpy.context)
        assert settings["sky_colour"] == (30, 30, 60), settings
        bits = unpack_bits(settings["bits"])
        assert bits["stars_in_sky"] and bits["predator_grappling_hook"], bits
        assert not bits["marine_jetpack"], bits
        # The user's from now on.
        scene.world.rif_stars_in_sky = False
        assert not convert.convert_level_settings(scene)
        assert not scene.world.rif_stars_in_sky
        # Two levels: whose sky would it be?
        del scene.world[convert.CONVERTED_PROP]
        other = bpy.data.collections.new("Other")
        scene.collection.children.link(other)
        other["avp_env_avpenvir_sky_red"] = 99
        assert not convert.convert_level_settings(scene)
    finally:
        for collection in (level, bpy.data.collections.get("Other")):
            if collection is not None:
                bpy.data.collections.remove(collection)


def _ensure_door_properties():
    """Give `bpy.types.Object` the door settings the add-on registers."""
    _ensure_link_properties()
    _ensure_module_stub_properties()
    for name in ("locked", "proximity", "open", "lift", "horizontal"):
        if not hasattr(bpy.types.Object, f"rif_module_door_{name}"):
            setattr(bpy.types.Object, f"rif_module_door_{name}",
                    bpy.props.BoolProperty(default=name in ("locked",
                                                            "proximity")))
    for name, default in (("open_seconds", 1.0), ("close_seconds", 0.5)):
        if not hasattr(bpy.types.Object, f"rif_module_door_{name}"):
            setattr(bpy.types.Object, f"rif_module_door_{name}",
                    bpy.props.FloatProperty(default=default))


def _opened_door(name, **props):
    """Return a module and its shut shape, as BlendRIF opens a door."""
    room = _opened_cube(f"Lvl_{name}", avp_obj_flags=0x200, avp_tag=name,
                        **props)
    shut = _opened_cube(f"Lvl_{name}_morph0", avp_tag=f"{name}_morph0",
                        avp_type="morph", avp_morph_parent=name,
                        avp_morph_index=0)
    # The shut shape: the same corners, the top ones a metre lower.
    for vertex in shut.data.vertices:
        if vertex.co.z > 0:
            vertex.co.z -= 1.0
    return room, shut


def _door_strategies(data):
    """Return `(flags, open tenths, close tenths)` of every door strategy."""
    found = []
    for payload in _all_chunk_payloads(data, "AVPSTRAT"):
        if struct.unpack_from("<i", payload, 8)[0] == 50:
            found.append((struct.unpack_from("<i", payload, 20)[0],
                          payload[24], payload[25]))
    return found


@test
def test_convert_makes_a_door_of_a_module_with_a_second_shape():
    """No strategy in the file: the game opens it on approach, 1 s and 0.5 s."""
    _ensure_door_properties()
    convert = _load_convert()
    _clear_scene()
    room, shut = _opened_door("Gate")
    place = shut.matrix_world.copy()
    done, _names_kept, waiting = convert.convert_objects([room, shut])
    bpy.context.view_layer.update()
    assert done["door"] == 1 and not waiting, (done, waiting)
    assert room.rif_module_door and room.rif_module_door_proximity
    assert not room.rif_module_door_locked and not room.rif_module_door_lift
    assert not room.rif_module_door_open
    assert not room.rif_module_door_horizontal
    assert room.rif_module_door_open_seconds == 1.0
    assert room.rif_module_door_close_seconds == 0.5
    assert shut.parent == room and shut.matrix_world == place
    assert "1 door(s)" in convert._summary(done, waiting)

    data = build_rif_level([room, shut], "lvl")
    assert data.count(b"OBJHEAD1") == 1, "the shut shape went out as a module"
    assert data.count(b"SHPMORPH") == 1 and data.count(b"SUBSHAPE") == 1
    assert _door_strategies(data) == [(0x02, 10, 5)], _door_strategies(data)


@test
def test_doors_whose_names_differ_only_in_capitals_are_told_apart():
    """Each gets its own shut shape, and a name in other capitals still fits."""
    _ensure_door_properties()
    convert = _load_convert()
    _clear_scene()
    upper, upper_shut = _opened_door("Gate")
    lower, lower_shut = _opened_door("gate")
    other, other_shut = _opened_door("Hatch")
    other_shut["avp_morph_parent"] = "HATCH"
    # A module that has no second shape must not take the one of a module
    # whose name is the same but for its capitals.
    plain = _opened_cube("Lvl_Lock", avp_obj_flags=0x200, avp_tag="Lock")
    locked, locked_shut = _opened_door("lock")
    done, _names_kept, waiting = convert.convert_objects(
        list(bpy.context.scene.objects))
    assert done["door"] == 4 and not waiting, (done, waiting)
    assert upper_shut.parent == upper and lower_shut.parent == lower
    assert other_shut.parent == other
    assert locked_shut.parent == locked and not plain.rif_module_door


@test
def test_a_converted_door_keeps_what_its_strategy_says():
    """Locked, worked by a switch, two seconds to open, the game's own time to shut."""
    _ensure_door_properties()
    convert = _load_convert()
    _clear_scene()
    room, shut = _opened_door("Gate", avp_strat_type=50, avp_strat_name="door",
                              avp_door_flags=0x19, avp_door_time_open=20,
                              avp_door_time_close=0)
    done, _names_kept, waiting = convert.convert_objects([room, shut])
    assert done["door"] == 1 and not waiting, (done, waiting)
    assert room.rif_module_door_locked and room.rif_module_door_lift
    assert room.rif_module_door_horizontal
    assert not room.rif_module_door_proximity
    assert not room.rif_module_door_open
    assert _door_strategies(build_rif_level([room, shut], "lvl")) == [
        (0x19, 20, 0)]

    # The settings are the user's from now on.
    room.rif_module_door_locked = False
    done, _names_kept, waiting = convert.convert_objects([room, shut])
    assert not done["door"] and not room.rif_module_door_locked, done


@test
def test_convert_leaves_what_it_cannot_make_a_door_of():
    """No shut shape, three shapes, or a strategy that is not a door's."""
    _ensure_door_properties()
    convert = _load_convert()
    _clear_scene()
    # Opened without Import Morph: the strategy is there, the shape is not.
    bare = _opened_cube("Lvl_Bare", avp_obj_flags=0x200, avp_tag="Bare",
                        avp_strat_type=50, avp_strat_name="door",
                        avp_door_flags=0x02)
    triple, _shut = _opened_door("Triple")
    _opened_cube("Lvl_Triple_morph1", avp_tag="Triple_morph1",
                 avp_type="morph", avp_morph_parent="Triple",
                 avp_morph_index=1)
    switched, _shut = _opened_door("Switched", avp_strat_type=59,
                                   avp_type="switch",
                                   avp_switch_kind="switch_door")
    done, _names_kept, waiting = convert.convert_objects(
        list(bpy.context.scene.objects))
    assert not done["door"], done
    assert not (bare.rif_module_door or triple.rif_module_door
                or switched.rif_module_door)
    # Other doors of the level have their shut shapes, so Import Morph was
    # ticked and this one has none in the file.
    assert dict(waiting) == {"door with no second shape": 1,
                             "door with more than two shapes": 1,
                             "door with a switch of its own": 1,
                             "behavior": 1}, dict(waiting)
    said = convert._summary(done, waiting)
    assert ("Doors left as plain modules: 1 worked by a switch of their own, "
            "1 with more than two shapes, 1 with a door's behavior and no "
            "second shape in the file") in said, said
    assert "Not converted: 1 behavior(s)" in said, said

    # No shut shape in the whole level: Import Morph was not ticked.
    _clear_scene()
    _opened_cube("Lvl_Bare", avp_obj_flags=0x200, avp_tag="Bare",
                 avp_strat_type=50, avp_strat_name="door", avp_door_flags=0x02)
    done, _names_kept, waiting = convert.convert_objects(
        list(bpy.context.scene.objects))
    assert dict(waiting) == {"door without its shut shape": 1}, dict(waiting)
    assert "Import Morph in BlendRIF" in convert._summary(done, waiting)


@test
def test_two_opened_levels_keep_their_links_apart():
    """Both levels count their modules from the same number.

    BlendRIF spreads one level over several collections inside its main one, so
    a door does not share a collection with the rooms beside it.
    """
    _ensure_link_properties()
    _ensure_module_stub_properties()
    convert = _load_convert()
    _clear_scene()
    levels = []
    for name in ("First", "Second"):
        main = bpy.data.collections.new(name)
        main["avp_env_level_name"] = name
        bpy.context.scene.collection.children.link(main)
        rooms = _opened_rooms([([11], [0]), ([10], [0])])
        for kind, room in zip(("Shapes", "Doors"), rooms):
            room["avp_tag"] = name + kind
            part = bpy.data.collections.new(name + kind)
            main.children.link(part)
            for old in list(room.users_collection):
                old.objects.unlink(room)
            part.objects.link(room)
        levels.extend(rooms)
    try:
        convert.convert_objects(levels)
        found = {room.name: [link.target_name for link in room.rif_module_links]
                 for room in levels}
    finally:
        for name in ("First", "Second"):
            for part in ("Shapes", "Doors", ""):
                bpy.data.collections.remove(bpy.data.collections[name + part])
    assert found == {"FirstShapes": ["FirstDoors"],
                     "FirstDoors": ["FirstShapes"],
                     "SecondShapes": ["SecondDoors"],
                     "SecondDoors": ["SecondShapes"]}, found


@test
def test_a_module_built_later_joins_a_converted_level():
    """A link from a new module goes both ways, and hides nothing it should not."""
    _ensure_link_properties()
    _ensure_module_stub_properties()
    convert = _load_convert()
    _clear_scene()
    rooms = _opened_rooms([([11, 12], [1, 0]), ([10], [0]), ([10], [0])])
    rooms[1].rif_module_door = True
    convert.convert_objects(rooms)
    new = _opened_cube("New")
    new.rif_module_links.add().target_name = "Room0"

    listed = _visible(rooms + [new], "LIST")
    print(f"    {listed}")
    assert listed["Room0"] == [("Room1", 0), ("Room2", 0), ("New", 0)], listed
    assert listed["New"] == [("Room0", 0)], listed
    assert listed["Room1"] == [("Room0", 0)], listed

    # A list the user has changed is not filled in again.
    rooms[0].rif_module_links.remove(0)
    convert.convert_objects(rooms)
    assert len(rooms[0].rif_module_links) == 1


@test
def test_a_listed_module_whose_name_ends_in_a_space_is_still_found():
    """One shipped module has such a name, and others list it."""
    _ensure_link_properties()
    _ensure_module_stub_properties()
    convert = _load_convert()
    _clear_scene()
    rooms = _opened_rooms([([11], [0]), ([10], [0])])
    rooms[1]["avp_tag"] = "Gate "
    convert.convert_objects(rooms)
    assert rooms[1].name == "Gate ", repr(rooms[1].name)
    assert _visible(rooms) == {"Room0": [("Gate ", 0)],
                               "Gate ": [("Room0", 0)]}, _visible(rooms)


@test
def test_convert_says_when_a_level_came_without_its_lists():
    """An older BlendRIF keeps no lists, and that is reported, not guessed."""
    _ensure_link_properties()
    convert = _load_convert()
    _clear_scene()
    rooms = _opened_rooms([None, None])
    _done, _names_kept, waiting = convert.convert_objects(rooms)
    assert waiting == {"module link list": 2}, waiting
    assert not any(room.rif_links_as_listed for room in rooms)
    said = convert._summary(_done, waiting)
    assert "The modules are NOT linked" in said, said
    # A level that came with its lists gets no such line.
    _clear_scene()
    done, _names_kept, waiting = convert.convert_objects(
        _opened_rooms([([11], [0]), ([10], [0])]))
    assert "NOT linked" not in convert._summary(done, waiting)


@test
def test_a_decal_is_not_exported_as_a_module():
    """BlendRIF shows each stain on a wall as a small mesh with no file flags."""
    convert = _load_convert()
    _clear_scene()
    stain = _opened_cube("Lvl_decal_0000", avp_decal_id=1)
    mine = _opened_cube("Mine")
    done, _names_kept, waiting = convert.convert_objects([stain, mine])
    assert stain.rif_object_type == "NO_EXPORT", stain.rif_object_type
    assert mine.rif_object_type == "MODULE", mine.rif_object_type
    assert waiting == {"decal": 1}, waiting
    assert not done, done


@test
def test_the_convert_button_names_the_boxes_that_were_off():
    """BlendRIF leaves eight kinds out unless their box is ticked."""
    convert = _load_convert()
    _clear_scene()
    room = _opened_cube("Lvl_Room", avp_obj_flags=0x300, avp_tag="Room")
    assert len(convert.boxes_not_ticked([room])) == 8
    pieces = _opened_cube("Lvl_Named", avp_type="fragment")
    assert "Import Fragments" in convert.boxes_not_ticked([room, pieces])
    pieces["avp_frag_parent"] = "Room"
    lever = _opened_cube("Lvl_Lever", avp_obj_flags=0x500, avp_type="switch")
    goal = _opened_cube("Lvl_Goal", avp_type="message")
    left = convert.boxes_not_ticked([room, pieces, lever, goal])
    assert left == ["Import Waypoints", "Import Morph", "Import Kill Zones",
                    "Import Alt. Locations",
                    "Import Particle Generators"], left


@test
def test_the_convert_button_says_what_it_found():
    """Three answers: converted, already converted, nothing from BlendRIF."""
    import contextlib
    import io

    convert = _load_convert()
    _clear_scene()
    bpy.utils.register_class(convert.RIF_OT_convert_objects)

    def press():
        """Press the button and return its result and what it printed."""
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            result = bpy.ops.object.rif_convert_objects()
        return result, said.getvalue()

    try:
        _opened_cube("Own")
        result, said = press()
        assert result == {"CANCELLED"}, result
        assert "Nothing here was opened with BlendRIF" in said, said
        _opened_cube("Lvl_Room", avp_obj_flags=0x300, avp_tag="Room")
        result, said = press()
        assert result == {"FINISHED"} and "1 module(s)" in said, said
        assert "may hold more" in said and "Import Switches" in said, said
        result, said = press()
        assert "already converted" in said, said
        assert result == {"CANCELLED"}, result
    finally:
        bpy.utils.unregister_class(convert.RIF_OT_convert_objects)


if __name__ == "__main__":
    ok = run_all()
    # sys.exit() crashes Blender when called from the Text Editor (operator
    # context receives SystemExit and tears down the interpreter mid-frame).
    # Only exit when we are truly running headless from the CLI.
    try:
        import bpy
        _headless = bpy.app.background
    except Exception:
        _headless = True
    if _headless:
        sys.exit(0 if ok else 1)
