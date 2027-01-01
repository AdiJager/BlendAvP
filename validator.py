"""Validation rules for the AvP level exporter.

The individual problem collectors used to live at the bottom of
operators.py. They remain here as plain functions over a context and
the gathered objects; the Validate Level operator orchestrates them.
operators.py re-exports the same objects, so existing callers keep
their API. Shared collectors are imported inside each rule: that keeps
this module importable before operators.py has finished loading.
"""
import bpy



def _message_trigger_problems(context):
    """Return problems for messages that nothing can ever make appear.

    The engine prints a message and starts its film only when the message is
    already active (`bh_mission.c:125`), or when a request explicitly asks for
    "activate and display" (`:114`). That request can come through a chain of
    switches, so the switch graph is walked rather than sampled one hop deep.
    """
    from . import placeables

    messages = [obj for obj in context.scene.objects
                if obj.get(placeables.PLACEABLE_PROP) == placeables.KIND_MESSAGE]
    if not messages:
        return []

    def targets(obj):
        """Return the objects this one sends a request to."""
        found = []
        for attribute in ("rif_switch_target", "rif_trigger_target"):
            found_target = getattr(obj, attribute, None)
            if found_target is not None:
                found.append(found_target)
        return found

    # Which messages a chain of switches can reach, and with what extra data it
    # arrives: a switch that points at a message sends its own number.
    reached = {}
    for switch in context.scene.objects:
        if getattr(switch, "rif_switch_target", None) is None:
            continue
        queue = [(switch, int(getattr(switch, "rif_switch_extra", 0)), 0)]
        seen = set()
        while queue:
            sender, extra, depth = queue.pop()
            if depth > 6:
                continue
            for target in targets(sender):
                if target.name in seen:
                    continue
                seen.add(target.name)
                if target.get(placeables.PLACEABLE_PROP) == placeables.KIND_MESSAGE:
                    # The nearest sender wins: it is the one whose word arrives.
                    reached.setdefault(target.name, (sender, extra))
                elif getattr(target, "rif_switch_target", None) is not None:
                    queue.append((target, int(getattr(target, "rif_switch_extra", 0)),
                                  depth + 1))

    problems = []
    for message in messages:
        settings = message.rif_placeable
        if settings.message_shown_at_start:
            continue
        if message.name not in reached:
            problems.append(
                f"Message {message.name!r} is not active at start and no switch "
                f"chain reaches it, so its line is never printed and its film "
                f"never starts. Tick Show at start, or aim a switch at it")
            continue
        sender, extra = reached[message.name]
        if extra != 2:
            problems.append(
                f"Message {message.name!r} is reached by {sender.name!r} with "
                f"Extra info {extra}. A message needs 2 there: 0 only prints if "
                f"the message is already active and 1 only arms it, so as it "
                f"stands nothing shows and no film plays")
    return problems


def _film_number_problems(context):
    """Return a problem for a Message whose film will never play, or plays unasked.

    The engine resolves a film by name and gives up silently when it is not there
    (`smacker.c:266-289`), so a wrong Film Number looks like a broken screen rather
    than a missing file. A message with Film Number 0 is text only and is fine: the
    engine still passes the text number to the film starter, which returns at once
    when no such file exists, and the line prints.

    The one surprise is a text number that also has a film: a single field carries
    both (`bh_mission.c:119`), so that film would play although Film Number is
    None.
    """
    from . import placeables

    if not placeables.FILM_NUMBERS:
        game = placeables._game_directory(context)
        if game:
            placeables._scan_films(game)
    if not placeables.FILM_NUMBERS:
        return []

    known = set(placeables.FILM_NUMBERS)
    problems = []
    seen = set()
    # The open scene only: the .blend also holds the texture gallery and the
    # shape gallery, whose messages belong to no level and must not be reported.
    scene = getattr(context, "scene", None)
    for obj in getattr(scene, "objects", ()) or ():
        if obj.get(placeables.PLACEABLE_PROP) != placeables.KIND_MESSAGE:
            continue
        settings = obj.rif_placeable
        number = int(settings.film)
        if number:
            if number in known or number in seen:
                continue
            seen.add(number)
            problems.append(
                f"Message {obj.name!r} asks for film {number} and there is no "
                f"FMVs/message{number}.smk: the engine gives up without a word, "
                f"so the film never starts. The shipped films are numbered "
                f"{min(known)} to {max(known)}")
            continue
        # Film Number 0 is a text-only message: no check against the film list.
        # A text number that has a film is still shared with it, so say so.
        number = int(settings.message_string)
        if number in known and number not in seen:
            seen.add(number)
            problems.append(
                f"Message {obj.name!r} has Film Number None but its text number "
                f"{number} also has FMVs/message{number}.smk -- the engine reads "
                f"one field for both, so that film would play with the line. "
                f"Pick a text number without a film for text only")
    return problems


def _scene_materials(context):
    """Return the materials the objects of the open scene use, once each.

    A .blend carries more than the level: the texture gallery and the shape
    gallery are scenes of their own, and their materials come from the unpacked
    library with lower-case `graphics\\...` paths. Scanning `bpy.data.materials`
    therefore reported screens no level uses. The validator has to look at what
    the open scene actually draws, which is what gets exported.
    """
    scene = getattr(context, "scene", None)
    materials = []
    seen = set()
    for obj in getattr(scene, "objects", ()) or ():
        for slot in getattr(obj, "material_slots", ()) or ():
            material = slot.material
            if material is not None and material.name not in seen:
                seen.add(material.name)
                materials.append(material)
    return materials


def _fmv_case_problems(context):
    """Return a problem for every material that spells `FMVs` in another case.

    The engine's test is `strstr(ImageName, "FMVs")` (`smacker.c:129`), which is
    case-sensitive, while opening the file is not. A path with `fmvs` therefore
    draws but never registers, and the screen stays a still picture. Only the
    materials of the open scene are inspected: the library and the galleries
    live in scenes of their own and are not part of the level.
    """
    from .rif.texture_library import RIM_PATH_PROP

    problems = []
    seen = set()
    for material in _scene_materials(context):
        path = str(material.get(RIM_PATH_PROP) or "")
        if not path or "FMVs" in path:
            continue
        if "fmvs" in path.lower() and path not in seen:
            seen.add(path)
            problems.append(
                f"Texture '{path}' spells FMVs in the wrong case: the engine "
                f"looks for the exact string FMVs, so this screen will never "
                f"play a film or show noise")
    return problems


def _fmv_screen_problems(objs):
    """Return a problem when the level holds more screens than the game keeps.

    A screen is a mesh whose texture path contains `FMVs`, which is the same test
    `smacker.c:129` makes. The engine records at most `MAX_NO_FMVTEXTURES` of them
    (`smacker.c:100`), so the rest never show a film.
    """
    from .rif.texture_library import RIM_PATH_PROP

    screens = 0
    for obj in objs:
        for material in getattr(obj.data, "materials", ()):
            if material is None:
                continue
            path = material.get(RIM_PATH_PROP) or material.name or ""
            if "FMVs" in str(path):
                screens += 1
                break
    if screens > 10:
        return [f"{screens} FMV screens: the game records at most 10 "
                f"(MAX_NO_FMVTEXTURES), so the rest will never show a film"]
    return []


def _sound_layout_problems(context):
    """Return what is wrong with the scene's sound emitters, worst first.

    `inner_range` must be smaller than `outer_range`: the engine fades from full
    volume at the inner radius to silence at the outer one, and the shipping data
    never reverses them. A reversed pair is silent everywhere except at the exact
    centre, which looks like a broken sound rather than a mistyped number.

    An emitter with no file chosen writes a name the game cannot resolve, and a
    level with emitters but no Sound Directory resolves none of them, so both are
    worth saying before the export rather than after a silent level.
    """
    from . import placeables
    from . import sounds

    problems = []
    emitters = [obj for obj in context.scene.objects
                if obj.get(placeables.PLACEABLE_PROP)
                == placeables.KIND_SOUND]

    # The fraction cannot exceed the radius by construction, so this is a
    # guard against a .blend written when both were typed in by hand.
    zero_reach = [obj.name for obj in emitters
                  if (abs(obj.matrix_world.to_scale().x)
                      + abs(obj.matrix_world.to_scale().y)
                      + abs(obj.matrix_world.to_scale().z)) / 3.0 <= 0.0]
    if zero_reach:
        names = ", ".join(zero_reach[:4])
        more = "" if len(zero_reach) <= 4 else \
            f" (+{len(zero_reach) - 4} more)"
        problems.append(
            f"Zero-sized sound sphere on: {names}{more}. The sphere's size is "
            f"the emitter's reach, so a zero-sized one is audible only at an "
            f"exact point")

    unset = [obj.name for obj in emitters
             if not obj.rif_placeable.sound_wav
             or obj.rif_placeable.sound_wav == sounds.NONE_CHOICE]
    if unset:
        names = ", ".join(unset[:4])
        more = "" if len(unset) <= 4 else f" (+{len(unset) - 4} more)"
        problems.append(
            f"No sound chosen on: {names}{more}. The emitter is written with an "
            f"empty file name, which the game cannot resolve")

    if emitters and not sounds.directory_of(context):
        problems.append(
            f"{len(emitters)} sound emitter(s) but no Sound Directory for this "
            f"scene. The audio is addressed as folder plus file name, so "
            f"without a folder none of them resolve. Set it in Properties > "
            f"World > Level Audio")

    return problems


def _waypoint_layout_problems(context):
    """Return what is wrong with the scene's waypoints.

    The one worth catching is an origin that has been zeroed. `centre` is the
    point a bot walks toward and it is read from the object's location, so
    `Object > Apply > All Transforms` -- which sets that location to zero --
    sends every applied waypoint's target to the world origin. The volume still
    looks correct, because it reads the mesh, so nothing on screen gives it
    away.
    """
    from .placeables import KIND_WAYPOINT, PLACEABLE_PROP

    placed = [obj for obj in context.scene.objects
              if obj.get(PLACEABLE_PROP) == KIND_WAYPOINT]
    if not placed:
        return []

    translation = [obj.matrix_world.translation for obj in placed]
    at_origin = [obj.name for obj, loc in zip(placed, translation)
                 if max(abs(v) for v in loc) < 1e-6]
    # One waypoint genuinely at the origin is possible. Every one of them is an
    # apply, and nothing else produces that pattern.
    if len(at_origin) < 2 or len(at_origin) != len(placed):
        return []

    return [
        f"All {len(at_origin)} waypoint(s) have their origin at the world "
        f"origin. The centre -- the point a bot walks toward -- is read from "
        f"the object's location, so `Object > Apply > All Transforms` has sent "
        f"every target there. The volumes still look right, which is why this "
        f"is easy to miss. Undo the apply, or set each origin back with "
        f"`Object > Set Origin`"
    ]


def _path_layout_problems(context, objs):
    """Return what is wrong with the scene's patrol routes.

    Only the faults the engine cannot recover from are reported. A route is
    optional and a generator without a mission is normal, so silence is the
    common case.
    """
    from .operators import (
        _curve_points,
        _module_index_at,
        _module_index_for,
        _world_box,
    )
    from .placeables import (KIND_NPC, KIND_DEFAULT_ENEMY, KIND_PATROL_PATH,
                             KIND_WEIGHTED, PLACEABLE_PROP)
    from .sounds import NONE_CHOICE

    placed = [obj for obj in context.scene.objects
              if obj.get(PLACEABLE_PROP) == KIND_PATROL_PATH]
    generators = [obj for obj in context.scene.objects
                  if obj.get(PLACEABLE_PROP) in
                  (KIND_NPC, KIND_DEFAULT_ENEMY, KIND_WEIGHTED)]
    if not placed and not generators:
        return []

    routes = {obj.name: obj for obj in placed}
    bounds = [(obj.name, _world_box(obj)) for obj in objs]
    problems = []

    for obj in sorted(generators, key=lambda o: o.name):
        settings = obj.rif_placeable
        if int(settings.mission or 0) != 5:
            continue

        chosen = settings.patrol_path
        route = None if chosen in ("", NONE_CHOICE) else routes.get(chosen)
        if route is None:
            problems.append(
                f"Patrol generator {obj.name!r} has no route chosen. A patrol "
                f"is a list of modules to walk, so without one the creature has "
                f"nowhere to go")
            continue

        points = _curve_points(route) or []
        modules = set()
        sequence = []
        for point in points:
            index = _module_index_at(
                objs, bounds, point)
            if index is not None:
                modules.add(index)
                sequence.append(index)

        # Two points in one module are two steps asking for the same place,
        # because the engine walks `modules_in_path` and not the coordinates.
        # Retail never repeats: in all 69 paths it ships, the points number
        # exactly the distinct modules. A route that does repeat leaves the
        # creature pacing in one room while the file looks correct.
        repeated = [i for i, (a, b) in enumerate(zip(sequence, sequence[1:]))
                    if a == b]
        if repeated:
            problems.append(
                f"Patrol route {route.name!r} has {len(repeated)} place(s) "
                f"where two points in a row are in the same module "
                f"({len(sequence)} points in {len(modules)} module(s)). The "
                f"engine walks the list of modules, so those are steps that ask "
                f"for somewhere the creature already is, and it paces instead "
                f"of patrolling. Put at most one point in each module, and give "
                f"the route a point in every module it should visit")
        if not modules:
            problems.append(
                f"Patrol route {route.name!r} has no point inside any module. "
                f"A path is a list of modules, so a route that lies outside all "
                f"of them cannot be written")
            continue

        start = _module_index_for(obj, objs)
        if start is None:
            problems.append(
                f"Patrol generator {obj.name!r} stands outside every module, so "
                f"the engine cannot place it on route {route.name!r}")
        elif start not in modules:
            problems.append(
                f"Patrol generator {obj.name!r} stands in a module that is not "
                f"on route {route.name!r}. The engine looks the module up on the "
                f"route to find the starting step, and reports 'Error setting up "
                f"path' -- with an assertion behind it -- when it is missing. Add "
                f"a route point in this module")

    return problems


def _ai_cluster_problems(context, objs):
    """Return what is wrong with the scene's AI clusters, worst first.

    The master is stored by name, so a rename or a deletion leaves a name that matches
    nothing. The loader drops such a slave without a word (`wpchunk.cpp:540-570`), which
    means the level loads and behaves as if no cluster had been asked for -- so this is
    the only place the author finds out.
    """
    from .placeables import PLACEABLE_PROP, is_ai_cluster_module

    exported = {obj.name: obj for obj in objs}
    in_scene = {obj.name: obj for obj in context.scene.objects}
    problems = []

    for obj in objs:
        wanted = (getattr(obj, "rif_ai_master", "") or "").strip()
        if not wanted:
            continue
        if wanted == obj.name:
            problems.append(
                f"{obj.name!r} names itself as its cluster head, which the "
                f"loader refuses")
            continue

        master = in_scene.get(wanted)
        if master is None:
            problems.append(
                f"{obj.name!r} names {wanted!r} as its cluster head, and no "
                f"object of this scene has that name. The link is dropped without a "
                f"word and the module stays its own AI node")
            continue
        if wanted not in exported:
            problems.append(
                f"{obj.name!r} names {wanted!r} as its cluster head, but that "
                f"object is not exported as a module")
            continue
        if not is_ai_cluster_module(master):
            why = ("a placeable" if master.get(PLACEABLE_PROP) is not None
                   else "a child of a door or of a fragmenting object"
                   if getattr(master, "parent", None) is not None
                   else "not a module")
            problems.append(
                f"{obj.name!r} names {wanted!r} as its cluster head, but that "
                f"object cannot be a module: it is {why}")
            continue
        head_of_master = (getattr(master, "rif_ai_master", "") or "").strip()
        if head_of_master:
            problems.append(
                f"{obj.name!r} names {wanted!r} as its cluster head, but "
                f"{wanted!r} is itself a slave of {head_of_master!r}. A cluster head "
                f"cannot be a member, and the engine would drop the link")

    return problems


def _fragment_sound_problems(context, objs):
    """Return what is wrong with the sounds of breaking objects, worst first.

    A `FRGSOUND` naming a file the level's Sound Directory cannot resolve plays nothing at
    all: `Bh_debri.c:683` tests `sound_loaded` before playing, and the generic explosion
    only covers a *missing* chunk. So a typo is silent, which is exactly what a validator
    is for.
    """
    from . import sounds

    problems = []
    root = sounds.game_root(context)
    directory = sounds.directory_of(context)
    available = set(sounds.sound_names(root, directory)) if root else set()

    for obj in objs:
        # A model imported from shape_rifs carries its own wav name, which wins
        # over the list, so both are checked: whichever the exporter would write.
        name = ((getattr(obj, "rif_fragment_sound_wav", "") or "").strip()
                or (getattr(obj, "rif_fragment_sound", "") or "").strip())
        if not name or name == sounds.NONE_CHOICE:
            continue
        if not root:
            continue
        if name not in available:
            problems.append(
                f"{obj.name!r} breaks with the sound {name!r}, which is not in the "
                f"level's Sound Directory. The engine only falls back to its own "
                f"explosion when no sound is set, so this one plays nothing")

    return problems


def _fan_problems(context, objs):
    """Return what is wrong with the fans a level places.

    A fan runs on its track: `add_fan` takes the whole wind from the first
    section and asserts when there is none (`Objsetup.cpp:1159`), so a fan
    without a track is a level that will not load rather than a fan that does
    nothing.
    """
    problems = []
    for obj in objs:
        if not getattr(obj, "rif_module_fan", False):
            continue
        if not getattr(obj, "rif_track_enabled", False):
            problems.append(
                f"{obj.name!r} is a Fan without a track. The engine asserts on "
                f"that and the level will not load, so turn on Has a track")
    return problems


def _track_sound_problems(context, objs):
    """Return track sounds the game will silently drop.

    `setup_track_sound` asks `GetSoundForMainRif` for every TRAKSOUN and keeps
    nothing when the name is not in the level's directory (`Objsetup.cpp:191-193`),
    so a wrong name is not an error the engine reports -- the track is simply
    silent.
    """
    from . import sounds

    root = sounds.game_root(context)
    if not root:
        return []
    available = set(sounds.sound_names(root, sounds.directory_of(context)))
    if not available:
        return []
    problems = []
    slots = (("rif_track_sound_start", "Start Sound"),
             ("rif_track_sound_loop", "Loop Sound"),
             ("rif_track_sound_end", "End Sound"))
    for obj in objs:
        if not getattr(obj, "rif_track_enabled", False):
            continue
        for prop, label in slots:
            name = getattr(obj, prop, "") or ""
            if not name or name == sounds.NONE_CHOICE:
                continue
            if name not in available:
                problems.append(
                    f"{obj.name!r}: {label} {name!r} is not in the level's "
                    f"sound directory. The game will not play it")
    return problems


def _track_destruct_problems(context, objs):
    """Return what is wrong with the objects that move and break.

    A moving object that also breaks is `TrackDestruct`, and that strategy holds
    a track, an integrity and a destruction target -- nothing else. The
    Explosion field is therefore not shown for a moving object; its leftover
    value is ignored by both exporter and engine. A fan owns a strategy with
    no integrity at all, so Destructible on a fan will never break.
    """
    problems = []
    for obj in objs:
        if not getattr(obj, "rif_destructible", False):
            continue
        if getattr(obj, "rif_module_fan", False):
            problems.append(
                f"{obj.name!r} is a Fan and Destructible. The Fan strategy has "
                f"no integrity, so it will not break -- turn Destructible off")
            continue
        if not getattr(obj, "rif_track_enabled", False):
            continue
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
    from .placeables import KIND_PICKUP, OBJECT_TYPE_NONE, PLACEABLE_PROP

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
    from .operators import _is_door_morph_target, _module_meshes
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


def _alt_location_problems(context, objs):
    """Return what is wrong with the alternate location markers.

    A marker is a child of the object it belongs to, so the parenting *is* its
    ownership: a marker with no parent, or one parented to something the engine
    does not read, is a place the game will never use. The list needs two
    entries to do anything (`Objsetup.cpp:358`), and its order is written by the
    exporter, so there is no index to check here.
    """
    from .placeables import (KIND_ALT_LOCATION, KIND_MODULE_DOOR,
                             KIND_MODULE_ROOM, PLACEABLE_PROP,
                             alt_location_markers, alt_locations_supported)

    problems = []
    owners = {}
    for obj in context.scene.objects:
        if obj.get(PLACEABLE_PROP) != KIND_ALT_LOCATION:
            continue
        parent = obj.parent
        if parent is None:
            problems.append(
                f"{obj.name!r} is an Alternate Location with no parent. "
                f"Parent it to the object it belongs to")
            continue
        owners.setdefault(parent.name, parent)
        if parent.get(PLACEABLE_PROP) in (KIND_MODULE_ROOM, KIND_MODULE_DOOR):
            problems.append(
                f"{obj.name!r} is a child of {parent.name!r}, which is a module. "
                f"Alternate locations belong to placed objects and generators")
        elif not alt_locations_supported(parent):
            problems.append(
                f"{obj.name!r} is a child of {parent.name!r}, which ignores "
                f"alternate locations: a fan, a lift, a lever or anything with "
                f"a track cannot use them")
    for name, owner in sorted(owners.items()):
        markers = alt_location_markers(owner)
        if len(markers) == 1 and alt_locations_supported(owner):
            problems.append(
                f"{name!r} has one alternate location. The game needs two or "
                f"more, so {markers[0].name!r} will do nothing")
        elif len(markers) > 1:
            problems.extend(_duplicate_location_problems(name, markers))
    return problems


def _duplicate_location_problems(name, markers):
    """Return a warning per pair of markers of one object in the same place.

    The engine picks an entry by index, so two entries at one spot make two
    outcomes of the roll land in the same place -- the list looks longer than it
    behaves. Retail has 11 such pairs across 399 chunks, so this is a warning
    rather than an error: the level still loads and still places the object.
    """
    problems = []
    places = [(marker.name, marker.matrix_world.translation) for marker in markers]
    reported = set()
    for index, (first_name, first) in enumerate(places):
        for second_name, second in places[index + 1:]:
            if (first - second).length > 0.01:
                continue
            if first_name in reported or second_name in reported:
                continue
            reported.update((first_name, second_name))
            problems.append(
                f"{name!r} has two alternate locations in the same place: "
                f"{first_name!r} and {second_name!r}. The game can pick that "
                f"spot twice, so move one of them")
    return problems


def _virtual_switch_problems(context, objs=None):
    """Return problems for virtual switches that cannot do what their panel says.

    `Starts On` is the field the loader turns into the switch's starting state for a Multi
    or Area Switch (`Objsetup.cpp:1573`), and bit `0x1` in its flags is ignored -- unlike the
    lever, where that bit is what writes the same starts-on state (`:1478`). A
    volume-triggered switch that starts on can never react, because a volume only sends
    `I_request_on` (`bh_binsw.c:327`) and a switch already on ignores it (`:547-548`).

    The Link Switch (61) is the opposite: its own state is forced on every frame
    (`BH_LNKSW.C:388-393`), so what matters is its single target. Its linked
    switches are derived from the switches that target it (retail wires the gate
    that way, all 121 of them), so there is no link list to go wrong here.
    """
    from .operators import _addressable_objects
    from .placeables import (KIND_AREA_SWITCH, KIND_LINK_SWITCH,
                             KIND_MULTI_SWITCH, PLACEABLE_PROP)

    problems = []
    if objs is None:
        # Every object of the open scene by default, not the caller's meshes: a
        # virtual switch is an empty, so a mesh-only walk would never see one.
        # Other scenes are not part of the level and are left alone.
        scene = getattr(context, "scene", None)
        objs = getattr(scene, "objects", ()) or ()
    addressable = _addressable_objects(context)
    for obj in objs:
        kind = obj.get(PLACEABLE_PROP)
        if kind not in (KIND_AREA_SWITCH, KIND_MULTI_SWITCH, KIND_LINK_SWITCH):
            continue
        settings = obj.rif_placeable

        if getattr(obj, "rif_placed_switch", False):
            # Two strategies for one object: the lever wins in the object loop and the
            # virtual switch is written again as a VIOBJECT of its own.
            label = {KIND_AREA_SWITCH: "Area", KIND_MULTI_SWITCH: "Multi",
                     KIND_LINK_SWITCH: "Link"}.get(kind, "virtual")
            problems.append(
                f"{obj.name!r} is both a lever and a {label} Switch, so it is "
                f"exported twice. Clear Lever or change the placeable type")
            continue

        if kind == KIND_LINK_SWITCH:
            rows = list(settings.switch_targets)
            if len(rows) > 1:
                problems.append(
                    f"Link Switch {obj.name!r} sends to one target only, so "
                    f"its row {len(rows)} and any after it are ignored")
            for entry in rows[:1]:
                name = entry.target_name.strip()
                if not name:
                    problems.append(
                        f"Link Switch {obj.name!r} has a target with no object "
                        f"named, so there is nothing to send to")
                elif name not in addressable:
                    problems.append(
                        f"Link Switch {obj.name!r} sends to {name!r}, and no "
                        f"mesh of this scene has that name. The engine matches "
                        f"on an id derived from the name, so this target would "
                        f"never be found")
                elif name == obj.name:
                    problems.append(
                        f"Link Switch {obj.name!r} sends its target to itself, "
                        f"so opening the gate requests the gate and nothing "
                        f"else happens")
            continue

        if settings.switch_rest_on and settings.switch_mode == "1":
            problems.append(
                f"{obj.name!r} is an "
                f"{'Area' if kind == KIND_AREA_SWITCH else 'Multi'} Switch that starts "
                f"on while in Wait mode. A switch that is already on ignores the first "
                f"request, so nothing will ever trigger it -- set Starts On off, or "
                f"use Toggle")
    return problems


def _mission_objective_problems(context):
    """Return warnings for a goal that starts impossible.

    Clearing `Possible` clears `MissionFlag_CurrentlyPossible`, and the engine then
    ignores every request to the goal: `bAchievable()` is false until a switch sends
    the MakePossible bit of the code (`on, code 6` = 13, or `on, code 2` = 5). A level
    whose goal waits for that and no switch in the scene sends it can never finish.
    A lever sends the code through its Extra Info field (bit 2).
    """
    from .placeables import (KIND_AREA_SWITCH, KIND_LINK_SWITCH,
                             KIND_MISSION_OBJECTIVE, KIND_MULTI_SWITCH,
                             PLACEABLE_PROP)

    scene = getattr(context, "scene", None)
    if scene is None:
        return []

    def makes_possible(value):
        """True for a request that carries MakePossible with the state on."""
        value = int(value)
        return bool(value & 1) and bool((value >> 1) & 2)

    problems = []
    for obj in scene.objects:
        if obj.get(PLACEABLE_PROP) != KIND_MISSION_OBJECTIVE:
            continue
        settings = getattr(obj, "rif_placeable", None)
        if settings is None:
            continue
        if bool(settings.objective_possible):
            continue
        enabled = False
        for other in scene.objects:
            other_settings = getattr(other, "rif_placeable", None)
            if other_settings is None:
                continue
            if other.get(PLACEABLE_PROP) in (KIND_AREA_SWITCH, KIND_MULTI_SWITCH,
                                             KIND_LINK_SWITCH):
                for entry in other_settings.switch_targets:
                    if entry.target_name.strip() != obj.name:
                        continue
                    if makes_possible(entry.target_request):
                        enabled = True
                        break
            if enabled:
                break
            if not getattr(other, "rif_placed_switch", False):
                continue
            if getattr(other, "rif_switch_target", None) is not obj:
                continue
            if not (int(getattr(other, "rif_switch_extra", 0)) & 2):
                continue
            # A lever sends both states on its two presses, unless the second
            # one is the same as the first or sends nothing at all.
            press_on = bool(getattr(other, "rif_switch_press_state", False))
            if press_on or not (getattr(other, "rif_switch_off_same", False)
                                or getattr(other, "rif_switch_off_none", False)):
                enabled = True
                break
        if not enabled:
            problems.append(
                f"Mission Objective {obj.name!r} starts not possible and no "
                f"switch sends it MakePossible (on, code 6) - it can never "
                f"complete")
    return problems


def _integrity_problems(context, objs):
    """Return a warning for a destructible object whose integrity cannot break it.

    The engine reads anything above 20 as indestructible (`PVISIBLE.C:1144`), so the
    exporter clamps it. Saying so is better than silently giving the object fewer hit
    points than the number in its own panel.
    """
    from .rif.chunks.strategy import MAX_BREAKABLE_INTEGRITY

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


def _texture_anim_problems(context, objs):
    """Return what is wrong with the objects' texture animations.

    Every failure here is silent in the game: the loader skips a polygon with no
    UVs, a missing frame layer leaves no UV to write, and a frame outside the
    texture reads whatever the sampler clamps to. Nothing else in the pipeline
    would tell the author.
    """
    from .operators import _texture_uv_layer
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


def _visibility_link_problems(context, objs, hierarchy):
    """Return what is wrong with the Links lists, worst first.

    `VMDARRAY` is the visibility script the engine runs for a module, and the exporter
    builds it from these names. A name that no longer matches a module is dropped
    silently (`_visibility_links`), so a stale entry costs the author a room that never
    draws from its neighbour, with nothing in the level to point at the cause.
    """
    from .operators import _module_meshes
    from .placeables import PLACEABLE_PROP
    from .rif.ai_clusters import master_map, node_of

    objs = _module_meshes(objs)
    exported = {obj.name for obj in objs}
    in_scene = {obj.name: obj for obj in context.scene.objects}
    master_of = master_map(objs)
    # `_build_hierarchy` returns None when nothing is parented, so the Outliner test
    # below has to treat that as "no neighbours" rather than as an error.
    hierarchy = hierarchy or {}
    problems = []

    # Links are made symmetric by `_visibility_links`, so a module named by someone
    # else already has visibility even with an empty list of its own. Checking only the
    # outgoing list would warn about every module on the far side of a one-way entry.
    named_by_someone = set()
    for obj in objs:
        for link in getattr(obj, "rif_module_links", ()):
            name = (link.target_name or "").strip()
            if name:
                named_by_someone.add(name)

    for obj in objs:
        seen = set()
        for link in getattr(obj, "rif_module_links", ()):
            name = (link.target_name or "").strip()
            if not name:
                continue
            if name in seen:
                problems.append(
                    f"{obj.name!r} lists {name!r} twice. The file would carry a "
                    f"duplicate entry, which retail also does, so this is tidying "
                    f"rather than a fault")
                continue
            seen.add(name)

            other = in_scene.get(name)
            if other is None:
                problems.append(
                    f"{obj.name!r} links to {name!r}, which is not in the scene. "
                    f"The link is dropped without a word and the module loses that "
                    f"part of its visibility")
            elif name not in exported:
                problems.append(
                    f"{obj.name!r} links to {name!r}, which is not exported as a "
                    f"module"
                    + (" (it is a placeable)" if other.get(PLACEABLE_PROP) else "")
                    + ". The engine would never see the link")
            elif ((getattr(other, "rif_ai_master", "") or "").strip()
                  and node_of(master_of, objs.index(other))
                  != node_of(master_of, objs.index(obj))):
                problems.append(
                    f"{obj.name!r} links to {name!r}, which belongs to another AI "
                    f"cluster. Visibility is per module, so the link works, but the "
                    f"AI already treats that cluster as one room")

        # No list entry and no Outliner neighbour: the module sees only itself. Legal,
        # and a module that is genuinely alone should stay that way -- but it is also
        # what an unfinished level looks like.
        if (not seen and obj.name not in named_by_someone
                and obj.name not in hierarchy
                and not any(parent == obj.name for parent in hierarchy.values())):
            problems.append(
                f"{obj.name!r} has no visibility links and no Outliner neighbours, "
                f"so it is drawn only while the player stands inside it")

    return problems


def _module_layout_problems(context, objs, hierarchy, visibility=None):
    """Return a list of things wrong with the level's modules, worst first.

    One source of truth: the export warnings and the Validate Level command
    both read this, so they can never drift apart. An empty list means the
    layout is one the engine expects.
    """
    from .operators import _has_generators, _module_meshes, _world_box
    # A Simple Object is not a module: it is a mesh with the placed-object
    # switches on it, kept out of the placeable-marker system so the AvP Object
    # panel stays available. `_gather_meshes` cannot tell the two apart, so the
    # filter belongs here rather than there.
    objs = _module_meshes(objs)

    problems = []
    count = len(objs)
    if count < 2:
        # A lone module is a legitimate level: the engine loads it and the room
        # is visible, which is all a block-out needs. The caveat below only
        # matters when something has to spawn, so it is reported when the scene
        # actually holds a generator -- warning on every fresh scene that has one
        # module said "this is wrong" about work in progress.
        if _has_generators(context):
            problems.append(
                f"Only one module. The engine will not create an NPC while the "
                f"generator's module is visible, and with a single module every "
                f"generator is always visible -- so Mixed Enemy and Default "
                f"Enemy can never spawn. Add a second module so the generator "
                f"can sit in one and be out of sight of the other")
        return problems

    # Either way of linking counts. The Outliner tree is one, each module's
    # Links list is the other, and a level that used only the second was being
    # told it had linked nothing.
    linked = {name for name, peers in (visibility or {}).items() if peers}
    if not hierarchy and len(linked) < 2:
        problems.append(
            f"{count} modules and no links, so no module names any other and "
            f"each one renders on its own: you will see only the room you stand "
            f"in. Link them either by parenting in the Outliner or by filling "
            f"in each module's Links list, and leave a generator's module "
            f"unlinked so it stays out of sight")

    if visibility is not None and linked and len(linked) < count:
        lonely = sorted(obj.name for obj in objs if obj.name not in linked)
        if lonely:
            problems.append(
                "These modules are linked to nothing and will only ever be "
                "visible from inside themselves: "
                + ", ".join(lonely[:4])
                + ". Add them to a Links list, or parent them")

    # Module boxes overlapping is normal: a connector is built to sit inside the
    # corridor it joins, and on a level that plays correctly five pairs overlap
    # by 37% of the smaller box. Reporting that was reporting the content as a
    # defect, so the check is gone. Only modules that touch nothing are named.
    boxes = [(obj.name, _world_box(obj)) for obj in objs]
    boxes = [(name, box) for name, box in boxes if box is not None]
    isolated = []
    for index, (name, box) in enumerate(boxes):
        low, high = box
        touches = False
        for other, (other_name, other_box) in enumerate(boxes):
            if index == other:
                continue
            o_low, o_high = other_box
            gaps = [min(high[a], o_high[a]) - max(low[a], o_low[a])
                    for a in range(3)]
            if any(gap < -0.001 for gap in gaps):
                continue
            touches = True
        if not touches:
            isolated.append(name)

    if isolated:
        problems.append(
            "Modules touch nothing, so the player falls into empty space beside "
            "them: " + ", ".join(isolated[:4]))
    return problems


def _door_layout_problems(context):
    """Return what is wrong with the doors in the scene.

    A door is a module plus a second shape the engine moves
    (`introduction/glossary.htm`: doors are made by morphing between two
    versions of the shape). Three arrangements export and do nothing, and
    none of them looks wrong in Blender: a module ticked as a door with no
    child mesh, a tick on the leaf rather than the module, and a child mesh
    with no geometry.
    """
    problems = []
    for obj in context.scene.objects:
        if obj.type != "MESH":
            continue
        if not getattr(obj, "rif_module_door", False):
            continue
        # A leaf ticked instead of its module is reported below with the
        # message that names the mistake; saying "no child mesh" about it too
        # would bury the useful line under a redundant one.
        parent = obj.parent
        leaves = [child for child in obj.children if child.type == "MESH"]
        # The vertex-count check comes before the skip below, because it is the
        # one problem that survives a door nested in something that is not a
        # door -- and that nesting is exactly the case the skip handles. Leaving
        # it after the skip hid the reason a door would not open.
        if leaves and len(leaves[0].data.vertices) != len(obj.data.vertices):
            problems.append(
                f"Door {obj.name!r}: its leaf {leaves[0].name!r} has "
                f"{len(leaves[0].data.vertices)} vertices but the module has "
                f"{len(obj.data.vertices)}. The engine blends them one for one, "
                "so no morph is written and the door will not move. Duplicate "
                "the module mesh and move the copy where the leaf should end up")
            continue
        if (parent is not None and parent.type == "MESH"
                and not getattr(parent, "rif_module_door", False)):
            continue
        if not leaves:
            problems.append(
                f"Door {obj.name!r} has no child mesh, so there is no leaf "
                "to write into SHPMORPH and nothing will move. Parent a "
                "mesh to it and leave it where it is")
        elif not leaves[0].data.polygons:
            problems.append(
                f"Door {obj.name!r}: its leaf {leaves[0].name!r} has no "
                "faces, so the sub-shape would be empty")

    # The leaf marked instead of the module: nothing above catches it,
    # because such a mesh is a door with no child of its own, which the
    # first check reports -- but the message would name the leaf rather than
    # the mistake. Say the useful thing.
    for obj in context.scene.objects:
        if obj.type != "MESH" or not getattr(obj, "rif_module_door", False):
            continue
        parent = obj.parent
        if parent is None or parent.type != "MESH":
            continue
        if getattr(parent, "rif_module_door", False):
            continue
        problems.append(
            f"{obj.name!r} is ticked as a door but is a child of "
            f"{parent.name!r}, which is not. The flag belongs on the "
            "module and the leaf goes inside it as a child")
    return problems


def _budget_layout_problems(context, spawns):
    """Return what is wrong with how the level pays for its creatures.

    Two faults stop spawning dead and neither looks like anything in game: a
    rate of zero turns the whole system off (`BH_GENER.C:189`), and a maximum of
    zero leaves no room for a creature to be alive. A missing budget is a third:
    `GLOGENDC` is what gives a generator its limits, so without the marker there
    is nothing to read.

    `_collect_global_generator` returns None when the scene has no marker, which
    is why the check for that comes first -- reaching into a missing budget
    raised AttributeError and took the export down, a worse outcome than the
    fault it was reporting.
    """
    from .operators import _collect_global_generator
    from . import placeables

    generators = [spec for spec in spawns
                  if spec.get("kind") not in (
                      placeables.KIND_PLAYER_START_MP,
                      placeables.KIND_PLAYER_START_SP)]
    if not generators:
        return []

    budget = _collect_global_generator(context)
    if budget is None:
        return [
            "The scene has generators but no Global Generator Data. GLOGENDC "
            "is what sets their budget; without it the engine falls back to "
            "its own defaults: 25 creatures at once, 4 a minute rising by 2, "
            "and always aliens. Add Global Generator Data to choose the enemy "
            "and the numbers yourself, or leave it out to keep those values"]

    problems = []
    if not budget.get("npcs_per_minute"):
        problems.append(
            "Global Generator Data has NPCSPerMinute = 0, which disables the "
            "whole generator system silently (BH_GENER.C:189). No generator "
            "will ever create an NPC")
    if not budget.get("max_npcs"):
        problems.append(
            "Global Generator Data has MaxNPCS = 0, so no creature can be "
            "alive at once and nothing will ever spawn")
    return problems


class RIF_OT_validate_level(bpy.types.Operator):
    """Check the scene is fit to export, and say what to fix if it is not."""

    bl_idname = "object.rif_validate_level"
    bl_label = "Validate Level"
    bl_options = {"REGISTER"}

    def execute(self, context):
        """Run every pre-export check and report the result.

        The same rules the export warnings use, gathered in one place and run
        on demand, so a level can be audited without exporting it and reading
        the console afterwards.
        """
        from .operators import (
            _build_hierarchy,
            _collect_spawns,
            _gather_meshes,
            _report,
            _resolve_player_start,
            _scene_world,
            _visibility_links,
        )
        from . import placeables  # noqa: F401  (ensures the module loads)

        objs = _gather_meshes(context, False)
        problems = []
        notes = []

        if not objs:
            _report(self, {"ERROR"}, "No mesh objects in the scene to export")
            return {"CANCELLED"}
        notes.append(f"{len(objs)} module(s)")

        # Both ways of linking are checked, so the validator sees what the
        # export would write rather than assuming the Outliner was used.
        hierarchy = _build_hierarchy(objs, "OUTLINER")
        visibility = _visibility_links(objs, "LIST")
        problems.extend(_module_layout_problems(context, objs, hierarchy,
                                              visibility))
        problems.extend(_virtual_switch_problems(context))
        problems.extend(_mission_objective_problems(context))
        problems.extend(_integrity_problems(context, objs))
        problems.extend(_fragment_sound_problems(context, objs))
        problems.extend(_fan_problems(context, objs))
        problems.extend(_track_destruct_problems(context, objs))
        problems.extend(_track_sound_problems(context, objs))
        problems.extend(_alt_location_problems(context, objs))
        # The floor/ceiling rule is deliberately NOT reported: whether a
        # horizontal face is a floor depends on what is above it, and a solid
        # prop's underside faces down correctly. It produced more false reports
        # than real ones (68 faces the Face Orientation overlay showed as fine),
        # so the export keeps turning the lowest surface up and the validator
        # stays quiet. Only the mirror rule below is deterministic.
        problems.extend(_negative_scale_problems(context, objs))
        problems.extend(_origin_problems(context, objs))
        problems.extend(_uv_problems(context, objs))
        problems.extend(_texture_anim_problems(context, objs))
        problems.extend(_ai_cluster_problems(context, objs))
        problems.extend(_visibility_link_problems(context, objs,
                                                  hierarchy))
        problems.extend(_sound_layout_problems(context))
        problems.extend(_waypoint_layout_problems(context))
        problems.extend(_fmv_screen_problems(objs))
        problems.extend(_fmv_case_problems(context))
        problems.extend(_film_number_problems(context))
        problems.extend(_message_trigger_problems(context))
        problems.extend(_path_layout_problems(context, objs))

        # ---- player start
        player_start = _resolve_player_start(context)
        spawns, skipped = _collect_spawns(context, objs)
        mp_spawns = [spec for spec in spawns
                     if spec.get("kind") == placeables.KIND_PLAYER_START_MP]
        if player_start is None and not mp_spawns:
            problems.append(
                "No Player Start and no multiplayer spawn: the level begins at "
                "the world origin, which is usually inside a wall")

        # ---- generators
        generators = [spec for spec in spawns
                      if spec.get("kind") not in (
                          placeables.KIND_PLAYER_START_MP,
                          placeables.KIND_PLAYER_START_SP)]
        notes.append(f"{len(generators)} generator(s)")
        # One copy of the rule, shared with the export warnings.
        problems.extend(_budget_layout_problems(context, spawns))
        if skipped:
            problems.append("Skipped objects: " + ", ".join(sorted(skipped)[:4]))

        # ---- lighting
        world = _scene_world(context)
        if world is None:
            problems.append(
                "No World in the scene, so the level has no ambient light and "
                "every unlit surface renders black")

        for line in notes:
            print(f"[RIF] validate: {line}")

        if not problems:
            _report(self, {"INFO"},
                        f"Level looks exportable ({', '.join(notes)})")
            return {"FINISHED"}
        # One report per problem, not one joined line: Blender keeps a history in
        # the Info editor, and a joined message is truncated at 500 characters --
        # so the last problems in a long list were unreadable exactly when they
        # mattered. Each entry is also one console line.
        for problem in problems:
            _report(self, {"WARNING"}, problem)
        _report(self, {"INFO"}, f"{len(problems)} problem(s) in this level")
        return {"FINISHED"}
