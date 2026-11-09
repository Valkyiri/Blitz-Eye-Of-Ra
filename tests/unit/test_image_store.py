"""Image decoding limits, metadata stripping, perceptual hashing and the content-addressed store."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

from eye_of_ra.adapters.image_store import ImageInputError, ImageStore, PillowDecoder, dhash, hamming
from eye_of_ra.domain.records import image_id_for
from tests import fakes

DECODER = PillowDecoder(max_bytes=5_000_000, max_pixels=10_000_000, allowed_mimes=("image/jpeg", "image/png"))


def test_decoder_accepts_jpeg_and_png_and_reports_mime() -> None:
    decoded, mime = DECODER.decode(fakes.synthetic_jpeg((10, 200, 30), seed=1))
    assert (decoded.width, decoded.height, mime) == (640, 480, "image/jpeg")
    buffer = io.BytesIO()
    Image.new("RGB", (20, 10), "blue").save(buffer, format="PNG")
    decoded_png, mime_png = DECODER.decode(buffer.getvalue())
    assert (decoded_png.width, decoded_png.height, mime_png) == (20, 10, "image/png")


@pytest.mark.parametrize("payload", [b"not an image", b"", b"\xff\xd8\xff\xe0truncated"])
def test_decoder_rejects_garbage(payload: bytes) -> None:
    with pytest.raises(ImageInputError):
        DECODER.decode(payload)


def test_decoder_rejects_unsupported_type_and_oversize() -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buffer, format="GIF")
    with pytest.raises(ImageInputError, match="unsupported"):
        DECODER.decode(buffer.getvalue())
    small = PillowDecoder(max_bytes=100, max_pixels=10_000_000, allowed_mimes=("image/jpeg",))
    with pytest.raises(ImageInputError, match="exceeds"):
        small.decode(fakes.synthetic_jpeg((1, 2, 3), seed=2))
    few_pixels = PillowDecoder(max_bytes=5_000_000, max_pixels=1000, allowed_mimes=("image/jpeg",))
    with pytest.raises(ImageInputError):
        few_pixels.decode(fakes.synthetic_jpeg((1, 2, 3), seed=2))


def test_dhash_is_stable_and_separates_different_images() -> None:
    same_a, _ = DECODER.decode(fakes.synthetic_jpeg((200, 30, 30), seed=1))
    same_b, _ = DECODER.decode(fakes.synthetic_jpeg((200, 30, 30), seed=1))
    other, _ = DECODER.decode(fakes.synthetic_jpeg((30, 30, 200), seed=9, size=(400, 300)))
    assert dhash(same_a) == dhash(same_b)
    assert len(dhash(same_a)) == 16
    assert hamming(dhash(same_a), dhash(same_a)) == 0
    assert hamming("0000000000000000", "ffffffffffffffff") == 64
    assert dhash(other) != dhash(same_a)


def test_store_saves_metadata_free_jpeg_addressed_by_content(tmp_path: Path) -> None:
    store = ImageStore(tmp_path)
    exif_image = Image.new("RGB", (64, 48), "green")
    exif = exif_image.getexif()
    exif[0x0110] = "SyntheticCam"  # camera model: metadata that must not survive storage
    exif[0x0132] = "2020:01:01 00:00:00"  # DateTime
    buffer = io.BytesIO()
    exif_image.save(buffer, format="JPEG", exif=exif.tobytes())
    with Image.open(io.BytesIO(buffer.getvalue())) as original:
        assert original.getexif()[0x0110] == "SyntheticCam"
    decoded, _ = DECODER.decode(buffer.getvalue())
    stored = store.save(decoded)
    assert stored.image_id == image_id_for(stored.sha256)
    assert stored.path == tmp_path / stored.image_id[4:6] / f"{stored.image_id}.jpg"
    assert store.exists(stored.image_id)
    with Image.open(stored.path) as saved:
        assert dict(saved.getexif()) == {}
    reloaded = store.load(stored.image_id)
    assert (reloaded.width, reloaded.height) == (64, 48)
    assert store.save(decoded).image_id == stored.image_id
