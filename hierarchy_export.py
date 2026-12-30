"""Sample a collection of moving objects into the parts and keys of a hierarchy.

The usual flow of Blender's own exporters: play each movement, read where every
object really is at every frame, and write only that. Constraints, drivers,
parents and curves of any shape are therefore all allowed, because none of them
is looked at; what they did to the object is. The game knows nothing but a place
and a turn per part, so that is all a movement can hold.

One collection is one hierarchy. Its meshes and empties are the parts, object
parents are the tree, and an NLA track is a movement, played by every part that
has a track of that name.
"""
import re
from ast import literal_eval
from math import floor, sqrt

import bpy
from mathutils import Matrix, Quaternion

from .rif import keyframes
from .rif.chunks.hierarchy_anim import MAX_SEQUENCE_MS
from .rif.model_file import ModelFile
from .rif.types import blender_to_rif_axis

# The name a part has in the game's files, when an importer kept one. A Blender
# name cannot repeat inside a file, and two weapons share their parts' names.
PART_NAME_PROP = "avp_tag"

# What BlendRIF writes on the action of a movement from 1.8.14 on: whether the game
# plays it round and round. Such an action has every key at its own time, and its
# end is the end of the movement.
LOOPS_PROP = "avp_sequence_loops"

# How the community importer names the track of a movement.
SEQUENCE_NAME = re.compile(r"seq(\d+)_sub(\d+)$")

# A custom property at the end of an animation path. A quote inside its name has a
# backslash before it.
CUSTOM_PROPERTY = re.compile(r'\[("(?:[^"\\]|\\.)*")\]$')

# The part of a first-person model that says where the player's eye is. The game
# finds it by this name (`Weapons.c:3254`).
CAMERA_PART = "Camera Root"

# A marker with this name puts a mark on the key at its frame: "mark 0", or
# "seq3_sub0 mark 0" for a timeline marker that is meant for one track only.
MARK_NAME = re.compile(r"(?:(.+?)\s+)?mark\s*(\d+)$", re.IGNORECASE)

# A key has room for this many marks, 0 to 23; the rest of the number is the
# sound.
MOST_MARKS = 24

# Blender (x, y, z) becomes RIF (x, -z, y), which is a quarter turn about X.
AXIS_TURN = (sqrt(0.5), 0.0, 0.0, sqrt(0.5))

# The game turns the short way between two keys, and half a turn has none.
WIDEST_TURN_DEG = 170.0

# Size changes and skews smaller than this are rounding.
SIZE_TOLERANCE = 0.001


def hierarchy_parts(collection, names=None):
    """Return `[(object, parent object or None)]`, sorted by part name.

    A parent that is not a part, a rig for instance, is stepped over: the part
    hangs on the nearest part above it. With `names`, only objects that go by
    one of them are parts: an opened model stands among its simpler versions
    for the distance, which hang on nothing.
    """
    from .placeables import OBJECT_TYPE_NONE

    members = {obj for obj in collection.all_objects
               if obj.type in {"MESH", "EMPTY"}
               and getattr(obj, "rif_object_type", None) != OBJECT_TYPE_NONE
               and (names is None or part_name(obj) in names)}
    pairs = []
    for obj in members:
        parent = obj.parent
        while parent is not None and parent not in members:
            parent = parent.parent
        pairs.append((obj, parent))
    return sorted(pairs, key=lambda pair: part_name(pair[0]))


def part_name(obj):
    """Return the name an object goes by in the file."""
    return str(obj.get(PART_NAME_PROP) or obj.name)


def _hierarchy_part_problems(context, collection, parts):
    """Return what keeps a collection from being a hierarchy the game loads."""
    problems = []
    if not parts:
        return [f"Collection {collection.name!r} holds no mesh and no empty, "
                f"so there is nothing to export"]
    roots = [obj.name for obj, parent in parts if parent is None]
    if len(roots) != 1:
        problems.append(
            f"A hierarchy hangs on exactly one part, and {len(roots)} objects "
            f"in {collection.name!r} have no parent in it: "
            + ", ".join(roots[:4]) + ". Parent all of them to one")
    seen = {}
    for obj, _parent in parts:
        name = part_name(obj)
        # The game matches a part to its object by the exact name
        # (`hierchnk.cpp:74`). The community importer ignores case, so names
        # that differ in nothing else are refused as well.
        other = seen.setdefault(name.lower(), obj)
        if other is not obj:
            problems.append(
                f"{other.name!r} and {obj.name!r} are both the part {name!r}. "
                f"The game finds a part by its name, so give each its own")
    names = [collection.name] + [part_name(obj) for obj, _parent in parts]
    for name in names:
        if not name.isascii():
            problems.append(f"{name!r} has a letter the file cannot hold. "
                            f"Use plain English letters and digits")
    moving = _objects_blender_moves(context.view_layer.layer_collection)
    for obj, _parent in parts:
        if obj not in moving:
            problems.append(
                f"{obj.name!r} is disabled in the viewport or its collection "
                f"is excluded, and Blender does not move it then. Enable it, or "
                f"set its type to No Export")
        if "hide_viewport" in _animated_paths(obj):
            problems.append(
                f"{obj.name!r} is disabled in the viewport by a key, and "
                f"Blender stops moving it there. Delete that key")
        if obj.matrix_world.determinant() < 0.0:
            problems.append(
                f"{obj.name!r} is mirrored, and the game would show it inside "
                f"out. Apply its scale and its parents' scale")
        if any(modifier.type == "ARMATURE" and modifier.show_viewport
               for modifier in getattr(obj, "modifiers", ())):
            problems.append(
                f"{obj.name!r} is bent by an armature. A part is rigid in the "
                f"game, so split it where it bends and parent the pieces to "
                f"the bones")
        if obj.type == "MESH" and not obj.data.polygons:
            problems.append(f"{obj.name!r} has no faces. Use an empty for a "
                            f"part that only moves others")
    for owner in _animated_owners(parts):
        if owner.animation_data.use_tweak_mode:
            problems.append(f"{owner.name!r} is in tweak mode. Leave it in the "
                            f"NLA editor first")
    return problems


def _objects_blender_moves(layer_collection):
    """Return the objects Blender works out as the scene plays.

    Hiding with the eye changes nothing here. Disable in Viewports does, on the
    object or on a collection above it, and so does an excluded collection:
    such an object keeps the place it had.
    """
    collection = layer_collection.collection
    if layer_collection.exclude or collection.hide_viewport:
        return set()
    found = {obj for obj in collection.objects if not obj.hide_viewport}
    for child in layer_collection.children:
        found |= _objects_blender_moves(child)
    return found


def _lost_in_game_problems(parts, writes_meshes=True):
    """Return what the parts have that a hierarchy cannot hold."""
    problems = []
    for obj, _parent in parts:
        if getattr(obj.data, "shape_keys", None) is not None:
            problems.append(f"{obj.name!r} has shape keys. A part keeps one "
                            f"shape in the game, so they are left out")
        shown = [modifier.name for modifier in getattr(obj, "modifiers", ())
                 if modifier.show_viewport]
        if shown and writes_meshes:
            problems.append(f"{obj.name!r} has modifiers that are not applied "
                            f"({', '.join(shown[:3])}), so they are left out")
        if any(path.startswith(("hide_", "color"))
               for path in _animated_paths(obj)):
            problems.append(f"{obj.name!r} is hidden or coloured by a key. A "
                            f"hierarchy only moves, so that is left out")
    return problems


def _without_material_problems(parts):
    """Return a message for every piece with faces that have no material.

    A face gets its texture from its material. Without one it names none of its
    own: in the game such a piece was seen drawn with another piece's texture.
    """
    problems = []
    for obj, _parent in parts:
        if obj.type != "MESH":
            continue
        materials = obj.data.materials
        used = {polygon.material_index for polygon in obj.data.polygons}
        if any(index >= len(materials) or materials[index] is None
               for index in used):
            problems.append(
                f"{obj.name!r} has faces without a material, so they have no "
                f"texture of their own and the game draws them with another "
                f"piece's, or not at all. Give them a material named after a "
                f"game texture")
    return problems


def _actions_off_the_tracks(owners, movements):
    """Return a message for every action the tracks leave out.

    An object can have an action in hand beside its tracks. Blender plays it on
    top of them, and here only the tracks are played.
    """
    if movements[0]["track"] is None:
        return []
    problems = []
    for owner in owners:
        action = owner.animation_data.action
        if action is None or any(strip.action == action
                                 for track in owner.animation_data.nla_tracks
                                 for strip in track.strips):
            continue
        problems.append(f"{owner.name!r} has an action that is on no track, so "
                        f"it is left out. Push it down in the NLA editor")
    return problems


def _animated_paths(obj):
    """Return the paths of everything an object's own animation changes."""
    data = obj.animation_data
    if data is None:
        return set()
    actions = [data.action] + [strip.action for track in data.nla_tracks
                               for strip in track.strips]
    curves = [curve for action in actions if action is not None
              for curve in _action_curves(action)]
    return {curve.data_path for curve in (*curves, *data.drivers)}


def _animated_owners(parts):
    """Return everything animated that can move a part, the parts included.

    A part may be driven by a rig outside the collection. The rig's tracks have
    to be switched with the parts' own, or the part would play one movement and
    its rig another. A path is the one case where the animation is not on an
    object: its curve holds how far along it things are.
    """
    found = []
    waiting = [obj for obj, _parent in parts]
    seen = set()
    while waiting:
        obj = waiting.pop()
        if obj is None or obj in seen:
            continue
        seen.add(obj)
        if obj.animation_data is not None:
            found.append(obj)
        if isinstance(obj, bpy.types.Object):
            waiting.append(obj.parent)
            if obj.type == "CURVE":
                waiting.append(obj.data)
            constraints = list(obj.constraints)
            for bone in (obj.pose.bones if obj.pose else ()):
                constraints.extend(bone.constraints)
            for constraint in constraints:
                waiting.append(getattr(constraint, "target", None))
                waiting.append(getattr(constraint, "pole_target", None))
                waiting.extend(entry.target for entry
                               in getattr(constraint, "targets", ()))
        for curve in getattr(obj.animation_data, "drivers", ()):
            waiting.extend(target.id for variable in curve.driver.variables
                           for target in variable.targets
                           if isinstance(target.id, (bpy.types.Object,
                                                     bpy.types.Curve)))
    return sorted(found, key=lambda obj: obj.name)


def _action_curves(action):
    """Return the curves of an action, whatever Blender made it."""
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    return [curve for layer in action.layers for strip in layer.strips
            for bag in strip.channelbags for curve in bag.fcurves]


def _action_key_times(action):
    """Return every key time of an action."""
    return {point.co[0] for curve in _action_curves(action)
            for point in curve.keyframe_points}


def _strip_key_times(strip):
    """Return the scene frames at which a strip's own keys play."""
    if strip.action is None:
        return set()
    return {time for key in _action_key_times(strip.action)
            for time in _strip_times(strip, key)}


def _strip_times(strip, key):
    """Return the scene frames at which a strip plays one frame of its action."""
    if not strip.scale:
        return []
    length = (strip.action_frame_end - strip.action_frame_start) * strip.scale
    inside = (key - strip.action_frame_start) * strip.scale
    if strip.use_reverse:
        inside = length - inside
    times = (strip.frame_start + turn * length + inside
             for turn in range(int(strip.repeat) + 1))
    return [time for time in times
            if strip.frame_start <= time <= strip.frame_end]


def _strip_mark_times(strip, key):
    """Return the scene frames at which a strip reaches a marker of its action.

    As `_strip_times`, but for one thing. A pose at the very start of a turn is
    also the pose at the end of the turn before, so a key there is right. A mark
    is a moment: the turn that would begin where the strip ends never plays.
    """
    return [time for time in _strip_times(strip, key)
            if not (time >= strip.frame_end - 0.001
                    and time - strip.frame_start
                    > (strip.frame_end - strip.frame_start) / 2.0
                    and _begins_a_turn(strip, key))]


def _begins_a_turn(strip, key):
    """True when a frame of the action is where each turn of a strip begins."""
    first = strip.action_frame_end if strip.use_reverse \
        else strip.action_frame_start
    return abs(key - first) < 0.001


def _marks_out_of_range(markers):
    """Return a message for every marker that asks for a mark there is none of."""
    problems = []
    for marker in markers:
        match = MARK_NAME.match(marker.name.strip())
        if match and int(match[2]) >= MOST_MARKS:
            problems.append(
                f"The marker {marker.name!r} is left out: the game has the "
                f"marks 0 to {MOST_MARKS - 1}")
    return problems


def mark_flag(name):
    """Return `(track name or None, flag)` for a marker that names a mark.

    Marks are numbered from 0, as the game's level editor numbers them. "mark 0"
    is the one the game's code asks for with `keyframe_flags & 1`: the moment
    a strike hurts or a throw leaves the hand. "mark 1" is `& 2`, "mark 2" is
    `& 4`, and so on. None for any other name.
    """
    match = MARK_NAME.match(name.strip())
    if not match or int(match[2]) >= MOST_MARKS:
        return None
    return match[1], 1 << int(match[2])


def _add_marks(marks, markers, times_of, track, bare=True):
    """Add the marks of some markers to `{scene frame: flags}`.

    A marker in the timeline belongs to the scene, so with several tracks it has
    to say which one it is for, and a `bare` "mark 0" is not taken. A marker
    kept on an action belongs to that action, and plays where its strip plays it.
    """
    for marker in markers:
        found = mark_flag(marker.name)
        if found is None or found[0] != track and (found[0] or not bare):
            continue
        for time in times_of(marker.frame):
            marks[time] = marks.get(time, 0) | found[1]


def collect_movements(context, parts, mode):
    """Return the movements to export, in the order they are written.

    Each is a dict: `track` (None when the scene is played as it is), `name`,
    `number`, `sub_number`, `start`, `end` in frames, `key_times`, and `loops`:
    what LOOPS_PROP says, or None.
    """
    scene = context.scene
    owners = _animated_owners(parts)
    tracks = {}
    if mode == "NLA_TRACKS":
        for owner in owners:
            for track in owner.animation_data.nla_tracks:
                if len(track.strips):
                    tracks.setdefault(track.name, []).append(track)
    if not tracks:
        # Nothing on tracks: the scene is one movement, the one that plays now.
        actions = [owner.animation_data.action for owner in owners
                   if owner.animation_data.action is not None]
        times = set().union(*(_action_key_times(action) for action in actions))
        if mode == "NLA_TRACKS" and times:
            start, end = min(times), max(times)
        else:
            start, end = scene.frame_start, scene.frame_end
        marks = {}
        _add_marks(marks, scene.timeline_markers, lambda frame: [frame],
                   "seq0_sub0")
        for action in actions:
            _add_marks(marks, action.pose_markers, lambda frame: [frame],
                       "seq0_sub0")
        return [{"track": None, "name": "seq0_sub0", "number": 0,
                 "sub_number": 0, "start": start, "end": end,
                 "key_times": times, "loops": None, "marks": marks,
                 "alone": True,
                 "mark_problems": [
                     problem for action in actions
                     for problem in _marks_out_of_range(action.pose_markers)]}]

    taken = {(int(match[1]), int(match[2]))
             for match in map(SEQUENCE_NAME.match, tracks) if match}
    movements = []
    numbered = {}
    free = 0
    for name, group in tracks.items():
        match = SEQUENCE_NAME.match(name)
        if match:
            number, sub_number = int(match[1]), int(match[2])
        else:
            while (free, 0) in taken:
                free += 1
            number, sub_number = free, 0
            taken.add((number, sub_number))
        other = numbered.setdefault((number, sub_number), name)
        if other != name:
            raise ValueError(f"The tracks {other!r} and {name!r} are both "
                             f"sequence {number}, {sub_number}. Rename one")
        strips = [strip for track in group for strip in track.strips]
        marks = {}
        _add_marks(marks, scene.timeline_markers, lambda frame: [frame], name,
                   bare=len(tracks) == 1)
        for strip in strips:
            if strip.action is not None:
                _add_marks(marks, strip.action.pose_markers,
                           lambda frame, strip=strip: _strip_mark_times(
                               strip, frame),
                           name)
        movements.append({
            "marks": marks,
            # The only track there is: a bare "mark 0" in the timeline is its.
            "alone": len(tracks) == 1,
            "mark_problems": _action_mark_problems(name, strips),
            "track": name, "name": name,
            "number": number, "sub_number": sub_number,
            "start": min(strip.frame_start for strip in strips),
            "end": max(strip.frame_end for strip in strips),
            "key_times": set().union(*map(_strip_key_times, strips)),
            "loops": next((bool(strip.action[LOOPS_PROP]) for strip in strips
                           if strip.action and LOOPS_PROP in strip.action),
                          None)})
    movements.sort(key=lambda entry: (entry["number"], entry["sub_number"]))
    return movements


def sample_times(movement):
    """Return the frames to sample: every whole step, and every key's own time.

    Keys between two frames are common, in the shipped files as much as after
    stretching a strip. Whole frames alone cut the tip off such a swing.

    `file_moments` are the moments at which the file being replaced has a key,
    as shares of the movement. Each is sampled exactly: a key deleted in the
    scene has no time there any more, and between two frames nothing else would
    show that it is gone.
    """
    start, end = movement["start"], movement["end"]
    times = {start, end}
    times.update(start + step for step in range(1, int(floor(end - start)) + 1))
    times.update(time for time in movement["key_times"] if start < time < end)
    exact = {start + moment * (end - start)
             for moment in movement.get("file_moments", ())}
    # A mark is a moment too, and its sample is never the one left out.
    exact.update(time for time in movement.get("marks", ())
                 if start <= time <= end)
    kept = []
    for time in sorted(times | exact):
        # A key typed on a frame can sit a rounding error beside it. Of two
        # such times the file's own is the one kept.
        if not kept or time - kept[-1] > 0.001:
            kept.append(time)
        elif time in exact:
            if kept[-1] in exact or len(kept) == 1:
                kept.append(time)
            else:
                kept[-1] = time
    kept[-1] = max(kept[-1], end) if len(kept) > 1 else kept[-1]
    return kept


class _SceneState:
    """Everything sampling changes in a scene, and the way back."""

    def __init__(self, context, owners):
        self.scene = context.scene
        self.frame = (self.scene.frame_current, self.scene.frame_subframe)
        self.saved = []
        for owner in owners:
            data = owner.animation_data
            self.saved.append((owner, data.action,
                               getattr(data, "action_slot", None), data.use_nla,
                               [(track, track.mute, track.is_solo)
                                for track in data.nla_tracks],
                               _read_pose(owner)))

    def rest(self):
        """Put every animated object back where it stood before the export.

        An object with no track for a movement would otherwise keep the pose the
        movement before it left behind.
        """
        for owner, *_rest, pose in self.saved:
            _write_pose(owner, pose)

    def play_track(self, name):
        """Leave only the tracks of this name running."""
        for owner, _action, _slot, _nla, tracks, _pose in self.saved:
            data = owner.animation_data
            data.action = None
            data.use_nla = True
            for track, _mute, _solo in tracks:
                track.is_solo = False
                track.mute = track.name != name
        self.rest()

    def restore(self):
        """Undo everything, so an export leaves no trace in the scene."""
        for owner, action, slot, use_nla, tracks, _pose in self.saved:
            data = owner.animation_data
            for track, mute, solo in tracks:
                track.mute = mute
                if solo:
                    track.is_solo = True
            data.use_nla = use_nla
            data.action = action
            if slot is not None:
                data.action_slot = slot
        self.rest()
        self.scene.frame_set(self.frame[0], subframe=self.frame[1])


def _read_pose(obj):
    """Return what places an object and its bones, and all else keys change.

    The strength of a constraint is the common one: left where one movement ends
    it, it would pull the part through the next.
    """
    keyed = []
    for path in sorted(_animated_paths(obj)):
        try:
            value = obj.path_resolve(path)
        except ValueError:
            continue  # A curve for something the object no longer has.
        keyed.append((path, value[:] if hasattr(value, "__len__") else value))
    if not isinstance(obj, bpy.types.Object):
        return keyed, [], []
    return (keyed,
            [(name, tuple(getattr(obj, name)))
             for name in ("location", "rotation_euler", "rotation_quaternion",
                          "rotation_axis_angle", "scale")],
            [(bone.name, bone.matrix_basis.copy())
             for bone in (obj.pose.bones if obj.pose else ())])


def _write_pose(obj, pose):
    """Set the values `_read_pose` returned."""
    keyed, values, bones = pose
    for path, value in keyed:
        _set_by_path(obj, path, value)
    for name, value in values:
        setattr(obj, name, value)
    for name, matrix in bones:
        obj.pose.bones[name].matrix_basis = matrix


def _set_by_path(owner, path, value):
    """Set the property an animation path names, a custom one included."""
    custom = CUSTOM_PROPERTY.search(path)
    if custom:
        head = path[:custom.start()]
        holder = owner.path_resolve(head) if head else owner
        holder[literal_eval(custom[1])] = value
        return
    head, _dot, name = path.rpartition(".")
    setattr(owner.path_resolve(head) if head else owner, name, value)


def _pose_now(context, parts):
    """Return `{object: (location, rotation, scale, skewed)}` in world space."""
    graph = context.evaluated_depsgraph_get()
    poses = {}
    for obj, _parent in parts:
        world = obj.evaluated_get(graph).matrix_world
        location, rotation, scale = world.decompose()
        rebuilt = Matrix.LocRotScale(location, rotation, scale)
        size = max(abs(value) for value in scale) or 1.0
        skewed = any(abs(world[row][column] - rebuilt[row][column])
                     > SIZE_TOLERANCE * size
                     for row in range(3) for column in range(3))
        poses[obj] = (location, rotation, scale, skewed)
    return poses


def _place_in_file(poses, obj, parent, first=None):
    """Return `(position, orientation)` of a part as its keys hold them.

    Only the first part is turned into the file's axes. A child's place and turn
    are measured inside its parent, and those stay in the parts' own axes, which
    the game uses where a part has a direction of its own: a muzzle, a camera.

    The camera part on the first part is the exception. The game puts the hands
    of a first-person model by the place in that part's first key, and takes the
    three numbers as they are, without the turn of the part above
    (`Weapons.c:3254-3261`). So it is measured from the first part in the
    file's axes. For a model opened from a file nothing changes: its first part
    is turned into those axes already.
    """
    location, rotation, _scale, _skewed = poses[obj]
    if parent is None:
        return _root_in_file(location, rotation)
    parent_location, parent_rotation = poses[parent][:2]
    if parent is first and part_name(obj) == CAMERA_PART:
        return _root_in_file(location - parent_location, rotation)
    # The parent's size is left out on purpose. The vertices already have it, and
    # so has the distance measured here: the game never scales a part.
    back = parent_rotation.inverted()
    place = back @ (location - parent_location)
    turn = back @ rotation
    return tuple(value * 1000.0 for value in place), \
        (turn.x, turn.y, turn.z, turn.w)


def _root_in_file(location, rotation):
    """Return a world place and turn in millimetres and in the file's axes."""
    x, y, z, w = AXIS_TURN
    turn = Quaternion((w, x, y, z)) @ rotation
    place = blender_to_rif_axis(*location)
    return tuple(value * 1000.0 for value in place), \
        (turn.x, turn.y, turn.z, turn.w)


def replace_sequences(context, collection, data, chosen, mode="NLA_TRACKS",
                      loop="AUTO", optimize=True):
    """Return `(bytes, notes, problems)`: a model file with new movements.

    `data` is the file as it is, and `chosen` the names of the movements to
    replace. Loop Auto keeps to what the file does with each of them.
    """
    # Brought in here and not at the top: the tool sets up the console's
    # output for itself when it is loaded, which is not for every start of the
    # add-on.
    from .tools.rif_dump import decompress_rebcrif1, is_rebcrif1
    if is_rebcrif1(data):
        data = decompress_rebcrif1(data)
    model = ModelFile(data, collection.name)
    pairs = hierarchy_parts(collection, model.parents)
    loops = model.loops()
    if not loops:
        raise ValueError(
            f"{collection.name!r} has no sequences in the file, so there is "
            f"nothing to replace")
    opened = collect_movements(context, pairs, mode)
    if (any(PART_NAME_PROP in obj for obj, _parent in pairs)
            and all(movement["loops"] is None for movement in opened)):
        raise ValueError(
            "This model was opened with an older BlendRIF, which did not keep "
            "the times of the keys. Open the file again with BlendRIF 1.8.14 "
            "or newer")
    movements = [movement for movement in opened if movement["name"] in chosen]
    if not movements:
        raise ValueError("Tick the sequences to replace")
    for movement in movements:
        if (movement["number"], movement["sub_number"]) not in loops:
            raise ValueError(
                f"The file has no sequence {movement['number']}, "
                f"{movement['sub_number']}, so {movement['name']!r} has nothing "
                f"to replace")
        movement["file_moments"] = model.moments(movement["number"],
                                                 movement["sub_number"])
    _parts, sequences, _notes, problems = bake_hierarchy(
        context, collection, mode, loop, optimize, model.parents, movements,
        loops)
    problems += [
        f"{obj.name!r} hangs on a part but is not in the file, so it is left out"
        for obj in collection.all_objects
        if obj.type in {"MESH", "EMPTY"} and obj.parent is not None
        and part_name(obj) not in model.parents
        and part_name(obj.parent) in model.parents]
    frame_ms = 1000.0 * context.scene.render.fps_base / context.scene.render.fps
    data, notes, more = model.replace(
        sequences,
        {part_name(obj): part_name(parent) if parent is not None else None
         for obj, parent in pairs},
        # Half a frame, and the millisecond the file rounds to.
        slack_ms=frame_ms / 2.0 + 1.0)
    return data, notes, problems + more


def bake_hierarchy(context, collection, mode="NLA_TRACKS", loop="AUTO",
                   optimize=True, names=None, movements=None, loops=None):
    """Return `(parts, sequences, notes, problems)` for the chunk builder.

    `notes` says in one line per movement what was written. `problems` is what
    the file will not show as the scene does. Raises ValueError when the
    collection cannot become a hierarchy at all.

    The last three are for `replace_sequences`: the only names that count as
    parts, the only movements to play, and which of them go round in the file
    they go into.
    """
    context.view_layer.update()
    pairs = hierarchy_parts(collection, names)
    refused = _hierarchy_part_problems(context, collection, pairs)
    if refused:
        raise ValueError(". ".join(refused))
    movements = movements or collect_movements(context, pairs, mode)
    rate = context.scene.render.fps / context.scene.render.fps_base

    owners = _animated_owners(pairs)
    problems = (_lost_in_game_problems(pairs, writes_meshes=names is None)
                + (_without_material_problems(pairs) if names is None else [])
                + _actions_off_the_tracks(owners, movements)
                + _markers_for_no_track(context.scene, movements)
                + [problem for movement in movements
                   for problem in movement.get("mark_problems", ())])
    root = next(part_name(obj) for obj, parent in pairs if parent is None)
    sequences = []
    standing = _pose_now(context, pairs)
    state = _SceneState(context, owners)
    try:
        for movement in movements:
            name = movement["name"]
            time_ms = int(round(
                (movement["end"] - movement["start"]) / rate * 1000.0))
            if time_ms > MAX_SEQUENCE_MS:
                raise ValueError(
                    f"{name!r} lasts {time_ms / 1000.0:.1f} seconds, and a "
                    f"movement can last {MAX_SEQUENCE_MS / 1000.0:.1f} at most")
            if not name.isascii():
                raise ValueError(f"{name!r} has a letter the file cannot hold. "
                                 f"Use plain English letters and digits")
            if movement["track"] is not None:
                state.play_track(movement["track"])
            samples = _sample_movement(context, pairs, movement, standing,
                                       problems)
            circle = all(map(keyframes.returns_to_start, samples.values()))
            told = movement["loops"]
            if told is None:
                told = (loops or {}).get(
                    (movement["number"], movement["sub_number"]))
            goes_round = loop == "ALWAYS" or (
                loop == "AUTO" and (circle if told is None else told))
            if goes_round and not circle:
                problems.append(
                    f"{name!r} goes round but does not end as it begins, so "
                    f"the game slides from its last key to its first")
            marks = _marks_by_sample(movement, problems)
            # The game gathers the marks of every part's keys into one number
            # for the whole model (`hmodel.cpp`, `keyframe_flags |=`), so one
            # part carries them all: the one the others hang on.
            frames = {
                part: keyframes.frames_from_samples(
                    entries, goes_round, optimize,
                    marks if part == root else None)
                for part, entries in samples.items()}
            sequences.append({
                "name": name, "number": movement["number"],
                "sub_number": movement["sub_number"], "time_ms": time_ms,
                "goes_round": goes_round, "frames": frames,
                "marks": sum(bin(flags).count("1")
                             for flags in marks.values()),
                "samples": samples})
    finally:
        state.restore()

    notes = [
        f"{entry['name']}: number {entry['number']}, {entry['sub_number']}, "
        f"{entry['time_ms'] / 1000.0:.2f} s, "
        f"{sum(map(len, entry['frames'].values()))} keys, "
        + (f"{entry['marks']} mark(s), " if entry["marks"] else "")
        + ("goes round" if entry["goes_round"] else "holds its last pose")
        for entry in sequences]
    parts = []
    for obj, parent in pairs:
        location, rotation, scale, _skewed = standing[obj]
        place, turn = _root_in_file(location, rotation)
        parts.append({
            "name": part_name(obj),
            "parent": part_name(parent) if parent is not None else None,
            "mesh": obj.data if obj.type == "MESH" else None,
            "scale": tuple(scale),
            "location": tuple(int(round(value)) for value in place),
            "orientation": turn})
    return parts, sequences, notes, problems


def _marks_by_sample(movement, problems):
    """Return `{index into sample_times: flags}` for one movement's marks."""
    times = sample_times(movement)
    marks = {}
    for time, flags in sorted(movement["marks"].items()):
        index = min(range(len(times)), key=lambda at: abs(times[at] - time))
        if abs(times[index] - time) > 0.001:
            problems.append(
                f"A mark at frame {time:g} is outside {movement['name']!r}, "
                f"which plays from frame {movement['start']:g} to "
                f"{movement['end']:g}, so it is left out")
            continue
        marks[index] = marks.get(index, 0) | flags
    return marks


def _markers_for_no_track(scene, movements):
    """Return a message for every timeline marker whose mark goes nowhere."""
    names = {movement["name"] for movement in movements}
    problems = _marks_out_of_range(scene.timeline_markers)
    for marker in scene.timeline_markers:
        found = mark_flag(marker.name)
        if found is None or found[0] in names:
            continue
        if found[0] is not None:
            problems.append(
                f"The marker {marker.name!r} is for a track that is not "
                f"exported, so it is left out")
        elif not all(movement.get("alone", True) for movement in movements):
            problems.append(
                f"The marker {marker.name!r} names a mark but not its track, "
                f"so it is left out. Write the track's name before it, as in "
                f"'{movements[0]['name']} mark 0'")
    return problems


def _action_mark_problems(name, strips):
    """Return a message for every marker on a track's actions that is left out.

    Said once for an action, however many strips of the track play it. A marker
    that one of them plays is written, so nothing is said about it.
    """
    played_by = {}
    for strip in strips:
        if strip.action is not None:
            played_by.setdefault(strip.action, []).append(strip)
    problems = []
    for action, users in played_by.items():
        problems += _marks_out_of_range(action.pose_markers)
        for marker in action.pose_markers:
            found = mark_flag(marker.name)
            if found is None:
                continue
            if found[0] not in (None, name):
                problems.append(
                    f"The marker {marker.name!r} is on an action of the "
                    f"track {name!r}, so it is left out. Name it "
                    f"'mark {found[1].bit_length() - 1}'")
            elif not any(_strip_mark_times(strip, marker.frame)
                         for strip in users):
                problems.append(
                    f"The marker {marker.name!r} of the action "
                    f"{action.name!r} is at frame {marker.frame}, which the "
                    f"track {name!r} does not play, so it is left out")
    return problems


def _sample_movement(context, pairs, movement, standing, problems):
    """Play one movement; return `{part name: samples}` for `keyframes`."""
    scene = context.scene
    start, end = movement["start"], movement["end"]
    samples = {part_name(obj): [] for obj, _parent in pairs}
    resized, skewed, spun = set(), set(), set()
    first = next(obj for obj, parent in pairs if parent is None)
    for time in sample_times(movement):
        whole = floor(time)
        scene.frame_set(int(whole), subframe=time - whole)
        poses = _pose_now(context, pairs)
        when = (time - start) / (end - start) if end > start else 0.0
        for obj, parent in pairs:
            place, turn = _place_in_file(poses, obj, parent, first)
            entries = samples[part_name(obj)]
            if entries:
                before = entries[-1][2]
                if keyframes.turn_between(before, turn) > WIDEST_TURN_DEG:
                    spun.add(obj.name)
                if sum(a * b for a, b in zip(before, turn)) < 0.0:
                    # The same turn with the sign of the one before it. The game
                    # does not care, but a reader that blends the four numbers
                    # one by one would go the long way round.
                    turn = tuple(-value for value in turn)
            entries.append((when, place, turn))
            _location, _rotation, scale, is_skewed = poses[obj]
            if any(abs(now - then) > SIZE_TOLERANCE * max(abs(then), 1.0)
                   for now, then in zip(scale, standing[obj][2])):
                resized.add(obj.name)
            if is_skewed:
                skewed.add(obj.name)
    name = movement["name"]
    problems.extend(
        f"{part!r} changes size in {name!r}. A part keeps one size in the "
        f"game, the one it has now" for part in sorted(resized))
    problems.extend(
        f"{part!r} is skewed in {name!r} by a parent of uneven size. Apply the "
        f"parent's scale" for part in sorted(skewed))
    problems.extend(
        f"{part!r} turns about half a circle between two frames of {name!r}, "
        f"and the game takes the short way. Slow it down"
        for part in sorted(spun))
    if movement["track"] is not None:
        for obj, _parent in pairs:
            tracks = getattr(obj.animation_data, "nla_tracks", ())
            if len(tracks) and movement["track"] not in {
                    track.name for track in tracks}:
                problems.append(
                    f"{obj.name!r} has no track named {name!r}, so it stands "
                    f"still in that movement where it stands now")
    return samples
