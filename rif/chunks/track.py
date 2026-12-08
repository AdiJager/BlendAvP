"""`OBJTRAK2` — the track data four strategies share.

`Track` (72), `TrackDestruct` (80), `Fan` (75) and `PlatLift` (54) all read this
chunk, and without it none of them works: `Fan` does not merely misbehave, it
trips `GLOBALASSERT(track)` in `Objsetup.cpp:1159`.

Layout from `OBCHUNK.HPP:401-448` and `OBCHUNK.CPP:1143-1175`:

    + 0  num_sections       i32
    + 4  sections[]         n * 76 B
           + 0  quat_start        4 * i32   (w, x, y, z)
           +16  quat_end          4 * i32
           +32  pivot_start       3 * i32
           +44  pivot_end         3 * i32
           +56  object_offset     3 * i32
           +68  time_for_section  i32
           +72  spare            i32
    +4+76n  flags           i32
    +8+76n  timer_start     i32

Payload is `12 + 76n`; the formula holds for all 663 chunks in the shipped
levels, with no exceptions.

Quaternions are **four floats in `(x, y, z, w)` order** -- `ChunkQuat`
(`CHNKTYPE.HPP:201-204`) is copied straight out of the payload by the loader
(`OBCHUNK.CPP:1246`), which then negates x, y and z to build the runtime `QUAT`
(`Objsetup.cpp:255-263`). The file therefore stores the **inverse** of the
orientation the game uses, which is what `conjugate` takes care of. Writing
16.16 ints here (the format of the `#if UseOldChunkLoader` branch, which this
build does not compile) made every track read as denormal noise.
* **`pivot_end` is a destination in the file but a delta at runtime.**
  `setup_track_controller` stores `pivot_travel = (pivot_end - pivot_start)`
  (`Objsetup.cpp:283`), so the pair means "from here to there", not two
  independent points.

`time_for_section` is seconds in 16.16 -- `65536` is one second. Retail's values
are 0.25, 0.5, 1, 2, 3, 5, 7 and 10 seconds, and it travels through the loader
unscaled, so the units are the file's own.
"""
from __future__ import annotations

import struct

from ..chunk_writer import Chunk

TRACK_SECTION_BYTES = 76
TRACK_PAYLOAD_BASE = 12

# `OBCHUNK.HPP:419-423`.
TRACK_FLAG_LOOP = 0x00000001
TRACK_FLAG_PLAYING_AT_START = 0x00000002
TRACK_FLAG_LOOP_BACK_AND_FORTH = 0x00000004
TRACK_FLAG_USE_TRACK_SMOOTHING = 0x00000008
# Set by the loader on read (`OBCHUNK.CPP:1226`), never stored in a file.
TRACK_FLAG_QUAT_PROBLEM_SORTED = 0x80000000

ONE_FIXED = 1 << 16


def _fixed(value):
    """Convert a float to 16.16 fixed point, rounding to nearest."""
    return int(round(float(value) * ONE_FIXED))


class TrackSection:
    """One straight run of a track: a start, an end, and how long it takes.

    `pivot_start` and `pivot_end` are millimetres in the level's own frame. The
    engine turns the pair into `pivot_travel`, so a section that does not move
    simply has `pivot_end == pivot_start` -- which is what 481 of retail's
    sections do.
    """

    def __init__(self, pivot_start=(0, 0, 0), pivot_end=None,
                 object_offset=(0, 0, 0), seconds=1.0, spare=0,
                 quat_start=(0.0, 0.0, 0.0, 1.0),
                 quat_end=None):
        self.pivot_start = tuple(int(v) for v in pivot_start)
        # A section that does not move is the common case, so `pivot_end`
        # defaults to the start rather than asking every caller for it.
        self.pivot_end = (tuple(int(v) for v in pivot_end)
                          if pivot_end is not None else self.pivot_start)
        self.object_offset = tuple(int(v) for v in object_offset)
        self.seconds = float(seconds)
        self.spare = int(spare)
        # File order, (x, y, z, w), and already the inverse of the runtime
        # orientation -- see `conjugate`. Identity is (0, 0, 0, 1).
        self.quat_start = tuple(float(v) for v in quat_start)
        self.quat_end = (tuple(float(v) for v in quat_end)
                         if quat_end is not None else self.quat_start)

    def payload(self) -> bytes:
        """Serialise the 76-byte section."""
        buf = bytearray()
        # `ChunkQuat` is four **floats** (`CHNKTYPE.HPP:201-204`) and the
        # loader copies the struct without converting it (`OBCHUNK.CPP:1246`),
        # turning it into the runtime QUAT by negating x, y and z. This used to
        # write 16.16 ints, which the current build reads as denormal noise:
        # every track lost its orientation and a fan had no direction at all.
        buf += struct.pack("<4f", *self.quat_start)
        buf += struct.pack("<4f", *self.quat_end)
        for vector in (self.pivot_start, self.pivot_end, self.object_offset):
            buf += struct.pack("<3i", vector[0], vector[1], vector[2])
        buf += struct.pack("<2i", _fixed(self.seconds), self.spare)
        assert len(buf) == TRACK_SECTION_BYTES, len(buf)
        return bytes(buf)


class ObjectTrackChunk(Chunk):
    """OBJTRAK2 — the object's track, as `12 + 76n` bytes."""

    identifier = "OBJTRAK2"

    def __init__(self, sections=None, flags=TRACK_FLAG_QUAT_PROBLEM_SORTED,
                 timer_start=0):
        self.sections = list(sections or [])
        # The shipped files DO carry the sorting bit: it was set when they were
        # last written, not only when read, so leaving it out produces a chunk
        # that differs from every retail one by exactly this word.
        self.flags = int(flags) & 0xFFFFFFFF
        self.timer_start = int(timer_start)

    def payload(self) -> bytes:
        """Serialise the section table and the trailing flags."""
        buf = bytearray()
        buf += struct.pack("<i", len(self.sections))
        for section in self.sections:
            buf += section.payload()
        # Flags are a bitfield, so `0x80000000` has to be packed unsigned;
        # the timer is an ordinary signed int.
        buf += struct.pack("<Ii", self.flags, self.timer_start)
        expected = TRACK_PAYLOAD_BASE + TRACK_SECTION_BYTES * len(self.sections)
        assert len(buf) == expected, len(buf)
        return bytes(buf)


def quaternion_payload(matrix):
    """Return the RIF orientation of a Blender matrix as `(x, y, z, w)`.

    The axis mapping is the one every other RIF value uses: a rotation in
    Blender becomes the same rotation seen from the file's axes, so a fan placed
    upright in Blender is upright in the level.
    """
    from mathutils import Matrix

    mapping = Matrix((
        (1.0, 0.0, 0.0),
        (0.0, 0.0, -1.0),
        (0.0, 1.0, 0.0),
    ))
    quat = matrix.to_quaternion()
    rif = mapping @ quat.to_matrix() @ mapping.inverted()
    rif_quat = rif.to_quaternion()
    return (rif_quat.x, rif_quat.y, rif_quat.z, rif_quat.w)


def conjugate(quat):
    """Return the conjugate `(-x, -y, -z, w)` of a RIF quaternion.

    The file stores the **inverse** of the orientation the game uses: the loader
    turns each stored quat into the runtime one with `(-x, -y, -z, +w)`
    (`Objsetup.cpp:255-263`). Writing the conjugate therefore lands the object in
    the orientation the artist set, which is what retail does too.
    """
    x, y, z, w = quat
    return (-x, -y, -z, w)


def negate(quat):
    """Return `-q`: the same rotation, written with the other sign.

    A quaternion and its negation are the same orientation, and retail's tracks
    use the negative form: `Genshd1 fan02` stores `-object` in the first section
    and `fan01` stores the object itself. The loader negates x, y and z when it
    builds the runtime quat, so the sign survives as-is, and the two spellings
    give the same pose. The conjugate is a *different* rotation and turned every
    rotated fan by twice its angle -- a 90-degree object came out facing 180
    degrees away from where it was placed.
    """
    return tuple(-value for value in quat)


def multiply(left, right):
    """Return the product of two `(x, y, z, w)` quaternions."""
    x1, y1, z1, w1 = left
    x2, y2, z2, w2 = right
    return (
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
    )


def axis_angle(axis, radians):
    """Return the quaternion for a rotation about `axis` by `radians`."""
    import math

    length = math.sqrt(sum(component * component for component in axis))
    if length < 1e-9:
        return (0.0, 0.0, 0.0, 1.0)
    half = radians / 2.0
    scale = math.sin(half) / length
    return (axis[0] * scale, axis[1] * scale, axis[2] * scale, math.cos(half))


def fan_wind_axis():
    """Return the RIF axis a fan's model turns about: its local `+Y`.

    Blender's forward is `+Y`, and the axis mapping turns that into the file's
    `+Z`. That single axis does both jobs: the sections turn the model about it,
    and `GetFanWindDirection` (`Objsetup.cpp:1190`) takes the axis of the same
    turn as the wind. The engine expresses that axis in the object's own frame,
    so a fan's wind follows its rotation -- which is what an author expects from
    "local +Y".
    """
    return (0.0, 0.0, 1.0)


def rotate(quat, vector):
    """Rotate a vector by an `(x, y, z, w)` quaternion."""
    x, y, z, w = quat
    vx, vy, vz = vector
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (vx + w * tx + (y * tz - z * ty),
            vy + w * ty + (z * tx - x * tz),
            vz + w * tz + (x * ty - y * tx))


def wind_direction(start, end):
    """Port of `GetFanWindDirection` (`Objsetup.cpp:1120-1153`).

    The engine works in 16.16 fixed point and takes the axis of the rotation
    between two sections, then flips it. The arithmetic is quirky enough that the
    direction cannot be reasoned out from the quaternions alone -- the sign comes
    out differently for a 90-degree turn and for no turn -- so the exporter uses
    this to *check* what it is about to write instead of trusting a formula.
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
    return (0.0, 0.0, 0.0) if length < 1e-9 else (
        vx / length, vy / length, vz / length)


def _fan_steps(base, count, degrees):
    """Return the section pairs for one step direction."""
    import math

    step = axis_angle(fan_wind_axis(), math.radians(float(degrees)))
    pairs = []
    current = base
    for _index in range(count):
        following = multiply(current, step)
        pairs.append((current, following))
        current = following
    return pairs


def fan_sections(base, count, degrees, desired=None):
    """Return `(start, end)` file quaternions for a fan's spin.

    `base` is the file quaternion the object starts in and `desired` the world
    direction the wind should have -- the object's own axle, which is what an
    author means by "local +Y". The step is applied **on the right**, so the
    blades turn about the model's axle rather than tumbling around a world axis.

    The engine flips the axis it reads, and how it flips depends on the object's
    rotation, so both step directions are tried and the one whose wind lands on
    `desired` wins. A negative `Turn` therefore reverses the wind only when it is
    the closer of the two, which keeps the two controls from fighting.
    """
    count = max(1, int(count))
    forward = _fan_steps(base, count, degrees)
    if desired is None:
        return forward
    backward = _fan_steps(base, count, -float(degrees))

    def score(pairs):
        start, end = pairs[0]
        direction = wind_direction(start, end)
        return sum(a * b for a, b in zip(direction, desired))

    return forward if score(forward) >= score(backward) else backward


def slerp(start, end, fraction):
    """Return the quaternion `fraction` of the way from `start` to `end`.

    Shortest path: the end is flipped when the dot product is negative, which is
    what the engine's loader does too (`track.c:621-633`), so a step never takes
    the long way round.
    """
    import math

    dot = sum(a * b for a, b in zip(start, end))
    if dot < 0.0:
        end = tuple(-value for value in end)
        dot = -dot
    dot = min(1.0, dot)
    if dot > 0.9995:
        blended = tuple(a + (b - a) * fraction for a, b in zip(start, end))
        length = math.sqrt(sum(value * value for value in blended)) or 1.0
        return tuple(value / length for value in blended)
    theta = math.acos(dot)
    sin_theta = math.sin(theta)
    first = math.sin((1.0 - fraction) * theta) / sin_theta
    second = math.sin(fraction * theta) / sin_theta
    return tuple(first * a + second * b for a, b in zip(start, end))


def rotation_degrees(start, end):
    """Return the rotation between two quaternions, in degrees."""
    import math

    dot = abs(sum(a * b for a, b in zip(start, end)))
    return math.degrees(2.0 * math.acos(min(1.0, dot)))


def sections_between(start, end, count):
    """Split the turn from `start` to `end` into `count` equal sections.

    This is what the End Point's own rotation is for: rotate the marker and the
    object arrives in that orientation, spread over the sections so the motion
    is smooth rather than one jump.
    """
    count = max(1, int(count))
    pairs = []
    previous = start
    for index in range(1, count + 1):
        following = slerp(start, end, index / count)
        pairs.append((previous, following))
        previous = following
    return pairs



def build_track_chunk(sections, flags=0, timer_start=0):
    """Build the OBJTRAK2 chunk for a list of `TrackSection` objects."""
    return ObjectTrackChunk(sections=list(sections), flags=flags,
                            timer_start=timer_start)


# `Strachnk.hpp:745-747`.
TRACK_REQUEST_FLAG_ACTIVE_FORWARD = 0x00000001
TRACK_REQUEST_FLAG_ACTIVE_BACKWARD = 0x00000002
TRACK_REQUEST_FLAG_OPPOSITE_BACKWARD = 0x00000004

STRAT_TRACK = 72
TRACK_STRATEGY_BASE = 32


class TrackRequest:
    """One message a track point sends: who, what, and when it applies.

    `request` uses the encoding every strategy shares -- `(code << 1) | state`.
    `flags` says which direction of travel triggers it; retail only ever uses
    `ActiveForward` and `ActiveForward|ActiveBackward`.
    """

    def __init__(self, target_id=b"\x00" * 8, request=0,
                 flags=TRACK_REQUEST_FLAG_ACTIVE_FORWARD):
        self.target_id = bytes(target_id).ljust(8, b"\x00")[:8]
        self.request = int(request)
        self.flags = int(flags)

    def payload(self) -> bytes:
        """Serialise the 16-byte target record."""
        buf = self.target_id + struct.pack("<2i", self.request, self.flags)
        assert len(buf) == 16, len(buf)
        return buf


class TrackPoint:
    """One point on the track and the messages it sends on arrival.

    Retail's 232 tracks hold 20 targets between them and 224 of the points lists
    are empty, so an empty `TrackPoint` is not a degenerate case -- it is what
    almost every track in the game is.
    """

    def __init__(self, point_no=0, targets=None, pad1=0):
        self.point_no = int(point_no)
        self.targets = list(targets or [])
        self.pad1 = int(pad1)

    def payload(self) -> bytes:
        """Serialise the point header followed by its targets."""
        buf = bytearray()
        # `pad1` sits BETWEEN the point number and the target count; the file
        # order differs from the struct order in `Strachnk.hpp:756`.
        buf += struct.pack("<3i", self.point_no, self.pad1, len(self.targets))
        for target in self.targets:
            buf += target.payload()
        return bytes(buf)


class TrackStrategyChunk(Chunk):
    """AVPSTRAT — a `Track`, strategy type 72."""

    identifier = "AVPSTRAT"

    def __init__(self, points=None, index=0, spare2=0, type_=0,
                 extra_data=0, pad1=0, pad2=0):
        self.points = list(points or [])
        self.index = int(index)
        self.spare2 = int(spare2)
        self.type_ = int(type_)
        self.extra_data = int(extra_data)
        self.pad1 = int(pad1)
        self.pad2 = int(pad2)

    def payload(self) -> bytes:
        """Serialise the strategy, its points and the trailing pads."""
        buf = bytearray()
        buf += struct.pack("<2i", self.index, self.spare2)
        buf += struct.pack("<i", STRAT_TRACK)
        buf += struct.pack("<i", self.type_)
        buf += struct.pack("<i", self.extra_data)
        buf += struct.pack("<i", len(self.points))
        for point in self.points:
            buf += point.payload()
        buf += struct.pack("<2i", self.pad1, self.pad2)
        return bytes(buf)


def build_track_strategy(points=None, **kwargs):
    """Build the AVPSTRAT chunk for a `Track` strategy."""
    return TrackStrategyChunk(points=list(points or []), **kwargs)
