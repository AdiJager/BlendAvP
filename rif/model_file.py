"""Put new keys into a model file that exists, and leave the rest of it alone.

A model file holds far more than its movements, and nothing here reads or
rewrites that: the chunks on the way to a changed OBANALLS get their new length,
and every other byte is copied.

Some keys also carry marks: this is when the claw hurts, this is when a sound
starts. The game acts on a mark when the movement reaches its key
(`HModel.c:872`), so a mark is kept by putting it at the same share of the new
movement, on a key of its own if there is none.
"""
import contextlib
import os
import struct

from .chunks.hierarchy_anim import (HOLD_START, SEQUENCE_UNITS,
                                    HierarchyKeysChunk)
from .keyframes import blend_turn, drawn_from, key_moments
from .shape_reader import children

# What the bits of a key's flags mean (`animobs.hpp`). The rest are marks the
# game reads by movement: a hit, a shot, a shell going in.
FLAG_BASE_POSE = 0x80000000
FLAG_SOUND = 0x7F000000

# Parts hang on parts. The deepest of the shipped models goes 14 down; a file
# that goes much deeper was not made by the game's tools, and is not read.
MOST_PARTS_DEEP = 64


def keep_original(path, original):
    """Keep the bytes the file had at first beside it, and return their path.

    A backup that is there already is never written again: after the second
    replacing, the file itself is no longer the original. It has a name of its
    own, because a `.bak` can be another program's.
    """
    backup = path.with_name(path.name + ".before-blendavp")
    if not backup.is_file():
        write_whole(backup, original)
    return backup


def write_whole(path, data):
    """Write a file beside `path` and swap it in once all of it is on the disk.

    A full disk or a crash on the way leaves the old file as it was.
    """
    part = path.with_name(path.name + ".part")
    try:
        with open(part, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(part, path)
    except OSError:
        with contextlib.suppress(OSError):
            part.unlink()
        raise


class ModelFile:
    """One hierarchy of a model file: its parts, their tree and their keys."""

    def __init__(self, data, hierarchy_name=""):
        """Read the hierarchy of that name, or the only one there is."""
        if data[:8] != b"REBINFF2":
            raise ValueError("This is not a RIF file")
        self.data = data
        found = [(start, end) for ident, start, end
                 in children(data, 12, len(data)) if ident == "OBJCHIER"]
        if not found:
            raise ValueError("The file holds no hierarchy")
        if len(found) > 1:
            names = [_hierarchy_name(data, *span) for span in found]
            if names.count(hierarchy_name) != 1:
                raise ValueError(
                    "The file holds several hierarchies. Name the collection "
                    "after one of them: " + ", ".join(names))
            found = [found[names.index(hierarchy_name)]]
        self.parents = {}
        self.keys = {}
        for ident, start, end in children(data, *found[0]):
            if ident == "OBJCHIER":
                self._read_part(start, end, None)

    def _read_part(self, start, end, parent, depth=1):
        """Read one part, then the parts that hang on it."""
        if depth > MOST_PARTS_DEEP:
            raise ValueError(f"The file's parts hang more than "
                             f"{MOST_PARTS_DEEP} deep, so it is not read")
        name, keys, below = "", None, []
        for ident, at, stop in children(self.data, start, end):
            if ident == "OBJHIERD":
                name = _text(self.data, at + 4, stop)
            elif ident == "OBANALLS":
                keys = (at, _read_keys(self.data, at, stop))
            elif ident == "OBANSEQS":
                raise ValueError("The file keeps its keys in the long form of "
                                 "the old level editor, which is not read yet")
            elif ident == "OBJCHIER":
                below.append((at, stop))
        if name in self.parents:
            raise ValueError(f"The file has two parts named {name!r}, so new "
                             f"keys could go to the wrong one")
        self.parents[name] = parent
        if keys is not None:
            self.keys[name] = keys
        for span in below:
            self._read_part(*span, name, depth + 1)

    def loops(self):
        """Return `{(number, sub_number): True, False or None}`.

        True goes round, False holds its last pose, None is a pose that stands
        still. From HOLD_START on the game holds a movement's last key.
        """
        last = {}
        for _at, sequences in self.keys.values():
            for number, sub_number, _time, frames in sequences:
                last[number, sub_number] = max(
                    [last.get((number, sub_number), 0)]
                    + [frame[2] for frame in frames[-1:]])
        return {key: start < HOLD_START if start else None
                for key, start in last.items()}

    def moments(self, number, sub_number):
        """Return when the keys of one movement stand, as shares of its length.

        Whoever plays the movement in the scene has to look at each of them, or
        a key that was deleted there would not be missed.
        """
        return {moment for _at, sequences in self.keys.values()
                for found, sub_found, _time, frames in sequences
                if (found, sub_found) == (number, sub_number)
                for moment in key_moments(frames)}

    def replace(self, sequences, parents, slack_ms=0.0):
        """Return `(bytes, notes, problems)` with these movements replaced.

        A part that still moves as its keys say keeps those keys as they are.

        sequences : what `hierarchy_export.bake_hierarchy` returns.
        parents   : {part: the part it hangs on in the scene}.
        slack_ms  : a length that differs by no more than this is the old one,
            rounded to a frame by whoever opened the file.
        """
        for name, parent in parents.items():
            if self.parents.get(name, "") != parent:
                raise ValueError(
                    f"{name!r} hangs on {self.parents.get(name)!r} in the file "
                    f"and on {parent!r} in the scene. A key is measured from "
                    f"the part above, so the two must be the same")
        notes = []
        problems = [f"{name!r} is not in the scene and keeps its old keys"
                    for name in sorted(set(self.keys) - set(parents))]
        problems += [f"{name!r} has no keys in the file, so its movement in "
                     f"{entry['name']!r} is left out"
                     for entry in sequences
                     for name in sorted(set(parents) - set(self.keys))
                     if len(entry["frames"][name]) > 1]
        problems += [f"The marks set in the scene for {entry['name']!r} are "
                     f"left out: {name!r}, the part they are written on, has "
                     f"no keys in the file"
                     for entry in sequences
                     for name, frames in sorted(entry["frames"].items())
                     if name not in self.keys
                     and any(frame[3] for frame in frames)]
        changed = {}
        lost = []
        loops = self.loops()
        for entry in sequences:
            same_end = loops[entry["number"], entry["sub_number"]] in {
                None, entry["goes_round"]}
            as_it_was = True
            kept = []
            times = set()
            still = all(len(frames) == 1 for frames in entry["frames"].values())
            for name, (at, before) in self.keys.items():
                after = changed.setdefault(at, list(before))
                for index, (number, sub_number, time_ms, old) in enumerate(
                        before):
                    if (number, sub_number) != (entry["number"],
                                                entry["sub_number"]):
                        continue
                    new_ms = entry["time_ms"]
                    if (time_ms == 0 or still
                            or abs(new_ms - time_ms) <= slack_ms):
                        # 0 leaves the length to the game, and stays that way.
                        # A single pose has no length to read in the scene.
                        new_ms = time_ms
                    times.add((time_ms, new_ms))
                    frames = old
                    if name in parents and not (same_end and drawn_from(
                            entry["samples"][name], old)):
                        as_it_was = False
                        frames = carry_marks(old, _as_many_keys(
                            old, entry["frames"][name]), entry["goes_round"],
                            lost)
                        problems += [
                            f"Two sounds of {name!r} in {entry['name']!r} "
                            f"fall on one key: sound {first} is kept and "
                            f"sound {second} is left out"
                            for first, second in lost]
                        del lost[:]
                    elif name in parents:
                        # The part moves as it did, and keeps its keys. Marks
                        # set in the scene are put on them all the same.
                        marked = [frame for frame in entry["frames"][name]
                                  if frame[3]]
                        frames = carry_marks(marked, old, entry["goes_round"])
                        as_it_was = as_it_was and frames == old
                    kept += [(name, start, flags)
                             for _turn, _place, start, flags in frames
                             if flags & ~FLAG_BASE_POSE]
                    after[index] = (number, sub_number, new_ms, frames)
            if as_it_was and all(old == new for old, new in times):
                notes.append(f"{entry['name']}: as it was in the file")
            else:
                notes.append(_replaced_note(entry["name"], times, kept))
        edits = {at - 12: HierarchyKeysChunk(new).serialize()
                 for at, new in changed.items()}
        body = _copy_with(self.data, 12, len(self.data), edits)
        return (b"REBINFF2" + struct.pack("<I", 12 + len(body)) + body,
                notes, problems)


def _as_many_keys(old, new):
    """Return the new frames, as one key where the file had one for one pose.

    A part that stands still through a movement has a single key in the file.
    Opened, it has a length like the rest, and played to its end it gives the
    same pose twice: at the start, and held at the end. The game shows the same
    with one key, so one is written, as it was.
    """
    if len(old) != 1 or len(new) < 2 or any(frame[3] for frame in new):
        return new
    turn, place = new[0][:2]
    if any(frame[:2] != (turn, place) for frame in new):
        return new
    return [(turn, place, 0, 0)]


def carry_marks(old, new, goes_round, lost=None):
    """Return the new frames with the marks of the old ones on them.

    Marks that meet on one key are joined. A sound is a number, and two of them
    joined would be a third: the first stays, and the pair goes into `lost`.
    """
    frames = list(new)
    for _turn, _place, start, flags in old:
        if not flags:
            continue
        if start >= HOLD_START and not goes_round:
            start = frames[-1][2]
        # A key this late would make a movement hold that should go round.
        start = min(start, HOLD_START - 1) if goes_round else start
        index = next((index for index, frame in enumerate(frames)
                      if frame[2] >= start), len(frames))
        if index == len(frames) or frames[index][2] != start:
            frames.insert(index, _frame_between(frames, index, start,
                                                goes_round))
        turn, place, start, there = frames[index]
        if there & FLAG_SOUND and flags & FLAG_SOUND:
            if (there ^ flags) & FLAG_SOUND and lost is not None:
                lost.append(((there & FLAG_SOUND) >> 24,
                             (flags & FLAG_SOUND) >> 24))
            flags &= ~FLAG_SOUND
        frames[index] = (turn, place, start, there | flags)
    return frames


def _frame_between(frames, index, start, goes_round):
    """Return the pose the game shows at `start`, as a frame without marks."""
    before = frames[index - 1]
    if index < len(frames):
        after, end = frames[index], frames[index][2]
    elif goes_round:
        after, end = frames[0], SEQUENCE_UNITS
    else:
        after, end = before, SEQUENCE_UNITS
    share = (start - before[2]) / (end - before[2])
    place = tuple(int(round(a + (b - a) * share))
                  for a, b in zip(before[1], after[1]))
    return blend_turn(before[0], after[0], share), place, start, 0


def _replaced_note(name, times, kept):
    """Return one line on a replaced movement: its length and its marks."""
    note = f"{name}: replaced"
    for time_ms, new_ms in sorted(times):
        if time_ms == 0:
            note += ", the game decides how long it takes"
        elif time_ms != new_ms:
            note += f", {new_ms / 1000.0:.2f} s instead of {time_ms / 1000.0:.2f}"
    if kept:
        note += ". Kept: " + ", ".join(
            f"{_mark_name(flags)} on {part} at {start * 100 // SEQUENCE_UNITS}%"
            for part, start, flags in sorted(kept, key=lambda mark: mark[1]))
    return note


def _mark_name(flags):
    """Return what a key's marks are, in words."""
    names = []
    if flags & FLAG_SOUND:
        names.append(f"sound {(flags & FLAG_SOUND) >> 24}")
    names += [f"mark {bit}" for bit in range(24) if flags & (1 << bit)]
    return " + ".join(names)


def _read_keys(data, start, end):
    """Return `[(number, sub_number, time_ms, frames)]` of one OBANALLS."""
    sequences = []
    try:
        count, = struct.unpack_from("<i", data, start)
        offset = start + 4
        for _index in range(count):
            size, number, sub_number, time_ms = struct.unpack_from(
                "<4i", data, offset)
            offset += 16
            if size < 0 or offset + size * 36 > end:
                raise ValueError("The file's keys are cut short")
            frames = []
            for values in struct.iter_unpack(
                    "<4f3iiI", data[offset:offset + size * 36]):
                frames.append((values[:4], values[4:7], values[7], values[8]))
            offset += size * 36
            # Every key of the shipped models stands inside its movement and
            # after the key before it. What is written here counts on both.
            moments = [frame[2] for frame in frames]
            if (any(not 0 <= moment < SEQUENCE_UNITS for moment in moments)
                    or any(later <= sooner for sooner, later
                           in zip(moments, moments[1:]))):
                raise ValueError(
                    "The file's keys do not stand in the order of their "
                    "moments, so it is not read")
            sequences.append((number, sub_number, time_ms, frames))
    except struct.error as exc:
        raise ValueError("The file's keys are cut short") from exc
    return sequences


def _copy_with(data, start, end, edits):
    """Return a container's payload with the chunks in `edits` replaced.

    `edits` is `{offset of a chunk's header: the whole new chunk}`.
    """
    result = bytearray()
    done = start
    for ident, at, stop in children(data, start, end):
        header = at - 12
        if header in edits:
            result += edits[header]
        elif ident == "OBJCHIER":
            body = _copy_with(data, at, stop, edits)
            result += data[header:header + 8]
            result += struct.pack("<I", 12 + len(body)) + body
        else:
            result += data[header:stop]
        done = stop
    return bytes(result + data[done:end])


def _hierarchy_name(data, start, end):
    """Return the name of an outer OBJCHIER."""
    for ident, at, stop in children(data, start, end):
        if ident == "OBHIERNM":
            return _text(data, at, stop)
    return ""


def _text(data, start, end):
    """Return a string that ends at its first zero."""
    return data[start:end].split(b"\0")[0].decode("latin-1")
