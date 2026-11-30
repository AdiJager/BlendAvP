"""`SHPFRAGS` with explicit sub-shapes — an object that breaks into pieces.

The parent keeps its own geometry: it is what the player sees and shoots, and it
is replaced by the pieces only when it is destroyed. All 2289 fragmenting shapes
in the shipped levels carry real vertices; the commonest is three corners and one
polygon, a pane or a lamp cover.

Layout, from `chnkload.cpp:851-953` and `SHPCHUNK.HPP:970-1057`:

    SHPFRAGS
    └── SUBSHAPE                 one piece each
        ├── SUBSHPHD    44 B     file_id_num, num_verts, num_polys, bbox
        ├── SHPFNAME    20 B     piece name, padded
        ├── FRAGDATA    16 B     num_fragments + three spare words
        └── FRAGLOCN    28 B     offset from the parent + four spare words

`FRAGDATA` and `FRAGLOCN` are optional in the file, and the defaults matter:

* **No `FRAGDATA` means one copy.** The loader starts at `num_frags = 1` and only
  overwrites it when the chunk is there, which is why 11162 of retail's
  sub-shapes read as one.
* **A zero offset means random**, not "centred". `Bh_debri.c:731` scatters the
  piece anywhere inside the parent's bounding box when the offset is zero. That
  is the one thing the explicit-piece version can do that the type version
  cannot: `FRGTYPSC` has no offset field at all (`chnkload.cpp:126-128`), so a
  type-based break is always random.

Writing both chunks is therefore not optional in practice. The offset is the
scatter direction -- `Bh_debri.c:800` uses the piece's own position as its
impulse -- so a piece placed to the left flies left.
"""
from __future__ import annotations

import struct

from ..chunk_writer import Chunk

FRAGMENT_HEADER_BYTES = 44
FRAGMENT_NAME_BYTES = 20
FRAGDATA_BYTES = 16
FRAGLOCN_BYTES = 28


def _padded(text, size):
    """Return `text` as bytes padded with zeros to `size`."""
    raw = text.encode("latin-1", "replace")
    if len(raw) >= size:
        return raw[:size]
    return raw.ljust(size, b"\x00")


class FragmentHeaderChunk(Chunk):
    """SUBSHPHD — the piece's shape header, 44 bytes.

    Same layout the morph sub-shapes use; the field at +4 is the shape number
    the fragment table points at, which is why it must be non-zero.
    """

    identifier = "SUBSHPHD"

    def __init__(self, file_id_num=1, num_verts=0, num_polys=0, radius=0.0,
                 maximum=(0, 0, 0), minimum=(0, 0, 0), index=0):
        self.file_id_num = int(file_id_num)
        self.num_verts = int(num_verts)
        self.num_polys = int(num_polys)
        self.radius = float(radius)
        self.maximum = tuple(int(v) for v in maximum)
        self.minimum = tuple(int(v) for v in minimum)
        self.index = int(index)

    def payload(self) -> bytes:
        """Serialise the 44-byte header."""
        buf = bytearray()
        buf += struct.pack("<2i", self.index, self.file_id_num)
        buf += struct.pack("<2i", self.num_verts, self.num_polys)
        buf += struct.pack("<f", self.radius)
        buf += struct.pack("<3i", *self.maximum)
        buf += struct.pack("<3i", *self.minimum)
        assert len(buf) == FRAGMENT_HEADER_BYTES, len(buf)
        return bytes(buf)


class FragmentNameChunk(Chunk):
    """SHPFNAME — the piece's name, 20 bytes."""

    identifier = "SHPFNAME"

    def __init__(self, name=""):
        self.name = name

    def payload(self) -> bytes:
        """Serialise the name, padded to a fixed 20 bytes."""
        return _padded(self.name, FRAGMENT_NAME_BYTES)


class FragmentDataChunk(Chunk):
    """FRAGDATA — how many copies of this piece, 16 bytes."""

    identifier = "FRAGDATA"

    def __init__(self, num_fragments=1, pad1=0, pad2=0, pad3=0):
        self.num_fragments = int(num_fragments)
        self.pad1 = int(pad1)
        self.pad2 = int(pad2)
        self.pad3 = int(pad3)

    def payload(self) -> bytes:
        """Serialise the count and three spare words."""
        buf = struct.pack("<4i", self.num_fragments, self.pad1, self.pad2,
                          self.pad3)
        assert len(buf) == FRAGDATA_BYTES, len(buf)
        return buf


class FragmentLocationChunk(Chunk):
    """FRAGLOCN — where the piece sits relative to the parent, 28 bytes."""

    identifier = "FRAGLOCN"

    def __init__(self, location=(0, 0, 0), padding=(0, 0, 0, 0)):
        self.location = tuple(int(v) for v in location)
        self.padding = tuple(int(v) for v in padding)

    def payload(self) -> bytes:
        """Serialise the offset and four spare words."""
        buf = bytearray()
        buf += struct.pack("<3i", *self.location)
        buf += struct.pack("<4i", *self.padding)
        assert len(buf) == FRAGLOCN_BYTES, len(buf)
        return bytes(buf)


class SubShapeChunk(Chunk):
    """SUBSHAPE — one piece, as a container of the four chunks above."""

    identifier = "SUBSHAPE"

    def __init__(self, children=None):
        self.children = list(children or [])

    def payload(self) -> bytes:
        """Concatenate the children."""
        return b"".join(child.serialize() for child in self.children)


class FragmentSoundChunk(Chunk):
    """FRGSOUND — the sound played when the object breaks.

    Layout from `fragchnk.cpp:226-254`: five ints, then the file name padded so that
    `chunk_size == 32 + ((strlen(name) + 4) & ~3)`. Retail's own numbers are the
    defaults: 5 m of full volume, silence by 40 m, volume 127, no pitch shift.
    """

    identifier = "FRGSOUND"

    def __init__(self, wav_name, inner_range=5000, outer_range=40000,
                 max_volume=127, pitch=0):
        self.wav_name = str(wav_name)
        self.inner_range = int(inner_range)
        self.outer_range = int(outer_range)
        self.max_volume = int(max_volume)
        self.pitch = int(pitch)

    def payload(self) -> bytes:
        """Serialise the five ints and the padded file name."""
        buf = bytearray(struct.pack("<5i", self.inner_range, self.outer_range,
                                    self.max_volume, self.pitch, 0))
        name = self.wav_name.encode("latin-1")
        length = (len(name) + 4) & ~3
        buf += name.ljust(length, b"\x00")
        return bytes(buf)


class ShapeFragmentsChunk(Chunk):
    """SHPFRAGS — the piece table hanging off the parent's REBSHAPE."""

    identifier = "SHPFRAGS"

    def __init__(self, pieces=None, sound=None):
        self.pieces = list(pieces or [])
        self.sound = sound

    def payload(self) -> bytes:
        """Concatenate the pieces, then the sound if there is one."""
        payload = b"".join(piece.serialize() for piece in self.pieces)
        if self.sound is not None:
            payload += self.sound.serialize()
        return payload


def build_piece(name, file_id_num, num_verts, num_polys, radius, maximum,
                minimum, location, copies=1, verts=None, vert_normals=None,
                poly_normals=None, polys=None, uvs=None, centre=None):
    """Build one SUBSHAPE for a fragment piece.

    The geometry is not optional. A header that declares `num_verts` and
    `num_polys` is a promise that those chunks follow; without them the engine
    reads a null pointer and the game crashes as soon as the object breaks.
    Every retail piece carries all of them -- across 1323 pieces, `SHPRAWVT`,
    `SHPVNORM`, `SHPPNORM` and `SHPPOLYS` appear 1323 times and `SHPUVCRD` 1322.

    `centre` is emitted when given, which is where retail puts `SHPCENTR`: a
    piece needs its own centre for the scatter maths.
    """
    children = [
        FragmentHeaderChunk(file_id_num=file_id_num, num_verts=num_verts,
                            num_polys=num_polys, radius=radius,
                            maximum=maximum, minimum=minimum),
    ]
    if centre is not None and verts is not None:
        from .centre import ShapeCentreChunk
        children.append(ShapeCentreChunk(centre, radius))
    if verts:
        from .polygon import ShapePolygonChunk
        from .pnormal import ShapePolygonNormalChunk
        from .uv import ShapeUVCoordChunk
        from .vertex import ShapeVertexChunk
        from .vnormal import ShapeVertexNormalChunk
        children.append(ShapeVertexChunk(verts))
        if vert_normals:
            children.append(ShapeVertexNormalChunk(vert_normals))
        if poly_normals:
            children.append(ShapePolygonNormalChunk(poly_normals))
        if polys:
            children.append(ShapePolygonChunk(polys))
        if uvs:
            children.append(ShapeUVCoordChunk(uvs))
    children.extend([
        FragmentNameChunk(name),
        FragmentDataChunk(copies),
        FragmentLocationChunk(location),
    ])
    return SubShapeChunk(children)


def build_fragments_chunk(pieces, sound=None):
    """Build the SHPFRAGS chunk from a list of SUBSHAPE chunks, plus its sound."""
    return ShapeFragmentsChunk(pieces, sound=sound)
