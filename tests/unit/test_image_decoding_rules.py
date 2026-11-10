"""Milestone 10 rules of the image decoder: every refusal names its kind, only the decoders of the accepted
types run on untrusted bytes, a recognisable but unaccepted type is told apart from garbage, and thumbnails
are small metadata-free JPEGs. Images are SYNTHETIC (generated in the test)."""

from __future__ import annotations

import base64
import io
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageOps

from eye_of_ra.adapters.image_store import (
    SUPPORTED_MIME_TYPES,
    ImageInputError,
    ImageProblem,
    ImageStore,
    PillowDecoder,
    sniff_image_type,
    thumbnail_jpeg,
)
from tests import fakes

JPEG_ONLY = PillowDecoder(max_bytes=5_000_000, max_pixels=10_000_000, allowed_mimes=("image/jpeg",))
THREE_TYPES = PillowDecoder(
    max_bytes=5_000_000, max_pixels=10_000_000, allowed_mimes=("image/jpeg", "image/png", "image/webp")
)
HEIC_HEADER = bytes.fromhex("00000018") + b"ftypheic" + bytes(16)
AVIF_HEADER = bytes.fromhex("0000001c") + b"ftypavif" + bytes(20)
# A SYNTHETIC JPEG (a generated image, then one random mutation of its EXIF block) found by the Milestone 10
# review: Pillow raises ``struct.error`` while it applies the orientation, an exception no documentation
# lists for a decoder.
MALFORMED_EXIF_JPEG = base64.b64decode(
    """
/9j/4AAQSkZJRgABAYYAAQABAAD/4QA6RXhpZgAATU0AKgAAAAgAAgEAAAIAAAAMAAAAJgESAAMAAAABAAYAAAAAAABkZXNjcmlw
dGlvbgD/2wBDAAgGBgcGBQgHBwfgCQgKDBQNDAsLDBkSEw8UHRofHh2vHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/
2wBDAQkJGQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMuEyMkMyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAw
AEADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIh
MUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1
dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3
+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMi
MoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOE
hYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMB
AAIRAxEAPwC/psK6lcKEkxPsd4zLDGqANtPTqQpOOQOSfQ1k28CJpYuWvpbk3kIVreRN4mGwsuDnILBsrndtbBzzin2sskMd+U/e
tJNjZNKYjllbKrtYmM535OThiMAD5lPtToulTOXn82NXjiVchGBGNgUso4AQ7c84YAHkkfcb5HdPps/Trr10s/XZKDqQTqK9mr3t
bpdWV2ml1/PYvx2UWpW9xaXUUrmJSbd2gMisGI27n+VfvOxxk/KTk5rPgT7HbGKG0VbT97sbyPNIJBBLuuAvzBAemcDBGMhyQyXU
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
"""
)


def _encoded(image_format: str, size: tuple[int, int] = (32, 24)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (120, 80, 40)).save(buffer, format=image_format)
    return buffer.getvalue()


def _kind(decoder: PillowDecoder, data: bytes) -> ImageProblem:
    with pytest.raises(ImageInputError) as caught:
        decoder.decode(data)
    return caught.value.kind


def test_every_refusal_names_its_kind() -> None:
    jpeg = fakes.synthetic_jpeg((10, 20, 30), seed=1)
    tiny = PillowDecoder(max_bytes=100, max_pixels=10_000_000, allowed_mimes=("image/jpeg",))
    few = PillowDecoder(max_bytes=5_000_000, max_pixels=1000, allowed_mimes=("image/jpeg",))
    assert _kind(tiny, jpeg) is ImageProblem.TOO_MANY_BYTES
    assert _kind(few, jpeg) is ImageProblem.TOO_MANY_PIXELS
    assert _kind(JPEG_ONLY, b"not an image at all") is ImageProblem.UNDECODABLE
    assert _kind(JPEG_ONLY, b"") is ImageProblem.UNDECODABLE
    assert _kind(JPEG_ONLY, jpeg[: len(jpeg) // 3]) is ImageProblem.UNDECODABLE  # truncated JPEG
    assert ImageInputError("plain").kind is ImageProblem.UNDECODABLE


@pytest.mark.parametrize("image_format", ["GIF", "BMP", "TIFF", "PNG", "WEBP"])
def test_a_recognisable_type_that_is_not_accepted_is_unsupported_not_garbage(image_format: str) -> None:
    assert _kind(JPEG_ONLY, _encoded(image_format)) is ImageProblem.UNSUPPORTED_TYPE


@pytest.mark.parametrize("header", [HEIC_HEADER, AVIF_HEADER])
def test_phone_formats_are_recognised_as_unsupported_without_a_decoder(header: bytes) -> None:
    assert _kind(THREE_TYPES, header) is ImageProblem.UNSUPPORTED_TYPE


def test_accepted_types_still_decode() -> None:
    for image_format, mime in (("JPEG", "image/jpeg"), ("PNG", "image/png"), ("WEBP", "image/webp")):
        decoded, found = THREE_TYPES.decode(_encoded(image_format))
        assert (decoded.width, decoded.height, found) == (32, 24, mime)


def test_only_the_decoders_of_accepted_types_are_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pillow is never asked to try a decoder outside the accepted types, whatever the bytes are."""
    asked: list[Any] = []
    real_open = Image.open

    def recording_open(fp: Any, mode: Any = "r", formats: Any = None) -> Any:
        asked.append(formats)
        return real_open(fp, mode, formats)

    # the decoder calls ``PIL.Image.open`` through its own import of the module
    monkeypatch.setattr(Image, "open", recording_open)
    JPEG_ONLY.decode(fakes.synthetic_jpeg((1, 2, 3), seed=4))
    with pytest.raises(ImageInputError):
        JPEG_ONLY.decode(_encoded("BMP"))
    with pytest.raises(ImageInputError):
        THREE_TYPES.decode(_encoded("TIFF"))
    assert asked and all(formats in (["JPEG"], ["JPEG", "PNG", "WEBP"]) for formats in asked)


def test_sniffing_reads_signatures_only() -> None:
    assert sniff_image_type(_encoded("JPEG")) == "JPEG"
    assert sniff_image_type(_encoded("PNG")) == "PNG"
    assert sniff_image_type(_encoded("GIF")) == "GIF"
    assert sniff_image_type(_encoded("BMP")) == "BMP"
    assert sniff_image_type(_encoded("TIFF")) == "TIFF"
    assert sniff_image_type(_encoded("WEBP")) == "WEBP"
    assert sniff_image_type(HEIC_HEADER) == "HEIC" and sniff_image_type(AVIF_HEADER) == "AVIF"
    assert sniff_image_type(b"") is None and sniff_image_type(b"<svg xmlns='x'/>") is None
    assert sniff_image_type(bytes(8) + b"ftypmp42") is None  # an ISO media file that is not an image


def test_refusal_messages_carry_no_memory_addresses_or_paths() -> None:
    for data in (b"junk", _encoded("BMP"), fakes.synthetic_jpeg((9, 9, 9), seed=2)[:200]):
        with pytest.raises(ImageInputError) as caught:
            JPEG_ONLY.decode(data)
        message = str(caught.value)
        assert "0x" not in message and "BytesIO" not in message and "\\" not in message


def test_thumbnail_is_a_small_jpeg_without_metadata_and_never_enlarged() -> None:
    source = Image.new("RGB", (800, 400), "navy")
    exif = source.getexif()
    exif[0x010E] = "synthetic description that must not survive"
    buffer = io.BytesIO()
    source.save(buffer, format="JPEG", exif=exif)
    decoded, _mime = THREE_TYPES.decode(buffer.getvalue())
    data = thumbnail_jpeg(decoded, 360)
    with Image.open(io.BytesIO(data)) as thumbnail:
        assert thumbnail.format == "JPEG" and thumbnail.size == (360, 180)
        assert len(thumbnail.getexif()) == 0
    small, _mime = THREE_TYPES.decode(_encoded("PNG", (40, 30)))
    with Image.open(io.BytesIO(thumbnail_jpeg(small, 360))) as unchanged:
        assert unchanged.size == (40, 30)


def test_a_jpeg_whose_metadata_breaks_the_library_is_decoded_upright_not_raised() -> None:
    """Rewriting this EXIF block raises ``struct.error`` in Pillow (``ImageOps.exif_transpose`` does): the
    decoder of the Milestone 10 closeout reads the orientation tag only, so the photograph is decoded and
    turned upright instead of refused."""
    assert MALFORMED_EXIF_JPEG.startswith(bytes.fromhex("ffd8ff"))
    with Image.open(io.BytesIO(MALFORMED_EXIF_JPEG)) as image, pytest.raises(struct.error):
        ImageOps.exif_transpose(image)
    decoded, mime = THREE_TYPES.decode(MALFORMED_EXIF_JPEG)
    with Image.open(io.BytesIO(MALFORMED_EXIF_JPEG)) as image:
        assert image.getexif().get(0x0112) == 6 and image.size == (64, 48)
    assert (decoded.width, decoded.height, mime) == (48, 64, "image/jpeg")


@pytest.mark.parametrize(
    "failure", [struct.error("bad field"), KeyError("tag"), RuntimeError("x"), ZeroDivisionError()]
)
def test_any_failure_inside_a_decoder_is_a_refusal(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    def broken(_image: Any, *_arguments: Any) -> Any:
        raise failure

    monkeypatch.setattr(Image.Image, "getexif", broken)  # where a malformed EXIF block is read
    with pytest.raises(ImageInputError) as caught:
        THREE_TYPES.decode(fakes.synthetic_jpeg((5, 6, 7), seed=3))
    assert caught.value.kind is ImageProblem.UNDECODABLE and caught.value.__cause__ is failure
    assert "bad field" not in str(caught.value) and "tag" not in str(caught.value)


def test_a_jpeg_with_a_multi_picture_index_is_a_jpeg() -> None:
    """Cameras and phones write JPEGs with a Multi-Picture index; Pillow calls them MPO. The first frame is
    the photograph and the type is JPEG."""
    buffer = io.BytesIO()
    first, second = Image.new("RGB", (64, 48), (200, 150, 90)), Image.new("RGB", (64, 48), (9, 15, 20))
    first.save(buffer, format="MPO", save_all=True, append_images=[second])
    with Image.open(io.BytesIO(buffer.getvalue()), formats=["JPEG"]) as opened:
        assert opened.format == "MPO"  # what the library reports for these bytes
    decoded, mime = JPEG_ONLY.decode(buffer.getvalue())
    assert (decoded.width, decoded.height, mime) == (64, 48, "image/jpeg")
    red, green, blue = decoded.rgb[0], decoded.rgb[1], decoded.rgb[2]
    assert abs(red - 200) < 12 and abs(green - 150) < 12 and abs(blue - 90) < 12  # the first frame
    png_only = PillowDecoder(max_bytes=5_000_000, max_pixels=10_000_000, allowed_mimes=("image/png",))
    assert _kind(png_only, buffer.getvalue()) is ImageProblem.UNSUPPORTED_TYPE


def test_two_letters_are_not_a_bitmap() -> None:
    note = b"BM is how this note starts, and it is not an image"
    assert sniff_image_type(note) is None
    assert _kind(JPEG_ONLY, note) is ImageProblem.UNDECODABLE
    assert sniff_image_type(_encoded("BMP")) == "BMP"


def test_the_pixel_limit_is_enforced_without_lowering_the_library_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The library has one process-wide pixel limit, which also governs the stored gallery photographs. The
    decoder checks its own limit from the header and only ever raises the library's."""
    before = Image.MAX_IMAGE_PIXELS
    strict = PillowDecoder(max_bytes=5_000_000, max_pixels=1000, allowed_mimes=("image/jpeg",))
    assert _kind(strict, fakes.synthetic_jpeg((1, 2, 3), seed=5)) is ImageProblem.TOO_MANY_PIXELS
    assert before == Image.MAX_IMAGE_PIXELS
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 2000)
    generous = PillowDecoder(max_bytes=5_000_000, max_pixels=400_000, allowed_mimes=("image/jpeg",))
    decoded, _mime = generous.decode(fakes.synthetic_jpeg((1, 2, 3), seed=5))
    assert decoded.width * decoded.height == 640 * 480 and Image.MAX_IMAGE_PIXELS == 400_000


def test_the_store_makes_reduced_copies_and_refuses_what_it_cannot_read(tmp_path: Path) -> None:
    store = ImageStore(tmp_path)
    decoded, _mime = THREE_TYPES.decode(fakes.synthetic_jpeg((90, 120, 30), seed=6, size=(1280, 960)))
    stored = store.save(decoded)
    with Image.open(io.BytesIO(store.thumbnail(stored.image_id, 360))) as reduced:
        assert reduced.format == "JPEG" and reduced.size == (360, 270) and len(reduced.getexif()) == 0
    with Image.open(io.BytesIO(store.thumbnail(stored.image_id, 5000))) as unchanged:
        assert unchanged.size == (1280, 960)  # never enlarged
    with pytest.raises(ImageInputError, match="FileNotFoundError"):
        store.thumbnail("img_0000000000000000", 360)
    store.path_for(stored.image_id).write_bytes(b"damaged on disk")
    with pytest.raises(ImageInputError):
        store.thumbnail(stored.image_id, 360)
    # a stored file of another type is not opened either: the store writes JPEG only
    store.path_for(stored.image_id).write_bytes(_encoded("PNG"))
    with pytest.raises(ImageInputError):
        store.thumbnail(stored.image_id, 360)


def _reference_decode(data: bytes) -> tuple[int, int, bytes]:
    """The decoding before the Milestone 10 closeout: a transposed copy, converted again."""
    with Image.open(io.BytesIO(data)) as image:
        oriented = ImageOps.exif_transpose(image) or image
        rgb = oriented.convert("RGB")
        return rgb.width, rgb.height, rgb.tobytes()


def _oriented(image_format: str, mode: str, orientation: int) -> bytes:
    image = Image.new(mode, (40, 24))
    for x in range(40):
        for y in range(24):
            grey = (x * 6) % 256
            colour = (grey, (y * 10) % 256, 128, 255)
            if mode in {"L", "P"}:
                image.putpixel((x, y), grey)
            elif mode == "LA":
                image.putpixel((x, y), (grey, 200))
            else:
                image.putpixel((x, y), colour[: len(mode)])
    exif = image.getexif()
    exif[0x0112] = orientation
    buffer = io.BytesIO()
    options: dict[str, Any] = {"exif": exif} if image_format != "PNG" or mode != "P" else {}
    image.save(buffer, format=image_format, **options)
    return buffer.getvalue()


@pytest.mark.parametrize("orientation", range(1, 9))
def test_fewer_copies_give_the_same_pixels(orientation: int) -> None:
    """Transposing in place and not converting RGB again (closeout) gives the pixels of the earlier decoder
    exactly, for every EXIF orientation and the modes the accepted formats produce."""
    cases = [
        ("JPEG", "RGB"),
        ("JPEG", "L"),
        ("JPEG", "CMYK"),
        ("PNG", "RGB"),
        ("PNG", "RGBA"),
        ("PNG", "LA"),
        ("PNG", "L"),
        ("PNG", "P"),
        ("WEBP", "RGB"),
        ("WEBP", "RGBA"),
    ]
    for image_format, mode in cases:
        data = _oriented(image_format, mode, orientation)
        decoded, _mime = THREE_TYPES.decode(data)
        assert (decoded.width, decoded.height, decoded.rgb) == _reference_decode(data), (image_format, mode)


def test_library_warnings_with_upload_values_are_not_printed(tmp_path: Path) -> None:
    """Pillow warns about hostile files with values taken from them (a declared size, a tag); under the
    service's default warning filters nothing of it reaches the console."""
    script = tmp_path / "decode.py"
    script.write_text(
        "import io, struct, zlib\n"
        "from PIL import Image\n"
        "from eye_of_ra.adapters.image_store import ImageInputError, PillowDecoder\n"
        "def png(width, height):\n"
        "    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)\n"
        "    def chunk(kind, body):\n"
        "        crc = struct.pack('>I', zlib.crc32(kind + body))\n"
        "        return struct.pack('>I', len(body)) + kind + body + crc\n"
        "    return b'\\x89PNG\\r\\n\\x1a\\n' + chunk(b'IHDR', header) + chunk(b'IEND', b'')\n"
        "decoder = PillowDecoder(max_bytes=10_000_000, max_pixels=50_000_000, allowed_mimes=('image/png',))\n"
        "for side in range(9460, 9480):\n"
        "    try:\n"
        "        decoder.decode(png(side, side))\n"
        "    except ImageInputError as exc:\n"
        "        assert exc.kind.value == 'too_many_pixels', exc\n"
        "registry = getattr(Image, '__warningregistry__', {})\n"
        "print('registry', len([key for key in registry if key != 'version']))\n",
        encoding="utf-8",
    )
    completed = subprocess.run(
        [sys.executable, str(script)], capture_output=True, text=True, timeout=120, check=False, cwd=tmp_path
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stderr == "" and completed.stdout.strip() == "registry 0"


def test_only_types_with_a_decoder_are_supported() -> None:
    assert {"image/jpeg", "image/png", "image/webp"} == SUPPORTED_MIME_TYPES
