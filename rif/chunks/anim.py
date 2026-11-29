"""TEXTANIM — Shape_Texture_Animation_Chunk, a child of REBSHAPE.

The layout comes from `ANIMCHNK.HPP:58-86` and was checked against all 408 retail chunks
with no parse error: a polygon count, then per animated triangle its `poly, ID, NumSeq,
NumVerts, AnimFlags, Identifier`, and per sequence `Speed, Flags, NumFrames, spare1,
spare2`, the texture indices, and the UV corners.

`NumFrames` counts DISTINCT frames. The loader adds one more whose data copies frame zero
(`chnkload.cpp:1861-1868`), which is what makes a loop seamless, so the file must not store
that extra frame.
"""
import struct

from ..chunk_writer import Chunk


class TextureAnimationChunk(Chunk):
    """Per-triangle UV animation stored inside a shape."""

    identifier = "TEXTANIM"

    def __init__(self, polygons):
        # polygons: [{"poly": int, "num_verts": int, "sequences": [
        #     {"speed": int, "flags": int, "textures": [int], "uvs": [int]}]}]
        self.polygons = list(polygons)

    def payload(self) -> bytes:
        """Serialise the polygon table and its frame data."""
        buf = bytearray()
        buf += struct.pack("<i", len(self.polygons))
        for polygon in self.polygons:
            buf += struct.pack(
                "<6i",
                polygon["poly"],
                polygon.get("ident", 0),
                len(polygon["sequences"]),
                polygon.get("num_verts", 3),
                polygon.get("anim_flags", 0),
                polygon.get("identifier", 0))
            for sequence in polygon["sequences"]:
                textures = sequence["textures"]
                uvs = sequence["uvs"]
                buf += struct.pack("<5i", sequence["speed"], sequence["flags"],
                                   len(textures), 0, 0)
                buf += struct.pack(f"<{len(textures)}i", *textures)
                buf += struct.pack(f"<{len(uvs)}i", *uvs)
        return bytes(buf)
