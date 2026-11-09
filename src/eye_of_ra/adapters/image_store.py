"""Image decoding, validation, metadata stripping, hashing and the local image store (DATASET_PROTOCOL.md C4).

Stored files are re-encoded from pixels, so no EXIF (and therefore no GPS) survives. ``sha256`` and
``image_id`` refer to the stored file bytes.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from eye_of_ra.domain.images import DecodedImage, StoredImage
from eye_of_ra.domain.records import image_id_for

_FORMAT_TO_MIME = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
STORED_MIME = "image/jpeg"
_STORED_QUALITY = 92
_HASH_SIZE = 8


class ImageInputError(ValueError):
    """The bytes are not an acceptable image (type, size, dimensions, or corruption)."""


class PillowDecoder:
    """Validates untrusted bytes against configured limits and decodes them to RGB pixels."""

    def __init__(self, *, max_bytes: int, max_pixels: int, allowed_mimes: tuple[str, ...]) -> None:
        self._max_bytes = max_bytes
        self._max_pixels = max_pixels
        self._allowed = allowed_mimes

    def decode(self, data: bytes) -> tuple[DecodedImage, str]:
        if len(data) > self._max_bytes:
            raise ImageInputError(f"image exceeds {self._max_bytes} bytes")
        Image.MAX_IMAGE_PIXELS = self._max_pixels
        try:
            with Image.open(io.BytesIO(data)) as probe:
                probe.verify()
            with Image.open(io.BytesIO(data)) as image:
                mime = _FORMAT_TO_MIME.get(image.format or "", "")
                if mime not in self._allowed:
                    raise ImageInputError(f"unsupported image type {image.format!r}")
                if image.width * image.height > self._max_pixels:
                    raise ImageInputError("image has too many pixels")
                oriented = ImageOps.exif_transpose(image) or image
                rgb = oriented.convert("RGB")
                return DecodedImage(rgb.width, rgb.height, rgb.tobytes()), mime
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
            raise ImageInputError(f"cannot decode image: {exc}") from exc


def to_pil(decoded: DecodedImage) -> Image.Image:
    return Image.frombytes("RGB", (decoded.width, decoded.height), decoded.rgb)


def dhash(decoded: DecodedImage) -> str:
    """64-bit difference hash: resize to 9x8 grey, compare horizontal neighbours."""
    grey = to_pil(decoded).convert("L").resize((_HASH_SIZE + 1, _HASH_SIZE), Image.Resampling.LANCZOS)
    pixels = grey.tobytes()
    bits = 0
    for row in range(_HASH_SIZE):
        for col in range(_HASH_SIZE):
            left = pixels[row * (_HASH_SIZE + 1) + col]
            right = pixels[row * (_HASH_SIZE + 1) + col + 1]
            bits = (bits << 1) | int(left > right)
    return f"{bits:016x}"


def hamming(hash_a: str, hash_b: str) -> int:
    return bin(int(hash_a, 16) ^ int(hash_b, 16)).count("1")


class ImageStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def path_for(self, image_id: str) -> Path:
        return self.root / image_id[4:6] / f"{image_id}.jpg"

    def save(self, decoded: DecodedImage) -> StoredImage:
        """Re-encode the pixels as metadata-free JPEG, hash the stored bytes, write once."""
        buffer = io.BytesIO()
        to_pil(decoded).save(buffer, format="JPEG", quality=_STORED_QUALITY, optimize=True)
        data = buffer.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        image_id = image_id_for(digest)
        path = self.path_for(image_id)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return StoredImage(image_id, digest, path, decoded.width, decoded.height, dhash(decoded), STORED_MIME)

    def load(self, image_id: str) -> DecodedImage:
        with Image.open(self.path_for(image_id)) as image:
            rgb = image.convert("RGB")
            return DecodedImage(rgb.width, rgb.height, rgb.tobytes())

    def exists(self, image_id: str) -> bool:
        return self.path_for(image_id).exists()
