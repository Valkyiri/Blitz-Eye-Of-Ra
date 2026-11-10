"""Image decoding, validation, metadata stripping, hashing and the local image store (DATASET_PROTOCOL.md C4).

Stored files are re-encoded from pixels, so no EXIF (and therefore no GPS) survives. ``sha256`` and
``image_id`` refer to the stored file bytes.
"""

from __future__ import annotations

import hashlib
import io
import warnings
from enum import StrEnum
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from eye_of_ra.domain.images import DecodedImage, StoredImage
from eye_of_ra.domain.records import image_id_for

# Pillow reports a JPEG that carries a Multi-Picture index (many cameras and phones write one) as "MPO":
# it is a JPEG whose first frame is the photograph.
_FORMAT_TO_MIME = {"JPEG": "image/jpeg", "MPO": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
# The decoders Pillow is allowed to try, by accepted type (the JPEG decoder also opens MPF files).
_DECODER_OF_MIME = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
SUPPORTED_MIME_TYPES = frozenset(_DECODER_OF_MIME)
"""The image types this decoder can accept; any other configured type would refuse every upload."""

# Pillow reports problems of untrusted files as warnings whose text carries values from the file (a
# declared size, a tag number). The decoder enforces its own limits and refuses what it cannot read, so
# these warnings say nothing an operator needs, and printing them would put upload values on the
# console (and keep one registry entry per distinct text for the life of the process).
warnings.filterwarnings("ignore", module=r"PIL(\.|$)")
warnings.filterwarnings("ignore", category=Image.DecompressionBombWarning)
STORED_MIME = "image/jpeg"
_STORED_QUALITY = 92
_HASH_SIZE = 8


_THUMBNAIL_QUALITY = 82
_RIFF_HEADER = 12
_BMP_HEADER = 14
_FTYP_HEADER = 12
_HEIF_BRANDS = frozenset({b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"})
_AVIF_BRANDS = frozenset({b"avif", b"avis"})
_SIGNATURES: tuple[tuple[bytes, str], ...] = tuple(
    (bytes.fromhex(prefix), name)
    for prefix, name in (
        ("ffd8ff", "JPEG"),
        ("89504e470d0a1a0a", "PNG"),
        ("474946383761", "GIF"),
        ("474946383961", "GIF"),
        ("49492a00", "TIFF"),
        ("4d4d002a", "TIFF"),
        ("00000100", "ICO"),
        ("38425053", "PSD"),
        ("0000000c6a502020", "JPEG2000"),
    )
)


class ImageProblem(StrEnum):
    """Why bytes were refused, for callers that answer a person or a client (the message is for logs)."""

    TOO_MANY_BYTES = "too_many_bytes"
    TOO_MANY_PIXELS = "too_many_pixels"
    UNSUPPORTED_TYPE = "unsupported_type"
    UNDECODABLE = "undecodable"


class ImageInputError(ValueError):
    """The bytes are not an acceptable image (type, size, dimensions, or corruption)."""

    def __init__(self, message: str, kind: ImageProblem = ImageProblem.UNDECODABLE) -> None:
        super().__init__(message)
        self.kind = kind


def sniff_image_type(data: bytes) -> str | None:
    """The image type a file's leading bytes announce, or ``None`` when they announce none this module
    knows. Used only to tell "an image of a type that is not accepted" from "not an image": nothing is
    decoded on the strength of it."""
    for signature, name in _SIGNATURES:
        if data.startswith(signature):
            return name
    # Two letters are not a signature: a bitmap also has four reserved zero bytes in its header.
    if len(data) >= _BMP_HEADER and data[:2] == b"BM" and data[6:10] == bytes(4):
        return "BMP"
    if len(data) >= _RIFF_HEADER and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    if len(data) >= _FTYP_HEADER and data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in _HEIF_BRANDS:
            return "HEIC"
        if brand in _AVIF_BRANDS:
            return "AVIF"
    return None


class PillowDecoder:
    """Validates untrusted bytes against configured limits and decodes them to RGB pixels."""

    def __init__(self, *, max_bytes: int, max_pixels: int, allowed_mimes: tuple[str, ...]) -> None:
        self._max_bytes = max_bytes
        self._max_pixels = max_pixels
        self._allowed = allowed_mimes
        # Only the decoders of the accepted types are ever run on untrusted bytes.
        self._formats = [name for mime, name in _DECODER_OF_MIME.items() if mime in allowed_mimes]

    def decode(self, data: bytes) -> tuple[DecodedImage, str]:
        if len(data) > self._max_bytes:
            raise ImageInputError(f"image exceeds {self._max_bytes} bytes", ImageProblem.TOO_MANY_BYTES)
        _allow_pixels(self._max_pixels)
        try:
            # The header is enough for the type and the size: nothing is decoded before both are accepted.
            with Image.open(io.BytesIO(data), formats=self._formats) as probe:
                mime = _FORMAT_TO_MIME.get(probe.format or "", "")
                if mime not in self._allowed:
                    raise ImageInputError(
                        f"unsupported image type {probe.format!r}", ImageProblem.UNSUPPORTED_TYPE
                    )
                if probe.width * probe.height > self._max_pixels:
                    raise ImageInputError("image has too many pixels", ImageProblem.TOO_MANY_PIXELS)
                probe.verify()
            with Image.open(io.BytesIO(data), formats=self._formats) as image:
                # In place and without a second copy when the pixels are already RGB: the same pixels
                # as a transposed copy converted again, with two full-size buffers fewer.
                ImageOps.exif_transpose(image, in_place=True)
                rgb = image if image.mode == "RGB" else image.convert("RGB")
                return DecodedImage(rgb.width, rgb.height, rgb.tobytes()), mime
        except ImageInputError:
            raise
        except UnidentifiedImageError as exc:
            announced = sniff_image_type(data)
            if announced is not None and announced not in self._formats:
                raise ImageInputError(
                    f"unsupported image type {announced!r}", ImageProblem.UNSUPPORTED_TYPE
                ) from exc
            raise ImageInputError("cannot decode image: not a readable image") from exc
        except Image.DecompressionBombError as exc:
            raise ImageInputError("image has too many pixels", ImageProblem.TOO_MANY_PIXELS) from exc
        except Exception as exc:
            # A decoder may fail on hostile bytes in ways it does not document (a malformed EXIF block raises
            # ``struct.error``): whatever it is, the bytes are refused.
            raise ImageInputError(f"cannot decode image: {type(exc).__name__}") from exc


def _allow_pixels(max_pixels: int) -> None:
    """Pillow has one process-wide pixel limit. The decoder enforces its own limit from the header, so the
    library limit is only ever raised to it, never lowered: lowering it would also refuse the stored
    gallery photographs that are read in the same process."""
    current = Image.MAX_IMAGE_PIXELS
    if current is not None and max_pixels > current:
        Image.MAX_IMAGE_PIXELS = max_pixels


def to_pil(decoded: DecodedImage) -> Image.Image:
    return Image.frombytes("RGB", (decoded.width, decoded.height), decoded.rgb)


def thumbnail_jpeg(decoded: DecodedImage, max_side: int) -> bytes:
    """A metadata-free JPEG of the image no larger than ``max_side`` on its longer side (never enlarged)."""
    return _reduced_jpeg(to_pil(decoded), max_side)


def _reduced_jpeg(image: Image.Image, max_side: int) -> bytes:
    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=_THUMBNAIL_QUALITY, optimize=True)
    return buffer.getvalue()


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

    def thumbnail(self, image_id: str, max_side: int) -> bytes:
        """A reduced, metadata-free JPEG of a stored image, decoded at a reduced scale. A missing, damaged
        or otherwise unreadable file raises ``ImageInputError`` and nothing else."""
        try:
            with Image.open(self.path_for(image_id), formats=["JPEG"]) as image:
                image.draft("RGB", (max_side, max_side))
                return _reduced_jpeg(image.convert("RGB"), max_side)
        except Exception as exc:
            raise ImageInputError(f"stored image cannot be read: {type(exc).__name__}") from exc

    def exists(self, image_id: str) -> bool:
        return self.path_for(image_id).exists()
