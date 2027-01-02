"""Tests of the animated model export: a model for avp_huds, with its parts
and its movements.
"""
import struct
import sys
import traceback

import bpy

from tests.tests_functions_library import (
    PACKAGE_NAME, SkipTest, _all_chunk_payloads, _chunk_payload, _clear_scene,
    _RecordingLayout, _walk_chunks, load_operators, load_package_module, test)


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


def _cases(build):
    """Make one test of several cases, each a function named for its rule.

    The function under this builds what the cases share and returns them.
    Every case runs, also after one before it failed or broke, and the test
    then fails with the name of each case that did. So a red still says which
    rule broke. A case that cannot run here skips the whole test.
    """
    def run():
        failed = []
        for case in build():
            try:
                case()
            except SkipTest:
                raise
            except AssertionError as exc:
                failed.append(f"{case.__name__}: {exc}")
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc()
                failed.append(f"{case.__name__}: {type(exc).__name__}: {exc}")
        assert not failed, "; ".join(failed)

    run.__name__, run.__doc__ = build.__name__, build.__doc__
    return run


@test(order=220)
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


@test(order=221)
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


@test(order=222)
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


@test(order=223)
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


@test(order=224)
def test_hierarchy_parent_size_is_not_lost():
    """A child of a part twice the size is as far away as it looks."""
    collection, upper, lower = _two_sticks()
    upper.scale = (2.0, 2.0, 2.0)
    data, _notes, problems = _bake_file(collection, mode="SCENE")
    assert not problems, problems
    assert _hierarchy_keys(data)["lower"][0][3][0][1] == (0, 0, -2000)
    for vertices in _all_chunk_payloads(data, "SHPRAWVT"):
        assert struct.unpack_from("<3i", vertices, 48) == (-100, -60, -2000)


@test(order=225)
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


def _opened_track(obj, name, keys, length, loops):
    """Put keys on a track of their own, marked as the importer marks them."""
    _key_part(obj, "rotation_euler", keys)
    action = obj.animation_data.action
    obj.animation_data.action = None
    track = obj.animation_data.nla_tracks.new()
    track.name = name
    track.strips.new(name, 1, action)
    obj.rotation_euler = (0, 0, 0)
    if length is not None:
        action["avp_sequence_time"] = length
        action["avp_sequence_loops"] = loops
    return action


@test(order=226)
def test_hierarchy_opened_movement_keeps_its_length_and_loop():
    """What the importer kept of a movement is written; Loop is for new ones."""
    there_and_back = [(1, (0, 0, 0)), (13, (0.5, 0, 0)), (25, (0, 0, 0))]
    one_way = [(1, (0, 0, 0)), (25, (0.5, 0, 0))]
    twice_as_long = [(1, (0, 0, 0)), (49, (0.5, 0, 0))]
    for loop in ("ALWAYS", "NEVER"):
        collection, upper, lower = _two_sticks()
        for obj in (upper, lower):
            # Ends as it began and was a second long, but its file said: holds,
            # length 0.
            _opened_track(obj, "seq3_sub0", there_and_back, 0, False)
            # Plays a second here to within a frame, and its file said 1.01 s
            # and goes round.
            _opened_track(obj, "seq3_sub1", one_way, 1010, True)
            # One pose, which plays a single frame here.
            _opened_track(obj, "seq3_sub2", [(1, (0.2, 0, 0))], 0, False)
            # Made in Blender: nothing kept.
            _opened_track(obj, "seq3_sub3", there_and_back, None, None)
            # Its file said one second, and it was made twice as long here.
            _opened_track(obj, "seq3_sub4", twice_as_long, 1000, False)
        data, notes, problems = _bake_file(collection, loop=loop)
        held, round_, pose, new, longer = _hierarchy_keys(data)["upper"]
        assert [entry[2] for entry in (held, round_, pose)] == [0, 1010, 0], (
            held[2], round_[2], pose[2])
        # A movement made longer is written as long as it plays, and said.
        assert longer[2] == 2000, longer[2]
        assert ("2.00 s as it plays here (its file had 1.00 s)" in notes[4]
                and notes[4].endswith("as its file did")), notes[4]
        assert held[3][-1][2] == 65530, held[3][-1]
        assert round_[3][-1][2] < 65530, round_[3][-1]
        # A single pose is one key a part, as in the game's files.
        assert len(pose[3]) == 1, pose[3]
        assert len(_hierarchy_keys(data)["lower"][2][3]) == 1
        assert notes[2].endswith("one pose, as its file had it"), notes[2]
        assert new[2] == 1000, new[2]
        assert (new[3][-1][2] < 65530) == (loop == "ALWAYS"), (loop, new[3][-1])
        assert "length 0 (one second, unless the game" in notes[0], notes[0]
        assert notes[0].endswith(
            "holds its last pose, as its file had it"), notes[0]
        assert notes[1].endswith("loops, as its file had it"), notes[1]
        assert "as its file had it" not in notes[3], notes[3]
        # Only the one told to go round that does not end as it begins is a
        # problem.
        assert len(problems) == 1, problems
        assert "'seq3_sub1' loops but does not end" in problems[0]


@test(order=227)
def test_hierarchy_note_claims_no_length_for_a_movement_opened_with_none():
    """Opened with length 0 and played longer: the line quotes no file."""
    # The importer marks a movement with 0 in two cases: its file had 0, or its
    # file keeps the length once for the whole movement and not on each part
    # (the editor's own format, where a model came in two seconds long with 0
    # on every action). The export cannot tell the two apart, so its line says
    # what is known: it plays this long here, and it was opened with no length
    # of its own. A length that did come from the file is still quoted.
    two_seconds = [(1, (0, 0, 0)), (49, (0.5, 0, 0))]
    collection, upper, lower = _two_sticks()
    for obj in (upper, lower):
        _opened_track(obj, "seq3_sub0", two_seconds, 0, False)
        _opened_track(obj, "seq3_sub1", two_seconds, 1000, False)
    data, notes, _problems = _bake_file(collection)
    none_kept, one_second_kept = _hierarchy_keys(data)["upper"]
    assert (none_kept[2], one_second_kept[2]) == (2000, 2000), (
        none_kept[2], one_second_kept[2])
    assert ("2.00 s as it plays here (it was opened with no length of its own)"
            in notes[0]), notes[0]
    assert "its file had" not in notes[0], notes[0]
    assert notes[0].endswith("as its file did"), notes[0]
    assert ("2.00 s as it plays here (its file had 1.00 s)"
            in notes[1]), notes[1]


@test(order=228)
def test_hierarchy_refuses_two_answers_for_one_movement():
    """A kept value changed on one part's action alone is named, not picked."""
    module = _hierarchy_export()
    keys = [(1, (0, 0, 0)), (25, (0.5, 0, 0))]
    for prop, other, said in (
            ("avp_sequence_loops", True, "two values of avp_sequence_loops"),
            ("avp_sequence_time", 900, "two values of avp_sequence_time"),
            ("avp_sequence_time", "soon", "is not a whole number"),
            ("avp_sequence_time", float("inf"), "is not a whole number")):
        collection, upper, lower = _two_sticks()
        _opened_track(upper, "seq3_sub0", keys, 1000, False)
        changed = _opened_track(lower, "seq3_sub0", keys, 1000, False)
        changed[prop] = other
        try:
            module.bake_hierarchy(bpy.context, collection)
        except ValueError as refused:
            assert said in str(refused), refused
            assert repr(changed.name) in str(refused), refused
        else:
            raise AssertionError(f"{prop} = {other!r} was written")
    # A length below 0 is no length: the movement is written as it plays.
    collection, upper, lower = _two_sticks()
    for obj in (upper, lower):
        _opened_track(obj, "seq3_sub0", keys, -5, False)
    data, _notes, _problems = _bake_file(collection)
    assert _hierarchy_keys(data)["upper"][0][2] == 1000


@test(order=229)
def test_hierarchy_single_pose_keeps_its_marks():
    """An opened movement written as one pose carries every mark of it."""
    collection, upper, lower = _two_sticks()
    for obj in (upper, lower):
        _opened_track(obj, "seq3_sub0", [(1, (0.2, 0, 0))], 0, False)
    strip = upper.animation_data.nla_tracks[0].strips[0]
    scene = bpy.context.scene
    scene.timeline_markers.clear()
    scene.timeline_markers.new("mark 0", frame=int(strip.frame_start))
    scene.timeline_markers.new("mark 2", frame=int(strip.frame_end))
    try:
        data, notes, problems = _bake_file(collection)
    finally:
        # A marker belongs to the scene and would mark the next test's keys.
        scene.timeline_markers.clear()
    assert not problems, problems
    keys = _hierarchy_keys(data)
    # The part the others hang on carries the marks, on its only key.
    assert [frame[3] for frame in keys["upper"][0][3]] == [1 | 4], keys
    assert [frame[3] for frame in keys["lower"][0][3]] == [0], keys
    assert "2 marks, one pose, as its file had it" in notes[0], notes


@test(order=230)
def test_hierarchy_says_the_names_the_game_asks_for():
    """Both names are said, and a model named like its file is pointed out."""
    module = _hierarchy_export()
    note, warning = module.name_notes("Template", "hnpchugger")
    assert "'Template'" in note and "'hnpchugger'" in note, note
    assert warning is None, warning
    # The game compares the file's name in any capitals.
    note, warning = module.name_notes("hnpchugger", "HNPCHUGGER")
    assert "'hnpchugger'" in note, note
    assert warning and "'Template'" in warning, warning


@test(order=231)
@_cases
def test_hierarchy_turn_keeps_its_way():
    """A turn keeps its sum and never steps half a circle between two keys:
    through a whole export, and in the thinning of a loop alone."""
    keyframes = load_package_module("rif.keyframes")

    def hierarchy_long_turn_keeps_its_way():
        """270 degrees between two keys stays 270, in steps under half a
        circle."""
        collection, _upper, lower = _two_sticks()
        _key_part(lower, "rotation_euler",
                  [(1, (0, 0, 0)), (25, (0, 0, 4.71238898038469))])
        data, _notes, problems = _bake_file(collection)
        assert not problems, problems
        frames = _hierarchy_keys(data)["lower"][0][3]
        steps = [keyframes.turn_between(a[0], b[0])
                 for a, b in zip(frames, frames[1:])]
        assert max(steps) < 180.0 and abs(sum(steps) - 270.0) < 0.1, steps

    def hierarchy_spin_never_leaves_half_a_turn():
        """A steady full turn from a tilted start keeps its keys well under
        180."""
        from mathutils import Quaternion
        tilt = Quaternion((1.0, 0.0, 0.0), 0.5)
        for steps in (24, 25, 30, 60, -24, -60):
            samples = []
            way, steps = 1 if steps > 0 else -1, abs(steps)
            for step in range(steps + 1):
                turn = tilt @ Quaternion(
                    (0.0, 0.0, 1.0), way * 6.283185307179586 * step / steps)
                samples.append((step / steps, (0.0, 0.0, 0.0),
                                (turn.x, turn.y, turn.z, turn.w)))
            frames = keyframes.frames_from_samples(samples, True)
            turns = [frame[0] for frame in frames] + [frames[0][0]]
            gaps = [keyframes.turn_between(a, b)
                    for a, b in zip(turns, turns[1:])]
            assert max(gaps) < 121.0, (steps, gaps)
            assert abs(sum(gaps) - 360.0) < 0.1, (steps, gaps)
            assert len(frames) < 6, (steps, len(frames))

    return (hierarchy_long_turn_keeps_its_way,
            hierarchy_spin_never_leaves_half_a_turn)


@test(order=232)
@_cases
def test_radius_reaches_from_the_origin():
    """The radius of a shape is measured from its origin, not its middle: for
    a part of a model, and for a piece an object breaks into."""
    collection, upper, _lower = _two_sticks()
    # The stick hangs 1 m down from its hinge and is 0.1 x 0.06 m wide.
    reach = (50 ** 2 + 30 ** 2 + 1000 ** 2) ** 0.5

    def hierarchy_radius_reaches_from_the_hinge():
        """The radius of a part is measured from its hinge."""
        data, _notes, _problems = _bake_file(collection)
        headers = _all_chunk_payloads(data, "SHPHEAD1")
        assert len(headers) == 2, len(headers)
        for header in headers:
            assert abs(struct.unpack_from("<f", header, 32)[0] - reach) < 0.01
        for centre in _all_chunk_payloads(data, "SHPCENTR"):
            assert abs(struct.unpack_from("<f", centre, 12)[0] - reach) < 0.01

    def piece_radius_reaches_from_its_origin():
        """A piece that hangs from its origin has the radius measured from
        there."""
        upper.rif_fragments = True
        chunk = sys.modules[f"{PACKAGE_NAME}.rif.builder"]._fragments_for(upper)
        (header,) = _all_chunk_payloads(chunk.serialize(), "SUBSHPHD")
        assert abs(struct.unpack_from("<f", header, 16)[0] - reach) < 0.01

    return (hierarchy_radius_reaches_from_the_hinge,
            piece_radius_reaches_from_its_origin)


@test(order=233)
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


@test(order=234)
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


@test(order=235)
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


@test(order=236)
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


@test(order=237)
def test_hierarchy_key_between_frames_is_kept():
    """The tip of a movement keyed between two frames is not cut off."""
    collection, _upper, lower = _two_sticks()
    _key_part(lower, "location",
              [(1, (0, 0, -1)), (7.5, (0.3, 0, -1)), (25, (0, 0, -1))])
    data, _notes, _problems = _bake_file(collection)
    frames = _hierarchy_keys(data)["lower"][0][3]
    assert (300, 0, -1000) in [frame[1] for frame in frames], frames
    assert [frame[2] for frame in frames] == [0, round(6.5 / 24 * 65536)], frames


@test(order=238)
def test_hierarchy_marker_in_the_timeline_marks_a_key():
    """A marker named "mark 0" puts the game's first mark on a key at its frame."""
    collection, upper, _lower = _two_sticks()
    # A straight swing, so thinning alone would leave no key at frame 9.
    _key_part(upper, "rotation_euler", [(1, (0, 0, 0)), (25, (0.8, 0, 0))])
    scene = bpy.context.scene
    scene.timeline_markers.new("mark 0", frame=9)
    scene.timeline_markers.new("Mark 2", frame=9)
    scene.timeline_markers.new("landmark 1", frame=5)
    scene.timeline_markers.new("mark 24", frame=5)
    try:
        data, notes, problems = _bake_file(collection)
    finally:
        scene.timeline_markers.clear()
    keys = _hierarchy_keys(data)
    marked = [(frame[2], frame[3]) for frame in keys["upper"][0][3] if frame[3]]
    assert marked == [(round(8 / 24 * 65530), 5)], keys["upper"]
    assert not any(frame[3] for frame in keys["lower"][0][3]), keys["lower"]
    assert "2 marks," in notes[0], notes
    # There is no mark 24, and that is said.
    assert len(problems) == 1 and "0 to 23" in problems[0], problems


@test(order=239)
def test_hierarchy_marker_on_an_action_follows_its_strip():
    """A marker kept on an action marks the track that plays the action."""
    collection, upper, lower = _two_sticks()
    for obj, name in ((upper, "seq3_sub1"), (upper, "seq4_sub0"),
                      (lower, "seq3_sub1")):
        _key_part(obj, "rotation_euler", [(1, (0, 0, 0)), (11, (0.5, 0, 0)),
                                          (21, (0, 0, 0))])
        action = obj.animation_data.action
        if (obj, name) == (lower, "seq3_sub1"):
            # On the child: the mark still goes to the part all others hang on.
            action.pose_markers.new("mark 1").frame = 6
            action.pose_markers.new("seq4_sub0 mark 5").frame = 6
        if (obj, name) == (upper, "seq4_sub0"):
            # On the action's first frame: once, not again where the strip ends.
            action.pose_markers.new("mark 2").frame = 1
        obj.animation_data.action = None
        track = obj.animation_data.nla_tracks.new()
        track.name = name
        # Played from frame 11 on, at half speed.
        track.strips.new(name, 11, action).scale = 2.0
        obj.rotation_euler = (0, 0, 0)
    scene = bpy.context.scene
    scene.timeline_markers.new("seq4_sub0 mark 0", frame=31)
    scene.timeline_markers.new("mark 0", frame=15)
    scene.timeline_markers.new("seq9_sub0 mark 0", frame=15)
    scene.timeline_markers.new("seq4_sub0 mark 3", frame=90)
    try:
        data, notes, problems = _bake_file(collection)
    finally:
        scene.timeline_markers.clear()
    keys = {entry[:2]: entry[3] for entry in _hierarchy_keys(data)["upper"]}
    assert [(frame[2], frame[3]) for frame in keys[(3, 1)] if frame[3]] == [
        (round(10 / 40 * 65536), 2)], keys[(3, 1)]
    assert [(frame[2], frame[3]) for frame in keys[(4, 0)] if frame[3]] == [
        (0, 4), (round(20 / 40 * 65536), 1)], keys[(4, 0)]
    # The fourth is the child without a track for the second movement.
    assert len(problems) == 5, problems
    assert "names a mark but not its track" in problems[0], problems
    assert "not exported" in problems[1], problems
    assert "Name it 'mark 5'" in problems[2], problems
    assert "outside 'seq4_sub0'" in problems[4], problems


@test(order=240)
def test_hierarchy_says_when_no_strip_plays_a_marker():
    """A marker on a frame of its action that the track does not play is named."""
    collection, upper, _lower = _two_sticks()
    _key_part(upper, "rotation_euler", [(1, (0, 0, 0)), (11, (0.5, 0, 0)),
                                        (21, (0, 0, 0))])
    action = upper.animation_data.action
    action.pose_markers.new("mark 0").frame = 15
    upper.animation_data.action = None
    track = upper.animation_data.nla_tracks.new()
    track.name = "seq0_sub0"
    first = track.strips.new("first", 1, action)
    first.action_frame_end = 11
    upper.rotation_euler = (0, 0, 0)
    data, _notes, problems = _bake_file(collection)
    keys = _hierarchy_keys(data)["upper"][0][3]
    assert not any(frame[3] for frame in keys), keys
    assert len(problems) == 1 and "'mark 0'" in problems[0] \
        and "'seq0_sub0' does not play" in problems[0], problems
    # A second strip of the same track plays that frame: written, nothing said.
    second = track.strips.new("second", int(first.frame_end) + 1, action)
    second.action_frame_start = 11
    data, notes, problems = _bake_file(collection)
    keys = _hierarchy_keys(data)["upper"][0][3]
    assert [frame[3] for frame in keys if frame[3]] == [1], keys
    assert "1 mark," in notes[0] and not problems, (notes, problems)


@test(order=241)
def test_hierarchy_marks_survive_thinning_and_the_end_of_a_round():
    """A mark is never lost with a key that is left out."""
    keyframes = sys.modules[f"{PACKAGE_NAME}.rif.keyframes"]
    still = [(step / 10, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))
             for step in range(11)]
    frames = keyframes.frames_from_samples(still, False, True, {4: 1})
    assert [(frame[2], frame[3]) for frame in frames] == [
        (0, 0), (26212, 1), (65530, 0)], frames
    # A round leaves its last key out. A mark there is due at the end, also
    # when the round is played once, so it gets the last key that goes round.
    frames = keyframes.frames_from_samples(still, True, True, {10: 2, 0: 1})
    assert [(frame[2], frame[3]) for frame in frames] == [
        (0, 1), (65529, 2)], frames
    assert len(keyframes.frames_from_samples(still, True, True)) == 1
    # Two samples in one step of the file's clock share one key.
    close = [(0.0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)),
             (0.5, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)),
             (0.500001, (9.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)),
             (1.0, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))]
    frames = keyframes.frames_from_samples(close, False, False, {1: 4})
    assert [(frame[1], frame[2], frame[3]) for frame in frames] == [
        ((0, 0, 0), 0, 0), ((9, 0, 0), 32765, 4), ((0, 0, 0), 65530, 0)], frames


@test(order=242)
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


@test(order=243)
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


@test(order=244)
@_cases
def test_hierarchy_puts_back_what_is_keyed():
    """What is keyed on a part is put back as it stood: after an export, and
    for a property whose name has a bracket in it."""
    collection, upper, lower = _two_sticks()

    def hierarchy_puts_back_every_keyed_value():
        """A keyed influence or property does not leak, nor stay after
        export."""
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
        _key_part(lower, "rotation_euler",
                  [(1, (0, 0, 0)), (11, (0.5, 0, 0))])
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

    def hierarchy_puts_back_a_property_with_a_bracket_in_its_name():
        """The path of a custom property is cut where its name begins."""
        module = _hierarchy_export()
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

    return (hierarchy_puts_back_every_keyed_value,
            hierarchy_puts_back_a_property_with_a_bracket_in_its_name)


@test(order=245)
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


@test(order=246)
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


@test(order=247)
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


@test(order=248)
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


@test(order=249)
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


@test(order=250)
def test_hierarchy_summary_tells_what_will_be_written():
    """The export window names the model, counts its parts and lists each
    sequence with its length, and plays nothing to find out."""
    module = _hierarchy_export()
    collection, upper, lower = _two_sticks("sticks")
    for obj, name, last in ((upper, "seq3_sub1", 13), (lower, "seq0_sub0", 25)):
        _key_part(obj, "rotation_euler", [(1, (0, 0, 0)), (last, (0.5, 0, 0))])
        action = obj.animation_data.action
        obj.animation_data.action = None
        track = obj.animation_data.nla_tracks.new()
        track.name = name
        track.strips.new(name, 1, action)
        obj.rotation_euler = (0, 0, 0)
    bpy.context.scene.frame_set(7)
    name, parts, rows = module.export_summary(bpy.context, collection)
    assert (name, parts) == ("sticks", 2), (name, parts)
    # 24 frames a second: 24 frames last one second, 12 half of one, said in
    # milliseconds. Whether a new sequence goes round is for the Loop setting,
    # so it is not said here.
    assert rows == [("seq0_sub0", 1000, None), ("seq3_sub1", 500, None)], rows
    assert bpy.context.scene.frame_current == 7

    # The window keeps both readings, so its list follows Animation Mode: each
    # track as a sequence, or the playback range as one.
    from types import SimpleNamespace

    class Rows(list):
        """Stand-in for the window's list of lines."""

        def add(self):
            """Add an empty line and return it, as Blender's list does."""
            self.append(SimpleNamespace())
            return self[-1]

    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, 37
    # The lines are kept on the window manager, not on the export: what an
    # export carries, Blender prints after its name in the Info editor.
    operators = load_operators()
    carried = operators.RIF_OT_export_hierarchy.__annotations__
    assert not [name for name, kept in carried.items()
                if kept.function is bpy.props.CollectionProperty], carried
    lists = SimpleNamespace(track_sequences=Rows([0]), scene_sequences=Rows())
    window = SimpleNamespace()
    context = SimpleNamespace(
        scene=scene, collection=collection, view_layer=bpy.context.view_layer,
        window_manager=SimpleNamespace(rif_hud_export_lists=lists))
    operators.RIF_OT_export_hierarchy._read_summary(window, context)
    assert window._summary == {"NLA_TRACKS": ("sticks", 2),
                               "SCENE": ("sticks", 2)}, window._summary
    assert [(row.name, row.length_ms, row.goes_round)
            for row in lists.track_sequences] == [
        ("seq0_sub0", 1000, -1), ("seq3_sub1", 500, -1)], lists.track_sequences
    assert [(row.name, row.length_ms, row.goes_round)
            for row in lists.scene_sequences] == [
        ("seq0_sub0", 1500, -1)], lists.scene_sequences
    # A window that closes leaves the lines alone. Asked for a second time,
    # the export opens its new window before the old one closes, and an old
    # window that emptied them would leave the new one with nothing to show.
    assert "cancel" not in vars(operators.RIF_OT_export_hierarchy)
    # They are emptied when the next window opens, and filled for it,
    operators.RIF_OT_export_hierarchy._read_summary(window, context)
    assert len(lists.track_sequences) == 2, lists.track_sequences
    assert len(lists.scene_sequences) == 1, lists.scene_sequences
    # and when an export starts.
    operators._forget_export_window_lists(context)
    assert not lists.track_sequences and not lists.scene_sequences, lists
    operators.RIF_OT_export_hierarchy._read_summary(window, context)
    assert len(lists.track_sequences) == 2, lists.track_sequences

    # A model opened from a file keeps what its file said on every action:
    # the length in milliseconds, 0 for "the game decides", and whether the
    # sequence loops. Left as long as it was opened, a sequence is listed with
    # that length: the importer shows a length of 0 as one second, which is
    # what `lower` plays here.
    def written():
        """Return what the export writes, in the form of the window's rows."""
        return [(entry["name"], entry["time_ms"], entry["goes_round"])
                for entry in module.bake_hierarchy(bpy.context, collection)[1]]

    for obj, length, loops in ((upper, 500, True), (lower, 0, False)):
        action = obj.animation_data.nla_tracks[0].strips[0].action
        action["avp_sequence_time"] = length
        action["avp_sequence_loops"] = loops
    rows = module.export_summary(bpy.context, collection)[2]
    assert rows == [("seq0_sub0", 0, False), ("seq3_sub1", 500, True)], rows
    # The summary and the export read length and loop in one place, so each
    # line is what the export writes.
    assert rows == written(), written()

    # Made three times as long in Blender, the sequence is written as long as
    # it plays, and the window lists that length and not the file's.
    strip = upper.animation_data.nla_tracks[0].strips[0]
    strip.scale = 3.0
    rows = module.export_summary(bpy.context, collection)[2]
    assert rows == [("seq0_sub0", 0, False), ("seq3_sub1", 1500, True)], rows
    assert rows == written(), written()
    strip.scale = 1.0

    # Parts that disagree are refused by the export, and the window says so
    # with the same words instead of listing anything.
    track = lower.animation_data.nla_tracks.new()
    track.name = "seq3_sub1"
    other = bpy.data.actions.new("other")
    other["avp_sequence_time"] = 700
    other["avp_sequence_loops"] = True
    track.strips.new("seq3_sub1", 1, other)
    try:
        module.export_summary(bpy.context, collection)
    except ValueError as exc:
        assert "'seq3_sub1' has two values of avp_sequence_time" in str(exc), exc
    else:
        raise AssertionError("a sequence with two lengths was listed")
    operators.RIF_OT_export_hierarchy._read_summary(window, context)
    assert "has two values of" in window._summary["NLA_TRACKS"], window._summary
    assert not lists.track_sequences, lists.track_sequences

    # A collection the export refuses is not listed either: the window gives
    # the export's own reason, in both modes. Here a part hangs on nothing.
    lower.parent = None
    try:
        module.export_summary(bpy.context, collection, "SCENE")
    except ValueError as exc:
        assert "hangs on exactly one part" in str(exc), exc
    else:
        raise AssertionError("a collection with two roots was listed")
    operators.RIF_OT_export_hierarchy._read_summary(window, context)
    assert all("hangs on exactly one part" in reason
               for reason in window._summary.values()), window._summary
    assert not lists.scene_sequences, lists.scene_sequences

    # A fault in reading the scene that is no refusal of the export's must
    # not keep the window shut: it is shown in words, for both modes, and
    # nothing is listed.
    def broken(*_args):
        raise RuntimeError("the scene could not be read")

    reader, operators.export_summary = operators.export_summary, broken
    try:
        operators.RIF_OT_export_hierarchy._read_summary(window, context)
    finally:
        operators.export_summary = reader
    assert all(reason == "The sequences could not be listed: RuntimeError: "
               "the scene could not be read"
               for reason in window._summary.values()), window._summary
    assert not lists.track_sequences and not lists.scene_sequences, lists

    # With no tracks, what plays now is the one sequence.
    collection, _upper, lower = _two_sticks()
    _key_part(lower, "rotation_euler", [(1, (0, 0, 0)), (49, (0.5, 0, 0))])
    assert module.export_summary(bpy.context, collection)[2] == [
        ("seq0_sub0", 2000, None)]

    # Two tracks that are the same sequence cannot be listed, and say why.
    collection, upper, lower = _two_sticks()
    for obj, name in ((upper, "seq3_sub1"), (lower, "seq03_sub01")):
        _key_part(obj, "rotation_euler", [(1, (0, 0, 0)), (13, (0.5, 0, 0))])
        action = obj.animation_data.action
        obj.animation_data.action = None
        track = obj.animation_data.nla_tracks.new()
        track.name = name
        track.strips.new(name, 1, action)
    try:
        module.export_summary(bpy.context, collection)
    except ValueError as exc:
        assert "are both sequence 3, 1" in str(exc), exc
    else:
        raise AssertionError("two tracks of one number were listed")


class _SummaryLayout(_RecordingLayout):
    """The recording layout, with the two calls the export window adds."""

    def split(self, **_kwargs):
        """Return a nested layout that records into the same list."""
        return self

    def template_list(self, list_type, _list_id, _data, prop, *_rest,
                      **_kwargs):
        """Record a list and the property it shows."""
        self.calls.append(("list", list_type, prop))


@test(order=251)
def test_hierarchy_window_shows_what_will_be_written():
    """Above its settings the export window shows the model, its parts, its
    sequences, and one line for each sequence. An error is shown as it is."""
    from types import SimpleNamespace
    operators = load_operators()
    panel = operators.RIF_OT_export_hierarchy._draw_summary
    lists = SimpleNamespace(track_sequences=[0] * 11, scene_sequences=[0])
    context = SimpleNamespace(
        collection=SimpleNamespace(name="sticks"),
        window_manager=SimpleNamespace(rif_hud_export_lists=lists))
    layout = _SummaryLayout(record_icons=True)

    def drawn(window):
        layout.reset()
        panel(window, layout, context)
        return [call[1:] if call[0] == "list" else call[1]
                for call in layout.calls]

    # The list is the one of the Animation Mode that is chosen, and so is an
    # error: here the tracks cannot be listed and the playback range can.
    window = SimpleNamespace(
        animation_mode="NLA_TRACKS",
        _summary={"NLA_TRACKS": ("pred_hud", 23), "SCENE": ("pred_hud", 23)})
    assert drawn(window) == [
        "pred_hud", "Parts", "23", "Sequences", "11",
        ("RIF_UL_export_sequences", "track_sequences")]
    window.animation_mode = "SCENE"
    assert drawn(window) == [
        "pred_hud", "Parts", "23", "Sequences", "1",
        ("RIF_UL_export_sequences", "scene_sequences")]
    refusal = ("A hierarchy hangs on exactly one part, and 8 objects in "
               "'pred_hud_Geometry' have no parent in it")
    window._summary["NLA_TRACKS"] = refusal
    assert drawn(window)[-1] == ("RIF_UL_export_sequences", "scene_sequences")
    window.animation_mode = "NLA_TRACKS"
    # Blender cuts a long label in its middle, so the reason is drawn on as
    # many lines as the panel's width asks for, and no word of it is lost.
    for width, longest in ((240, 30), (480, 66)):
        context.region = SimpleNamespace(width=width)
        name, *lines = drawn(window)
        assert name == "sticks" and " ".join(lines) == refusal, lines
        assert len(lines) > 1 and max(map(len, lines)) <= longest, lines
    del context.region
    assert drawn(SimpleNamespace(animation_mode="SCENE")) == ["sticks"]

    # One line: name, length, and whether it loops. A sequence opened from a
    # file says so itself whatever Loop is; a new one takes it from Loop.
    line = operators.RIF_UL_export_sequences.draw_item
    for item, loop, words in (
            (("seq0_sub0", 1000, 1), "NEVER", ["seq0_sub0", "1.00 s", "Loops"]),
            (("seq3_sub1", 0, 0), "ALWAYS", ["seq3_sub1", "By game", "Holds"]),
            (("wave", 500, -1), "AUTO", ["wave", "0.50 s", "Auto"]),
            (("wave", 500, -1), "ALWAYS", ["wave", "0.50 s", "Loops"]),
            (("wave", 500, -1), "NEVER", ["wave", "0.50 s", "Holds"])):
        layout.reset()
        row = SimpleNamespace(name=item[0], length_ms=item[1],
                              goes_round=item[2])
        export = SimpleNamespace(loop_mode=loop)
        browser = SimpleNamespace(
            space_data=SimpleNamespace(active_operator=export))
        line(None, browser, layout, None, row, 0, None, "", 0)
        assert [call[1] for call in layout.calls] == words, layout.calls
    # Drawn where no export's window is open, a row of a new sequence still
    # draws, as for Auto.
    layout.reset()
    line(None, SimpleNamespace(space_data=None), layout, None, row, 0, None,
         "", 0)
    assert [call[1] for call in layout.calls] == ["wave", "0.50 s", "Auto"]


@test(order=252)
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


@test(order=253)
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


@test(order=254)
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


@test(order=255)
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
