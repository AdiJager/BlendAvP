"""AVPSTRAT — a track object that can also be destroyed (strategy 80).

`TrackDestructStrategy : TrackStrategy` (`Strachnk.hpp:795-805`) is an ordinary
track plus an `integrity`, a `target_request` and a `targetID`: the object
follows its track and can be shot until it breaks, and at that moment it sends
its target. `Objsetup.cpp:2302-2305` sends both strategy 72 and strategy 80 to
`add_trackobject`, so the movement half is the same code.

Retail uses it 102 times: 96 video screens and six props -- a rolling barrel
(`Furyall` `brlroll`), a locker door that opens and takes five hits
(`Hangar`), a flywheel (`Invasion_A`), a pair of dropships (`hadleyshope`) and
a set of blades (`furyall_a`). Those six are the reason this exists: a prop can
move and break at the same time, and a plain `SimpleObject` strategy can only
break where it stands.

The record is 48 bytes, chunk payload relative:

    +0   index                 i32
    +4   spare2                i32
    +8   type (80)             i32
    +12  Type                  i32
    +16  ExtraData             i32
    +20  num_point_effects     i32
    +24  pad1                  i32
    +28  pad2                  i32
    +32  integrity             i32
    +36  target_request        i32
    +40  targetID              ObjectID, 8 bytes
"""

import struct

from ..chunk_writer import Chunk

STRAT_TRACK_DESTRUCT = 80
TRACK_DESTRUCT_PAYLOAD_BYTES = 48

#: The engine reads anything above this as indestructible (`PVISIBLE.C:1144`).
MAX_INTEGRITY = 20


class TrackDestructChunk(Chunk):
    """AVPSTRAT — a track that also breaks, as a 48-byte record."""

    identifier = "AVPSTRAT"

    def __init__(self, integrity=1, target_request=0, target_id=0,
                 num_point_effects=0, index=0, spare2=0,
                 type_=0, extra_data=0, pad1=0, pad2=0):
        self.integrity = int(integrity)
        self.target_request = int(target_request)
        self.target_id = int(target_id)
        self.num_point_effects = int(num_point_effects)
        self.index = int(index)
        self.spare2 = int(spare2)
        self.type_ = int(type_)
        self.extra_data = int(extra_data)
        self.pad1 = int(pad1)
        self.pad2 = int(pad2)

        if not 0 <= self.integrity <= MAX_INTEGRITY:
            # Above 20 the engine marks the object indestructible, which is the
            # opposite of what this strategy is for.
            raise ValueError(
                f"track destruct integrity {self.integrity} is outside "
                f"0..{MAX_INTEGRITY}; the engine would treat it as indestructible")

    def payload(self) -> bytes:
        """Serialise the 48-byte record."""
        buf = bytearray()
        buf += struct.pack("<2i", self.index, self.spare2)
        buf += struct.pack("<i", STRAT_TRACK_DESTRUCT)
        # The base class fields are shadowed and zero in retail.
        buf += struct.pack("<2i", self.type_, self.extra_data)  # Type, ExtraData
        buf += struct.pack("<3i", self.num_point_effects, self.pad1, self.pad2)
        # Retail writes the hit count bare here, without the spares marker that
        # a SimpleStrategy carries: 5 for the locker door, 3 for the flywheel.
        buf += struct.pack("<i", self.integrity)
        buf += struct.pack("<i", self.target_request)
        buf += struct.pack("<Q", self.target_id & 0xFFFFFFFFFFFFFFFF)
        assert len(buf) == TRACK_DESTRUCT_PAYLOAD_BYTES, len(buf)
        return bytes(buf)
