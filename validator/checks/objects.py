"""Object geometry, transform, UV, texture, and integrity rules."""


def _origin_problems(context, objs):
    """Return one problem per module whose origin is not the world origin.

    The exporter rounds every coordinate to whole millimetres relative to the
    object origin (`meters_to_rif(local)`), so a module whose pivot has been
    moved off the world origin comes out with vertices up to a millimetre away
    from the same geometry with the origin at zero. That is enough to flip the
    1 mm quad-planarity threshold and the box test behind auto-linked
    visibility -- the level then exports different polygons and a different
    VMDARRAY, and one of the two versions can crash the game. Retail modules
    keep their origin at the world origin; only doors do not, because the leaf
    pivots on it.
    """
    from ..validator_functions_library import _module_meshes
    from ..collector_adapter import _is_door_morph_target
    problems = []
    for obj in _module_meshes(objs):
        if getattr(obj, "rif_module_door", False):
            continue
        if _is_door_morph_target(obj):
            continue
        origin = obj.matrix_world.translation
        if max(abs(origin.x), abs(origin.y), abs(origin.z)) <= 1e-6:
            continue
        problems.append(
            f"{obj.name!r} is a module whose origin is "
            f"({origin.x:.2f}, {origin.y:.2f}, {origin.z:.2f}) instead of the "
            f"world origin. Millimetre rounding is relative to the origin, so "
            f"a moved origin can flip quad splitting and auto-linked visibility; "
            f"set it back with Object > Set Origin > Origin to 3D Cursor "
            f"(3D cursor at 0,0,0)")
    return problems


def _negative_scale_problems(context, objs):
    """Return one problem per mirrored object, the ones with a det < 0 matrix.

    A negative scale mirrors the geometry, and the export cannot make that safe:
    the winding has to stay as Blender has it or the renderer culls the faces
    from the wrong side, and the stored normal is what the engine uses as the
    collision plane. Those two cannot both be satisfied for a mirrored object, so
    the author is asked to apply the scale instead -- which bakes the mirror into
    the vertices and leaves a normal mesh behind.
    """
    problems = []
    for obj in objs:
        if obj.type != "MESH":
            continue
        matrix = obj.matrix_world
        if matrix.determinant() >= 0.0:
            continue
        scale = matrix.to_scale()
        rounded = ", ".join(f"{value:.2f}" for value in scale)
        problems.append(
            f"{obj.name!r} has a negative scale ({rounded}), so it is mirrored. "
            f"A mirrored mesh cannot collide and draw correctly at the same time: "
            f"apply the scale (Object > Apply > Scale) and recalculate the "
            f"normals")
    return problems


def _uv_problems(context, objs):
    """Return one problem per mesh that will be textured from a flat projection.

    A mesh without a usable UV layer is not an error: the exporter projects the
    texture over the geometry so the surface still has something on it. But the
    result never matches what Blender shows, and the difference only appears in
    game -- a tiled wall becomes one stretched copy. Naming the objects here turns
    a mystery into a list.

    Every mesh the exporter touches is checked, not just the modules: a placed
    object's shape and a fragment piece's shape carry UVs too, and a piece with no
    mapping looks wrong in a way nobody expects from a breakable.
    """
    from ...placeables import KIND_PICKUP, OBJECT_TYPE_NONE, PLACEABLE_PROP

    missing = []
    collapsed = []
    for obj in getattr(context.scene, "objects", ()):
        if getattr(obj, "type", "") != "MESH":
            continue
        mesh = getattr(obj, "data", None)
        if mesh is None or not mesh.polygons:
            continue
        # Never exported, so its UVs never reach the file.
        if getattr(obj, "rif_object_type", None) == OBJECT_TYPE_NONE:
            continue
        # A marker's mesh is the author's handle on the thing, not a model: an
        # Area Switch is a trigger volume, a waypoint is a box the AI walks to, a
        # sound emitter is a sphere you grab. None of them is drawn, so none of
        # them needs a mapping. A pickup is the exception -- its mesh IS the
        # model the player sees on the floor.
        marker = obj.get(PLACEABLE_PROP)
        if marker and marker != KIND_PICKUP:
            continue
        layer = mesh.uv_layers.active
        if layer is None or len(layer.data) < len(mesh.loops):
            missing.append(obj.name)
            continue
        # A mapping that gives every corner of every polygon the same UV draws a
        # single texel: the geometry is there, the texture is not.
        flat = 0
        for polygon in mesh.polygons:
            if len(polygon.vertices) < 3:
                continue
            first = layer.data[polygon.loop_indices[0]].uv
            if all((layer.data[index].uv - first).length < 1e-6
                   for index in polygon.loop_indices[1:]):
                flat += 1
        if flat and flat == len(mesh.polygons):
            collapsed.append(obj.name)

    problems = []
    if missing:
        problems.append(
            f"{len(missing)} mesh(es) have no usable UV layer, so their textures "
            f"are projected flat from the geometry and will not look like Blender: "
            + ", ".join(sorted(missing)[:4])
            + (" ..." if len(missing) > 4 else "")
            + ". Unwrap them, or accept the projection")
    if collapsed:
        problems.append(
            f"{len(collapsed)} mesh(es) have a UV layer where every corner of every "
            f"polygon is the same point, so they draw one texel of their texture: "
            + ", ".join(sorted(collapsed)[:4])
            + (" ..." if len(collapsed) > 4 else ""))
    return problems


def _texture_anim_problems(context, objs):
    """Return what is wrong with the objects' texture animations.

    Every failure here is silent in the game: the loader skips a polygon with no
    UVs, a missing frame layer leaves no UV to write, and a frame outside the
    texture reads whatever the sampler clamps to. Nothing else in the pipeline
    would tell the author.
    """
    from ..collector_adapter import _texture_uv_layer
    problems = []
    for obj in objs:
        tracks = getattr(obj, "rif_texanims", None)
        mesh = getattr(obj, "data", None)
        if not tracks or mesh is None:
            continue
        layer_names = {layer.name for layer in mesh.uv_layers}
        seen_materials = set()
        for track_number, track in enumerate(tracks, start=1):
            label = f"texture animation {track_number} of {obj.name!r}"
            material = getattr(track, "material", None)
            if material is None:
                problems.append(f"{label} has no Material")
                continue
            if material not in list(mesh.materials):
                problems.append(
                    f"{label}: material {material.name!r} is not in this "
                    f"object's material slots")
                continue
            material_name = material.name
            if material_name in seen_materials:
                problems.append(
                    f"{label} repeats material {material_name!r}; only the last "
                    f"track for that material is exported")
            seen_materials.add(material_name)

            base_name = getattr(track, "base_uv", "") or ""
            if base_name not in layer_names:
                problems.append(
                    f"{label}: Base UV layer {base_name!r} is missing")
            frame_names = [getattr(frame, "uv_layer", "") or ""
                           for frame in track.frames]
            if not frame_names:
                problems.append(f"{label} has no frames yet")
                continue
            for frame_number, layer_name in enumerate(frame_names, start=1):
                if not layer_name:
                    problems.append(
                        f"frame {frame_number} of {label} has no UV layer")
                elif layer_name == base_name:
                    problems.append(
                        f"frame {frame_number} of {label} uses the Base UV "
                        f"layer {layer_name!r} as its own")
                elif layer_name not in layer_names:
                    problems.append(
                        f"frame {frame_number} of {label} names missing UV "
                        f"layer {layer_name!r}")
            count = len(frame_names) + 1
            if count > 32767:
                problems.append(
                    f"{label} has {count} frames; the engine holds at most "
                    f"32767")
            elif count > 6:
                problems.append(
                    f"{label} has {count} frames; retail never uses more than 6")

            base_layer = _texture_uv_layer(mesh, base_name)
            frame_layers = [_texture_uv_layer(mesh, name)
                            for name in frame_names]
            layers = [base_layer] + frame_layers
            if any(layer is None or len(layer.data) < len(mesh.loops)
                   for layer in layers):
                continue
            material_slots = [slot for slot, slot_material
                              in enumerate(mesh.materials)
                              if slot_material == material]
            for frame_number, layer in enumerate(layers):
                outside = None
                for polygon in mesh.polygons:
                    if polygon.material_index not in material_slots:
                        continue
                    for loop_index in polygon.loop_indices:
                        u, v = layer.data[loop_index].uv
                        if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
                            outside = (u, v)
                            break
                    if outside is not None:
                        break
                if outside is not None:
                    problems.append(
                        f"frame {frame_number} of {label} samples outside "
                        f"its texture ({outside[0]:.2f}, {outside[1]:.2f})")

    return problems


def _integrity_problems(context, objs):
    """Return a warning for a destructible object whose integrity cannot break it.

    The engine reads anything above 20 as indestructible (`PVISIBLE.C:1144`), so the
    exporter clamps it. Saying so is better than silently giving the object fewer hit
    points than the number in its own panel.
    """
    from ...rif.chunks.strategy import MAX_BREAKABLE_INTEGRITY

    problems = []
    for obj in objs:
        if not getattr(obj, "rif_destructible", False):
            continue
        hits = int(getattr(obj, "rif_integrity", 1))
        if hits > MAX_BREAKABLE_INTEGRITY:
            problems.append(
                f"{obj.name!r} asks for {hits} hits, but the engine treats anything "
                f"above {MAX_BREAKABLE_INTEGRITY} as indestructible. It is exported "
                f"with {MAX_BREAKABLE_INTEGRITY} so it still breaks")
    return problems
