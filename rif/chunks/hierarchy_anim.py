"""OBANALLS / OBANSEQS / OBANSEQC / OBASEQHD — the movements of a hierarchy.

Every part of a hierarchy keeps its own keys in one OBANALLS, and the outer
OBJCHIER lists the movements by name and number in OBANSEQS. Every animated
hierarchy the game ships is written this way.

Layouts, from `animobs.cpp:512-575` (OBANALLS) and `:195-245` (OBASEQHD):

    OBANALLS payload:
        i32  num_sequences
        per sequence:
            i32  num_frames
            i32  sequence_number
            i32  sub_sequence_number
            i32  sequence_time       milliseconds; 0 leaves it to the game
            36 B per frame:
                f32  x, y, z, w      turn, measured from the parent
                i32  x, y, z         place in millimetres, measured from the parent
                i32  at_frame_no     start, 0..65535 of the whole movement
                i32  flags           marks and sound; 0 for a plain key

    OBASEQHD payload:
        i32  num_frames              65536 in every shipped file
        i32  sequence_number
        i32  sub_sequence_number
        i32  num_extra_data
        i32  extra_data[num_extra_data]
        cstr sequence_name

The turn is stored as it is, not as its inverse: `Projload.cpp:980-982` negates
x, y and z, and the engine then rotates by the transposed matrix, so the two
cancel. Measured on 1273 shipped parts, whose keys lead back to the place the
part stands in only when the turn is read this way.
"""
import struct

from ..chunk_writer import Chunk, ChunkWithChildren
from ..types import pack_string

# The length of a movement in the file's own time units. OBASEQHD calls it a
# number of frames, and it never is one.
SEQUENCE_UNITS = 65536

# A last key that starts here or later is held to the end (`Projload.cpp:1007`,
# `:1214`). One that starts earlier moves back to the first key instead. Every
# shipped movement that holds its last pose uses exactly this number.
HOLD_START = 65530

# The loader keeps the length as milliseconds * 65536 / 1000 in 32 bits
# (`Projload.cpp:913`), so a longer movement wraps round to a short one.
MAX_SEQUENCE_MS = 65535


class HierarchyKeysChunk(Chunk):
    """OBANALLS — every movement of one part.

    `sequences` is a list of `(number, sub_number, time_ms, frames)`, and a frame
    is `(orientation, position, start, flags)`.
    """

    identifier = "OBANALLS"

    def __init__(self, sequences):
        self.sequences = list(sequences)

    def payload(self) -> bytes:
        """Serialise every movement's 16-byte header and its 36-byte frames."""
        buf = bytearray(struct.pack("<i", len(self.sequences)))
        for number, sub_number, time_ms, frames in self.sequences:
            buf += struct.pack("<4i", len(frames), number, sub_number, time_ms)
            for orientation, position, start, flags in frames:
                buf += struct.pack("<4f3iiI", *orientation, *position,
                                   start, flags)
        return bytes(buf)


class HierarchySequenceHeaderChunk(Chunk):
    """OBASEQHD — the number and the name of one movement."""

    identifier = "OBASEQHD"

    def __init__(self, number, sub_number, name):
        self.number = int(number)
        self.sub_number = int(sub_number)
        self.name = name

    def payload(self) -> bytes:
        """Serialise the fixed length, the numbers, no extras and the name."""
        return (struct.pack("<4i", SEQUENCE_UNITS, self.number,
                            self.sub_number, 0)
                + pack_string(self.name))


class HierarchySequenceListChunk(ChunkWithChildren):
    """OBANSEQS — the outer list of movements, names and numbers without keys.

    The game plays a hierarchy without it. It is written because every shipped
    file has it, and it is the only place that gives a movement a name.
    """

    def __init__(self, sequences):
        super().__init__("OBANSEQS", [
            ChunkWithChildren("OBANSEQC", [
                HierarchySequenceHeaderChunk(number, sub_number, name)])
            for number, sub_number, name in sequences])
