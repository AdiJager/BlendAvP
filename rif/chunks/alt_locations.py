"""ALTLOCAT — Object_Alternate_Locations_Chunk, the places a "quantum" object may appear.

The engine reads this chunk as a child of a placed object's `RBOBJECT`, or of a
generator's `AVPGENEX`, and at level load it **replaces the object's own position**
with one entry, chosen by dice roll (`Objsetup.cpp:355-481`). An object with such a
list therefore stands in one place in the editor and may appear in another in game,
at random, on every entry to the level.

Layout, from `Object_Alternate_Locations_Chunk::fill_data_block` (`OBCHUNK.CPP:1389`)
and `struct AltObjectLocation` (`OBCHUNK.HPP:475-480`):

    i32 group           dice group; 0 rolls on its own (`Objsetup.cpp:324-342`)
    i32 spare2          zero in all 399 retail chunks
    i32 num_locations   retail holds 2..10, and the engine does nothing below 2
    36 B per location:
        i32 x, y, z      millimetres, absolute in level space
        f32 x, y, z, w   orientation, **file convention** (the conjugate)
        i32 spare1       zero
        i32 spare2       zero

The orientation is written the way every rotation in the file is — the conjugate of
the rotation the artist sees — because `Objsetup.cpp:573-576` negates x, y and z
when it reads them. Most retail entries are the identity.

Members of one dice group each keep their **own** list; the shared roll only makes
them move together. To stay coherent they should hold the same number of entries,
since the engine indexes with `dieroll % num_locations`.
"""
import struct

from ..chunk_writer import Chunk

# One entry: position (3 x i32), orientation (4 x f32) and two spares (2 x i32).
LOCATION_BYTES = 36

# The header: group, spare2 and the count.
HEADER_BYTES = 12


class AlternateLocationsChunk(Chunk):
    """ALTLOCAT — the list of places the game may put this object in."""

    identifier = "ALTLOCAT"

    def __init__(self, group=0, locations=(), spare2=0):
        """Store the dice group and the entries in file order."""
        self.group = int(group)
        self.spare2 = int(spare2)
        self.locations = [
            (tuple(int(value) for value in position),
             tuple(float(value) for value in orientation))
            for position, orientation in locations
        ]

    def payload(self) -> bytes:
        """Serialise the header plus one 36-byte record per location."""
        buf = bytearray(struct.pack("<3i", self.group, self.spare2,
                                    len(self.locations)))
        for position, orientation in self.locations:
            buf += struct.pack("<3i", *position)
            buf += struct.pack("<4f", *orientation)
            # The two spares the format always carries, never used by the engine.
            buf += struct.pack("<2i", 0, 0)
        return bytes(buf)
