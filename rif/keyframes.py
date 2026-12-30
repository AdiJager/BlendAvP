"""Turn sampled poses into the keys of a movement.

Plain Python, no `bpy`, so the rules can be tested on numbers alone. A sample is
`(when, position, orientation)`: `when` is a share of the movement from 0 to 1,
`position` is in millimetres and `orientation` is `(x, y, z, w)`, both measured
from the parent.

The game draws a straight line between two places and turns the short way between
two orientations. Everything here follows from that.
"""
from bisect import bisect_left
from math import acos, asin, degrees, sin

from .chunks.hierarchy_anim import HOLD_START, SEQUENCE_UNITS

# A key is dropped when the line between the keys around it gives its pose this
# closely. Half a millimetre is the rounding of the file itself.
PLACE_TOLERANCE_MM = 0.5
TURN_TOLERANCE_DEG = 0.1

# Two keys half a turn apart give the game no way to know which way to go, and
# rounding decides. The turn between two kept keys stays well below that.
WIDEST_KEPT_TURN_DEG = 120.0

# A sample this near a key's moment has looked at that key. Half a step of the
# file's clock: two keys of one part are never nearer than a whole one.
MOMENT_TOLERANCE = 0.5 / SEQUENCE_UNITS


def turn_between(first, second):
    """Return the angle in degrees between two orientations, the short way."""
    # A quaternion and its negative are the same orientation, so the nearer of the
    # two counts. Their distance is 2 sin(angle / 4), which keeps small angles
    # that the usual dot product loses to rounding.
    chord = min(distance_between(first, second),
                distance_between(first, [-value for value in second]))
    return degrees(4.0 * asin(min(1.0, chord / 2.0)))


def blend_turn(first, second, share):
    """Return the orientation `share` of the way from first to second."""
    dot = sum(a * b for a, b in zip(first, second))
    if dot < 0.0:
        second = tuple(-value for value in second)
        dot = -dot
    if dot > 0.99999:
        mixed = [a + (b - a) * share for a, b in zip(first, second)]
    else:
        angle = acos(min(1.0, dot))
        near = sin((1.0 - share) * angle) / sin(angle)
        far = sin(share * angle) / sin(angle)
        mixed = [a * near + b * far for a, b in zip(first, second)]
    length = sum(value * value for value in mixed) ** 0.5
    return tuple(value / length for value in mixed)


def distance_between(first, second):
    """Return the straight distance between two points."""
    return sum((a - b) ** 2 for a, b in zip(first, second)) ** 0.5


def _blend_straight(first, second, share):
    """Return the orientation Blender shows `share` of the way."""
    sign = -1.0 if sum(a * b for a, b in zip(first, second)) < 0.0 else 1.0
    mixed = [a + (b * sign - a) * share for a, b in zip(first, second)]
    length = sum(value * value for value in mixed) ** 0.5
    return tuple(value / length for value in mixed)


def _miss(sample, before, after, blend=blend_turn):
    """Return how far the line between two samples misses one, in tolerances."""
    span = after[0] - before[0]
    share = (sample[0] - before[0]) / span if span > 0.0 else 0.0
    place = [a + (b - a) * share for a, b in zip(before[1], after[1])]
    turn = blend(before[2], after[2], share)
    return max(distance_between(sample[1], place) / PLACE_TOLERANCE_MM,
               turn_between(sample[2], turn) / TURN_TOLERANCE_DEG)


def thin_samples(samples, keep=()):
    """Return the samples needed to draw the same movement.

    The first and the last always stay, and so does every index in `keep`. The
    rest is split at its worst point until no dropped sample is missed by more
    than the tolerances, and again until no span turns further than
    WIDEST_KEPT_TURN_DEG, so a spin keeps going the way it went.
    """
    if len(samples) < 3:
        return list(samples)
    fixed = sorted({0, len(samples) - 1, *keep})
    wanted = set(fixed)
    spans = list(zip(fixed, fixed[1:]))
    # Added up from sample to sample: measured from end to end, 270 degrees
    # one way looks like 90 the other way.
    turned = [0.0]
    for before, after in zip(samples, samples[1:]):
        turned.append(turned[-1] + turn_between(before[2], after[2]))
    while spans:
        low, high = spans.pop()
        worst, worst_miss = None, 1.0
        for index in range(low + 1, high):
            miss = _miss(samples[index], samples[low], samples[high])
            if miss > worst_miss:
                worst, worst_miss = index, miss
        if (worst is None and high - low > 1
                and turned[high] - turned[low] > WIDEST_KEPT_TURN_DEG):
            middle = (turned[low] + turned[high]) / 2.0
            worst = min(range(low + 1, high),
                        key=lambda index: abs(turned[index] - middle))
        if worst is not None:
            wanted.add(worst)
            spans += [(low, worst), (worst, high)]
    return [samples[index] for index in sorted(wanted)]


def returns_to_start(samples):
    """True when the last pose is the first one, so the movement can go round."""
    return _miss(samples[-1], samples[0], samples[0]) <= 1.0


def key_moments(frames):
    """Return when each key of a part stands, as a share of its movement."""
    moments = [frame[2] / SEQUENCE_UNITS for frame in frames]
    if frames and frames[-1][2] >= HOLD_START:
        moments[-1] = 1.0
    return moments


def drawn_from(samples, frames):
    """True when these samples are what Blender draws from a file's own frames.

    Blender blends the four numbers of two orientations in a straight line, and
    the game turns evenly. Between keys far apart the two differ by degrees, so
    a movement nobody changed must not be written from what Blender shows.

    Every key needs a sample at its own moment. A key deleted in the scene is
    seen nowhere else when its two neighbours stand within one frame of it.
    Where nothing was looked at, nothing is known: the answer is then False,
    and the part is written as the scene shows it.
    """
    if not frames:
        return False
    moments = key_moments(frames)
    looked_at = [sample[0] for sample in samples]
    for moment in moments:
        index = bisect_left(looked_at, moment - MOMENT_TOLERANCE)
        if (index == len(looked_at)
                or looked_at[index] > moment + MOMENT_TOLERANCE):
            return False
    keys = [(moment, place, turn) for moment, (turn, place, _start, _flags)
            in zip(moments, frames)]
    if frames[-1][2] < HOLD_START:
        keys.append((1.0,) + keys[0][1:])
    after = 1
    for sample in samples:
        while after < len(keys) - 1 and keys[after][0] < sample[0]:
            after += 1
        if _miss(sample, keys[after - 1], keys[after], _blend_straight) > 1.0:
            return False
    return True


def frames_from_samples(samples, goes_round, optimize=True, marks=None):
    """Return the frames of one part for one movement.

    A movement that goes round leaves its end out: the game itself moves from the
    last key back to the first. Any other ends on a key at HOLD_START.

    `marks` is `{index of a sample: flags}`. The game acts on a mark when it
    reaches the key that carries it, so such a sample always becomes a key, and
    a mark is never lost with a key that is left out.
    """
    marks = dict(marks or {})
    if len(samples) == 1:
        _when, position, orientation = samples[0]
        return [(tuple(orientation), _whole(position), 0, marks.get(0, 0))]
    samples = [tuple(sample[:3]) + (marks.get(index, 0),)
               for index, sample in enumerate(samples)]
    if goes_round:
        # Where the game will really go at the end, which is what the keys
        # before it have to be thinned against.
        samples[-1] = (1.0,) + samples[0][1:3] + samples[-1][3:]
    if optimize:
        samples = thin_samples(samples, keep=marks)
    units = SEQUENCE_UNITS if goes_round else HOLD_START
    frames = []
    late = None
    for when, position, orientation, flags in samples:
        start = int(round(when * units))
        if frames and start <= frames[-1][2]:
            # Two samples in one step of the file's clock: the later one wins, so
            # that the pose a movement ends on is never the one left out.
            frames[-1] = (tuple(orientation), _whole(position),
                          frames[-1][2], frames[-1][3] | flags)
            continue
        if goes_round and start >= HOLD_START:
            # A key this late would be held instead of going round, so it is
            # left out: the game itself goes on to the first key. Not its
            # marks. A round can be played once, and they are due at its end,
            # so they get the last key that still goes round. They cannot go on
            # the first key: the game raises that one's as the movement starts.
            if flags:
                late = (tuple(orientation), _whole(position), HOLD_START - 1,
                        flags | (late[3] if late else 0))
            continue
        frames.append((tuple(orientation), _whole(position), start, flags))
    if late and frames[-1][2] >= late[2]:
        frames[-1] = frames[-1][:3] + (frames[-1][3] | late[3],)
    elif late:
        frames.append(late)
    return frames


def _whole(position):
    """Return a place in whole millimetres, which is all the file holds."""
    return tuple(int(round(value)) for value in position)
