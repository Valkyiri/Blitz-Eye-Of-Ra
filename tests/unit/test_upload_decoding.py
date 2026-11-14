"""Decoding of uploads (Milestone 10 closeout, N1): an image that already fits is used pixel for pixel, a
larger one is reduced to fit before recognition, a WebP is limited to half the pixel limit and its declared
size is checked before Pillow allocates its canvas, and a decoder refuses image types it cannot decode.
Images are SYNTHETIC (generated in the test)."""

from __future__ import annotations

import io
import struct
import zlib
from typing import Any

import pytest
from PIL import Image, ImageOps, PngImagePlugin

from eye_of_ra.adapters.image_store import (
    UPLOAD_METADATA_LIMIT,
    UPLOAD_PARSER_STEPS,
    WEBP_PIXEL_SHARE,
    ImageInputError,
    ImageProblem,
    PillowDecoder,
    parser_steps,
    png_metadata_size,
    webp_canvas_size,
)
from eye_of_ra.config.settings import Settings
from eye_of_ra.interfaces.composition import make_decoder, make_upload_decoder

TYPES = ("image/jpeg", "image/png", "image/webp")
FULL = PillowDecoder(max_bytes=100_000_000, max_pixels=60_000_000, allowed_mimes=TYPES)
UPLOAD = PillowDecoder(max_bytes=100_000_000, max_pixels=60_000_000, allowed_mimes=TYPES, max_side=512)


def _encoded(
    size: tuple[int, int], image_format: str, orientation: int | None = None, **options: Any
) -> bytes:
    image = Image.linear_gradient("L").resize(size).convert("RGB")
    image.putpixel((0, 0), (255, 0, 0))  # a marker in the top left corner
    if orientation is not None:
        exif = image.getexif()
        exif[0x0112] = orientation
        options["exif"] = exif
    buffer = io.BytesIO()
    image.save(buffer, format=image_format, **options)
    return buffer.getvalue()


@pytest.mark.parametrize("image_format", ["JPEG", "PNG", "WEBP"])
@pytest.mark.parametrize("size", [(512, 300), (300, 512), (64, 48)])
def test_an_image_that_fits_is_used_pixel_for_pixel(image_format: str, size: tuple[int, int]) -> None:
    data = _encoded(size, image_format)
    reduced, _mime = UPLOAD.decode(data)
    full, _mime = FULL.decode(data)
    assert (reduced.width, reduced.height, reduced.rgb) == (full.width, full.height, full.rgb)


@pytest.mark.parametrize("image_format", ["JPEG", "PNG", "WEBP"])
@pytest.mark.parametrize("size", [(2000, 1500), (1500, 2000), (4000, 600), (513, 512), (1100, 1100)])
def test_a_larger_image_is_reduced_to_fit_in_proportion(image_format: str, size: tuple[int, int]) -> None:
    decoded, mime = UPLOAD.decode(_encoded(size, image_format))
    assert mime == f"image/{image_format.lower()}"
    assert (
        max(decoded.width, decoded.height) <= 512 and len(decoded.rgb) == decoded.width * decoded.height * 3
    )
    if image_format != "JPEG":  # the others are resampled to the limit exactly
        assert max(decoded.width, decoded.height) == 512
    else:  # a JPEG is decoded at 1/2, 1/4 or 1/8 scale, never below half the limit, then resampled
        assert max(decoded.width, decoded.height) >= 256
    assert abs(decoded.width / decoded.height - size[0] / size[1]) < 0.02


def test_orientation_is_applied_before_the_image_is_fitted() -> None:
    data = _encoded((2000, 1000), "JPEG", orientation=6)  # stored landscape, shown portrait
    decoded, _mime = UPLOAD.decode(data)
    assert decoded.height > decoded.width and max(decoded.width, decoded.height) <= 512
    full, _mime = FULL.decode(data)
    assert (full.width, full.height) == (1000, 2000)


def test_collection_and_evaluation_decode_without_reduction() -> None:
    settings = Settings(_env_file=None)
    data = _encoded((4000, 3000), "PNG")
    collection, _mime = make_decoder(settings).decode(data)
    upload, _mime = make_upload_decoder(settings).decode(data)
    assert (collection.width, collection.height) == (4000, 3000)
    assert max(upload.width, upload.height) == settings.max_decoded_side == 3072
    # every stored image of the gallery, calibration and validation splits is smaller (2916 pixels at most)
    assert settings.max_decoded_side > 2916


def test_the_webp_canvas_size_is_read_from_the_header() -> None:
    assert webp_canvas_size(_encoded((321, 123), "WEBP", quality=80)) == (321, 123)
    assert webp_canvas_size(_encoded((321, 123), "WEBP", lossless=True)) == (321, 123)
    buffer = io.BytesIO()
    Image.new("RGBA", (640, 480), (1, 2, 3, 4)).save(buffer, format="WEBP")
    assert webp_canvas_size(buffer.getvalue()) == (640, 480)  # extended format
    frame = Image.new("RGB", (64, 48))
    buffer = io.BytesIO()
    frame.save(buffer, format="WEBP", save_all=True, append_images=[frame], duration=100)
    assert webp_canvas_size(buffer.getvalue()) == (64, 48)  # animated
    for not_webp in (b"", b"RIFF", b"RIFF0000WAVEfmt " + bytes(20), _encoded((10, 10), "PNG")):
        assert webp_canvas_size(not_webp) is None


def _declaring_webp(width: int, height: int) -> bytes:
    """A 30-byte extended-format WebP header that declares a canvas and contains nothing else."""
    chunk = bytes([0, 0, 0, 0]) + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    body = b"WEBP" + b"VP8X" + len(chunk).to_bytes(4, "little") + chunk
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def test_a_webp_above_its_limit_is_refused_before_pillow_opens_it(monkeypatch: pytest.MonkeyPatch) -> None:
    def must_not_open(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("Pillow was asked to open a WebP that declares too many pixels")

    decoder = PillowDecoder(max_bytes=1_000_000, max_pixels=24_000_000, allowed_mimes=TYPES)
    monkeypatch.setattr(Image, "open", must_not_open)  # the module the decoder calls
    with pytest.raises(ImageInputError) as caught:
        decoder.decode(_declaring_webp(16000, 16000))
    assert caught.value.kind is ImageProblem.TOO_MANY_PIXELS
    assert caught.value.limit == 24_000_000 // WEBP_PIXEL_SHARE == 12_000_000


def test_webp_has_half_the_pixel_limit_of_the_other_types() -> None:
    decoder = PillowDecoder(max_bytes=10_000_000, max_pixels=400_000, allowed_mimes=TYPES)
    within = (600, 300)  # 180,000 pixels: below half of 400,000
    over = (600, 400)  # 240,000 pixels: above half, below the whole
    assert decoder.decode(_encoded(within, "WEBP"))[1] == "image/webp"
    with pytest.raises(ImageInputError) as caught:
        decoder.decode(_encoded(over, "WEBP"))
    assert caught.value.kind is ImageProblem.TOO_MANY_PIXELS and caught.value.limit == 200_000
    for image_format in ("JPEG", "PNG"):
        assert decoder.decode(_encoded(over, image_format))[0].width == 600
    with pytest.raises(ImageInputError) as png:
        decoder.decode(_encoded((800, 600), "PNG"))
    assert png.value.limit == 400_000


@pytest.mark.parametrize(
    ("types", "side"),
    [(("image/gif",), None), (("image/jpg",), None), ((), None), (("IMAGE/JPEG",), None), (TYPES, 0)],
)
def test_a_decoder_refuses_a_configuration_it_cannot_honour(types: tuple[str, ...], side: int | None) -> None:
    with pytest.raises(ValueError, match=r"allowed image types|max_side"):
        PillowDecoder(max_bytes=10, max_pixels=10, allowed_mimes=types, max_side=side)
    with pytest.raises(ValueError, match="max_metadata"):
        PillowDecoder(max_bytes=10, max_pixels=10, allowed_mimes=TYPES, max_metadata=0)


# Second recheck of the Milestone 10 closeout: memory amplified by metadata.


@pytest.mark.parametrize("image_format", ["JPEG", "PNG", "WEBP"])
@pytest.mark.parametrize("orientation", range(1, 9))
def test_the_orientation_is_read_without_rewriting_the_exif_block(
    monkeypatch: pytest.MonkeyPatch, image_format: str, orientation: int
) -> None:
    """The same pixels as ``ImageOps.exif_transpose``, which is no longer called: rewriting the block decoded
    every tag in it (1.9 GB and 11 s for a hostile block of 19 MB)."""
    data = _encoded(
        (64, 40), image_format, orientation, **({"lossless": True} if image_format == "WEBP" else {})
    )
    with Image.open(io.BytesIO(data)) as image:
        expected = ImageOps.exif_transpose(image).convert("RGB")

    def must_not_rewrite(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("the EXIF block was rewritten")

    monkeypatch.setattr(ImageOps, "exif_transpose", must_not_rewrite)
    for decoder in (FULL, UPLOAD):
        decoded, _mime = decoder.decode(data)
        assert (decoded.width, decoded.height, decoded.rgb) == (
            expected.width,
            expected.height,
            expected.tobytes(),
        )


def _png_with_texts(texts: list[tuple[str, str, bool]]) -> bytes:
    info = PngImagePlugin.PngInfo()
    for key, value, compressed in texts:
        if compressed:
            info.add_itxt(key, value, zip=True)
        else:
            info.add_text(key, value)
    buffer = io.BytesIO()
    Image.new("RGB", (32, 24), (10, 20, 30)).save(buffer, format="PNG", pnginfo=info)
    return buffer.getvalue()


def test_the_text_of_a_png_is_counted_at_the_most_it_can_expand_to() -> None:
    assert png_metadata_size(_encoded((10, 10), "PNG")) == 0
    assert png_metadata_size(_encoded((10, 10), "JPEG")) == 0
    assert png_metadata_size(b"") == 0
    plain = _png_with_texts([("Comment", "x" * 1000, False)])
    assert png_metadata_size(plain) == len("Comment") + 1 + 1000
    expanding = _png_with_texts([("note", "a" * 1_000_000, True)])
    assert len(expanding) < 20_000  # a million characters compress to a few kilobytes
    # at least what it decompresses to, at most Pillow's per-chunk limit
    assert 1_000_000 <= png_metadata_size(expanding) <= PngImagePlugin.MAX_TEXT_CHUNK
    truncated = expanding[: len(expanding) // 2]
    assert png_metadata_size(truncated) <= png_metadata_size(expanding)


def test_an_upload_whose_png_text_could_expand_too_far_is_refused_before_it_is_opened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hostile = _png_with_texts([(f"note{n}", chr(0x1F4C1) + "a" * 999_999, True) for n in range(9)])
    ordinary = _png_with_texts([("Software", "an editor", False), ("XML:com.adobe.xmp", "<x/>" * 500, True)])
    upload = make_upload_decoder(Settings(_env_file=None))
    assert upload.decode(ordinary)[1] == "image/png"  # camera and editor metadata is a few kilobytes
    assert make_decoder(Settings(_env_file=None)).decode(hostile)[1] == "image/png"  # collection: unchanged

    def must_not_open(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("Pillow was asked to open a PNG whose text could expand too far")

    monkeypatch.setattr(Image, "open", must_not_open)
    with pytest.raises(ImageInputError) as caught:
        upload.decode(hostile)
    assert (
        caught.value.kind is ImageProblem.TOO_MUCH_METADATA
        and png_metadata_size(hostile) > UPLOAD_METADATA_LIMIT
    )


def test_a_webp_is_not_limited_by_its_header_when_webp_is_not_accepted() -> None:
    no_webp = PillowDecoder(max_bytes=1_000_000, max_pixels=24_000_000, allowed_mimes=("image/jpeg",))
    with pytest.raises(ImageInputError) as caught:
        no_webp.decode(_declaring_webp(16000, 16000))
    assert caught.value.kind is ImageProblem.UNSUPPORTED_TYPE  # answered 415, not 413


def test_the_webp_limit_is_never_zero() -> None:
    tiny = PillowDecoder(max_bytes=1_000_000, max_pixels=1, allowed_mimes=TYPES)
    assert tiny.decode(_encoded((1, 1), "WEBP"))[1] == "image/webp"
    with pytest.raises(ImageInputError) as caught:
        tiny.decode(_encoded((2, 1), "WEBP"))
    assert caught.value.limit == 1


# Verification of the corrections: a header Pillow walks one step at a time in Python.


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def _png_with_chunks(count: int, kind: bytes = b"prIv", body: bytes = b"") -> bytes:
    png = _encoded((16, 16), "PNG")
    header_end = len(bytes.fromhex("89504e470d0a1a0a")) + 25  # the signature and IHDR
    return png[:header_end] + _chunk(kind, body) * count + png[header_end:]


def _jpeg_with(count: int, segment: bytes) -> bytes:
    jpeg = _encoded((16, 16), "JPEG")
    return jpeg[:2] + segment * count + jpeg[2:]


def test_the_steps_of_pillows_header_parser_are_counted_from_the_bytes() -> None:
    assert parser_steps(_encoded((10, 10), "WEBP"), 100) == 0
    plain_png = parser_steps(_encoded((10, 10), "PNG"), 100)
    assert parser_steps(_png_with_chunks(50), 1000) == plain_png + 50
    assert parser_steps(_png_with_chunks(5000), 100) == 101  # counting stops just past the limit
    plain_jpeg = parser_steps(_encoded((10, 10), "JPEG"), 1000)
    comment = bytes.fromhex("fffe0002")  # an empty comment segment
    assert parser_steps(_jpeg_with(40, comment), 1000) == plain_jpeg + 40
    junk = _jpeg_with(1, bytes.fromhex("fffe0002") + bytes(3000))  # 3000 stray bytes Pillow skips one by one
    assert parser_steps(junk, 10_000) >= plain_jpeg + 3000


@pytest.mark.parametrize(
    "hostile",
    [
        _png_with_chunks(70_000),
        _png_with_chunks(70_000, b"tEXt", b"abc"),  # text that the text limit alone counts as small
        _jpeg_with(70_000, bytes.fromhex("fffe0002")),
        _jpeg_with(70_000, bytes.fromhex("ffe10002")),
        _jpeg_with(1, bytes.fromhex("fffe0002") + bytes(70_000)),
        # final recheck: Pillow reads on after an end-of-image marker, and its length-less markers
        _jpeg_with(1, bytes.fromhex("ffd9") + bytes(70_000)),
        _jpeg_with(1, bytes.fromhex("ffd9") + bytes.fromhex("fffe0002") * 70_000),
        _jpeg_with(70_000, bytes.fromhex("ffd0")),
        _jpeg_with(70_000, bytes.fromhex("fff0")),
        # final recheck: colour profiles inflate like compressed text (nine of 1 MiB each)
        _png_with_chunks(9, b"iCCP", b"icc" + bytes(2) + zlib.compress(bytes(2**20), 9)),
    ],
)
def test_an_upload_that_would_make_pillow_walk_or_inflate_too_much_is_refused_before_it_is_opened(
    monkeypatch: pytest.MonkeyPatch, hostile: bytes
) -> None:
    upload = make_upload_decoder(Settings(_env_file=None))

    def must_not_open(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("Pillow was asked to open a header that costs too much to parse")

    monkeypatch.setattr(Image, "open", must_not_open)
    with pytest.raises(ImageInputError) as caught:
        upload.decode(hostile)
    assert caught.value.kind is ImageProblem.TOO_MUCH_METADATA
    walked = parser_steps(hostile, UPLOAD_PARSER_STEPS) > UPLOAD_PARSER_STEPS
    assert walked or png_metadata_size(hostile) > UPLOAD_METADATA_LIMIT


def test_ordinary_files_and_collection_are_not_limited_by_steps() -> None:
    upload = make_upload_decoder(Settings(_env_file=None))
    assert upload.decode(_png_with_chunks(1000))[1] == "image/png"
    assert upload.decode(_jpeg_with(1000, bytes.fromhex("fffe0002")))[1] == "image/jpeg"
    profile = b"icc" + bytes(2) + zlib.compress(bytes(600_000), 9)  # one colour profile, as editors write
    assert upload.decode(_png_with_chunks(1, b"iCCP", profile))[1] == "image/png"
    assert make_decoder(Settings(_env_file=None)).decode(_png_with_chunks(70_000))[1] == "image/png"


@pytest.mark.parametrize("image_format", ["JPEG", "PNG", "WEBP"])
def test_an_orientation_written_as_a_fraction_turns_the_image_as_the_library_does(image_format: str) -> None:
    # A big-endian EXIF block with one entry: tag 0x0112 of type RATIONAL (5), count 1, the value 6/1 at 26.
    entry = struct.pack(">HHII", 0x0112, 5, 1, 26)
    tiff = bytes.fromhex("4d4d002a") + struct.pack(">IH", 8, 1) + entry + bytes(4) + struct.pack(">II", 6, 1)
    exif = b"Exif" + bytes(2) + tiff
    image = Image.linear_gradient("L").resize((40, 24)).convert("RGB")
    buffer = io.BytesIO()
    image.save(
        buffer, format=image_format, exif=exif, **({"lossless": True} if image_format == "WEBP" else {})
    )
    with Image.open(io.BytesIO(buffer.getvalue())) as opened:
        expected = ImageOps.exif_transpose(opened).convert("RGB")
    decoded, _mime = FULL.decode(buffer.getvalue())
    assert (decoded.width, decoded.height, decoded.rgb) == (
        expected.width,
        expected.height,
        expected.tobytes(),
    )


# Milestone 11 (D-038): 16-bit greyscale is refused, not decoded white.


def _png_16(color_type: int, channels: int, value: int) -> bytes:
    """A 4 x 4 PNG of bit depth 16 with every sample ``value``, written by hand (Pillow writes no RGB16)."""
    sample = value.to_bytes(2, "big") * channels
    raw = b"".join(b"\x00" + sample * 4 for _ in range(4))
    header = struct.pack(">IIBBBBB", 4, 4, 16, color_type, 0, 0, 0)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    signature = bytes.fromhex("89504e470d0a1a0a")
    return signature + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def test_a_16_bit_greyscale_image_is_refused_by_every_decoder() -> None:
    grey = _png_16(color_type=0, channels=1, value=30_000)  # mid-grey that Pillow would turn white
    with Image.open(io.BytesIO(grey)) as image:
        assert image.mode == "I;16" and image.convert("RGB").getpixel((0, 0)) == (255, 255, 255)
    for decoder in (FULL, UPLOAD, make_upload_decoder(Settings(_env_file=None))):
        with pytest.raises(ImageInputError) as caught:
            decoder.decode(grey)
        assert caught.value.kind is ImageProblem.UNSUPPORTED_PIXEL_FORMAT


@pytest.mark.parametrize(("color_type", "channels"), [(2, 3), (6, 4), (4, 2)])
def test_16_bit_colour_images_are_reduced_to_8_bits_correctly_and_accepted(
    color_type: int, channels: int
) -> None:
    """Pillow reads 16-bit RGB, RGBA and grey-with-alpha as 8-bit modes, keeping the high byte."""
    decoded, mime = FULL.decode(_png_16(color_type, channels, value=30_000))
    assert mime == "image/png" and decoded.rgb[:3] == bytes([30_000 >> 8] * 3)
