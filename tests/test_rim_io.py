"""RIM image writer, reader, quantisation, and packing tests."""


from tests.tests_functions_library import (
    Path,
    _rim_rgba,
    bpy,
    load_operators,
    struct,
    test,
)


@test(order=189)
def test_rim_writer_roundtrip_keeps_the_picture():
    """A written .rim reads back through the retail reader with the same pixels.

    The container must be the LIST/ILBM the game expects: the PROP section with
    TRAN, the FORM with BMHD, CMAP and BODY. Pixels are top row first and the
    first pixel sits in the top bit, so a row-order or bit-order mistake shows
    up as a changed picture instead of hiding in a flat fill.
    """
    from rif import iff

    width, height = 9, 5
    source = _rim_rgba(width, height, {(0, 0), (4, 2), (8, 4)})
    data = iff.encode_rim(source, width, height, compress=True)
    assert data[:4] == b"LIST" and data[8:12] == b"ILBM", data[:12]
    picture = iff.parse_ilbm(data)
    assert (picture.width, picture.height) == (width, height)
    assert 1 <= picture.planes <= 8, picture.planes
    assert len(picture.palette) == 1 << picture.planes
    assert picture.masking == iff.MASKING_HAS_TRANSPARENT_COLOUR
    assert picture.uses_transparency and picture.has_transparency_chunk
    assert picture.transparent_index == 0
    assert picture.palette.count(picture.palette[0]) == 1, \
        "the transparent key is also an opaque colour"

    rgba = picture.rgba()
    for position in range(width * height):
        offset = position * 4
        if source[offset + 3] < 128:
            assert rgba[offset + 3] == 0, position
            continue
        assert rgba[offset:offset + 4] == source[offset:offset + 4], position
    print("    .rim: kontener, kolejnosc wierszy i przezroczystosc zgodne")


@test(order=190)
def test_rim_writer_without_transparency_has_no_colour_key():
    """An opaque picture exports with masking 0 and an all-zero TRAN chunk."""
    from rif import iff

    source = _rim_rgba(8, 8)
    data = iff.encode_rim(source, 8, 8, compress=False)
    picture = iff.parse_ilbm(data)
    assert picture.masking == iff.MASKING_NONE
    assert not picture.uses_transparency
    assert picture.rgba() == source

    list_size = struct.unpack_from(">I", data, 4)[0]
    chunks = {chunk_id: (start, end) for chunk_id, start, end
              in iff.iter_chunks(data, 12, 8 + list_size)}
    form_start, form_end = chunks["FORM"]
    prop_start, prop_end = chunks["PROP"]
    bmhd = iff.find_chunk(data, "BMHD", form_start + 4, form_end)
    fields = iff._read_bmhd(data, *bmhd)
    assert (fields["x_origin"], fields["y_origin"]) == (0, 0)
    assert (fields["x_aspect"], fields["y_aspect"]) == (1, 1)
    assert (fields["page_width"], fields["page_height"]) == (8, 8)
    assert fields["transparent_index"] == 0
    tran = iff.find_chunk(data, "TRAN", prop_start + 4, prop_end)
    assert data[tran[0]:tran[1]] == bytes(8)
    print("    bez alfy: masking 0, TRAN zerowe, BMHD jak w retalu")


@test(order=191)
def test_rim_writer_quantises_more_colours_than_a_palette_holds():
    """A true-colour picture is reduced to 256 colours with the alpha key kept.

    A 64 x 64 gradient has thousands of colours; the written picture may only
    carry 256 palette entries (255 opaque plus the transparent key), each
    opaque pixel must stay a palette colour, and the key must not collide with
    any of them because the engine's masking compares colours.
    """
    from rif import iff

    width = height = 64
    source = bytearray()
    for y in range(height):
        for x in range(width):
            if (x + y) % 17 == 0:
                source += bytes((0, 0, 0, 0))
            else:
                source += bytes((x * 4, y * 4, (x * 3 + y * 5) % 256, 255))
    source = bytes(source)

    data = iff.encode_rim(source, width, height, compress=True)
    picture = iff.parse_ilbm(data)
    assert picture.planes == 8, picture.planes
    assert len(picture.palette) == 256
    assert picture.palette.count(picture.palette[0]) == 1
    rgba = picture.rgba()
    total = 0
    channels = 0
    for position in range(width * height):
        offset = position * 4
        if source[offset + 3] < 128:
            assert rgba[offset + 3] == 0, position
            continue
        assert rgba[offset + 3] == 255, position
        total += sum(abs(rgba[offset + channel] - source[offset + channel])
                     for channel in range(3))
        channels += 3
    average = total / channels
    assert average < 20, f"average channel error {average:.1f}"
    print(f"    kwantyzacja: 256 kolorow, sredni blad kanalu {average:.1f}")


@test(order=192)
def test_rim_writer_packbits_shrinks_and_still_reads():
    """ByteRun1 rows are smaller than the raw bitplanes and decode back exactly."""
    from rif import iff

    width, height = 64, 8
    source = bytearray()
    for y in range(height):
        for x in range(width):
            colour = (200, 30, 40, 255) if x < 32 else (10, 20, 200, 255)
            source += bytes(colour)
    source = bytes(source)

    plain = iff.parse_ilbm(iff.encode_rim(source, width, height,
                                         compress=False))
    packed_data = iff.encode_rim(source, width, height, compress=True)
    packed = iff.parse_ilbm(packed_data)
    assert plain.rgba() == packed.rgba() == source
    raw_size = ((width + 7) // 8) * plain.planes * height
    list_size = struct.unpack_from(">I", packed_data, 4)[0]
    form = next((start, end) for chunk_id, start, end
                in iff.iter_chunks(packed_data, 12, 8 + list_size)
                if chunk_id == "FORM")
    body = iff.find_chunk(packed_data, "BODY", form[0] + 4, form[1])
    packed_size = body[1] - body[0]
    assert packed_size < raw_size, (packed_size, raw_size)
    print(f"    ByteRun1: {raw_size} B -> {packed_size} B")


@test(order=193)
def test_save_rim_image_writes_the_picture_with_the_top_row_first():
    """The image helper turns Blender's bottom-up pixels into a top-down .rim.

    Blender stores the bottom row first; the reader's RGBA is top row first.
    A 2 x 2 picture with a red bottom row and a green top row would come out
    upside down if the flip were missing.
    """
    from rif import iff

    operators = load_operators()
    image = bpy.data.images.new("RimSaveProbe", width=2, height=2, alpha=True)
    image.pixels = [1.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0,
                    0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0]
    path = Path(__file__).resolve().parent / "_rim_save_probe.rim"
    try:
        data = operators._write_rim_image(image, str(path), compress=True)
        assert path.read_bytes() == data
        picture = iff.parse_ilbm(data)
        assert (picture.width, picture.height) == (2, 2)
        rgba = picture.rgba()
        assert rgba[:4] == bytes((0, 255, 0, 255)), rgba[:4]
        assert rgba[8:12] == bytes((255, 0, 0, 255)), rgba[8:12]
    finally:
        if path.exists():
            path.unlink()
        bpy.data.images.remove(image)
    print("    zapis z obrazu: gorny wiersz pierwszy")


@test(order=194)
def test_open_rim_image_roundtrip_and_packs_the_picture():
    """Opening a .rim gives an image with the same pixels, packed for the .blend.

    The picture is written by the add-on's own encoder and read back by the
    operator's loader: the image must have the right size, keep the opaque
    pixels and the holes, and be packed. Blender cannot read .rim itself, and
    an unpacked image loses its pixels when the .blend is reopened.
    """
    from rif import iff

    operators = load_operators()
    width, height = 8, 4
    source = bytearray(_rim_rgba(width, height, {(0, 0), (7, 3)}))
    # The reader reports a hole as RGB (0, 0, 0) with alpha 0, so make the
    # source holes black for an exact comparison.
    for position in range(width * height):
        if source[position * 4 + 3] < 128:
            source[position * 4:position * 4 + 3] = bytes(3)
    source = bytes(source)
    path = Path(__file__).resolve().parent / "_rim_open_probe.rim"
    path.write_bytes(iff.encode_rim(source, width, height, compress=True))
    try:
        image = operators._load_rim_image(str(path))
        assert tuple(image.size) == (width, height), image.size
        assert image.packed_file is not None, "not packed"
        assert image.use_fake_user, "image would be dropped as an orphan"
        buffer = [0.0] * (width * height * 4)
        image.pixels.foreach_get(buffer)
        got = bytearray(len(buffer))
        for y in range(height):
            source_row = (height - 1 - y) * width * 4
            target_row = y * width * 4
            for offset in range(width * 4):
                got[source_row + offset] = int(
                    round(buffer[target_row + offset] * 255.0))
        assert bytes(got) == source, "pixels changed on the way through the image"
        bpy.data.images.remove(image)
    finally:
        if path.exists():
            path.unlink()
    print("    open: obraz z .rim zgodny, spakowany, fake user")


@test(order=195)
def test_open_rim_image_refuses_eleven_planes_with_a_readable_message():
    """A picture the reader cannot decode fails with a sentence, not a crash.

    The one retail texture with 11 bitplanes (gamersedition.rim) needs more
    than the byte-wide palette index the reader holds; patching a valid file's
    BMHD plane count proves that the loader refuses it and says why.
    """
    from rif import iff

    operators = load_operators()
    width, height = 4, 2
    path = Path(__file__).resolve().parent / "_rim_open_bad.rim"
    path.write_bytes(iff.encode_rim(_rim_rgba(width, height), width, height,
                                    compress=False))
    try:
        data = bytearray(path.read_bytes())
        bmhd = data.find(b"BMHD")
        assert bmhd > 0, "BMHD not found in our own picture"
        data[bmhd + 16] = 11       # the planes byte is 8 bytes into BMHD's payload
        path.write_bytes(bytes(data))
        assert bpy.data.images.get("_rim_open_bad") is None
        try:
            operators._load_rim_image(str(path))
        except ValueError as error:
            # IffError subclasses ValueError; the operator's module may hold
            # its own copy of the reader, so catch the base class.
            text = str(error)
            assert "bitplane" in text.lower(), text
            assert "11" in text, text
        else:
            raise AssertionError("an 11-bitplane picture was opened")
        assert bpy.data.images.get("_rim_open_bad") is None, \
            "a half-built image was left behind"
    finally:
        if path.exists():
            path.unlink()
    print("    open: 11 bitplanow odrzucone z czytelnym komunikatem")
