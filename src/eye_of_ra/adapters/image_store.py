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
from typing import Final

from PIL import ExifTags, Image, JpegImagePlugin, PngImagePlugin, UnidentifiedImageError

from eye_of_ra.domain.images import SUPPORTED_IMAGE_TYPES, DecodedImage, StoredImage
from eye_of_ra.domain.records import image_id_for

# Pillow reports a JPEG that carries a Multi-Picture index (many cameras and phones write one) as "MPO":
# it is a JPEG whose first frame is the photograph.
_FORMAT_TO_MIME = {"JPEG": "image/jpeg", "MPO": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
# The decoders Pillow is allowed to try, by accepted type (the JPEG decoder also opens MPF files).
_DECODER_OF_MIME = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
SUPPORTED_MIME_TYPES = SUPPORTED_IMAGE_TYPES
"""The image types this decoder can accept: the domain's registry, which settings also check."""
if set(_DECODER_OF_MIME) != SUPPORTED_IMAGE_TYPES:  # pragma: no cover - a registry and decoders that drifted
    raise ImportError("the decoders do not match the supported image types")
_UNSUPPORTED_PIXEL_MODES = frozenset({"I", "I;16", "I;16B", "I;16L", "I;16N", "F"})
"""Integer and float pixel modes: Pillow opens a 16-bit greyscale PNG as ``I;16`` and converts it to RGB
by clipping, so most such photographs would become white (Milestone 11, D-038: refused instead)."""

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
WEBP_PIXEL_SHARE = 2
"""A WebP image may have at most 1/2 of the pixel limit: Pillow and libwebp hold the canvas twice and copy
the frame, about 24 bytes per pixel against 7 for PNG and less for JPEG (measured at the Milestone 10
closeout), so the same pixel limit would cost three times the memory."""
UPLOAD_METADATA_LIMIT = 8 * 1024 * 1024
"""The most bytes the text and colour-profile chunks of an uploaded PNG may make Pillow hold or inflate (text
at most 32 MB in memory); camera and editor metadata uses a few kilobytes, a colour profile up to a few
hundred."""
UPLOAD_PARSER_STEPS = 65_536
"""The most PNG chunks, or JPEG markers and stray bytes before the first scan, an upload may make Pillow walk
(about 0.3 s); a 20 MB PNG written in libpng's 8 KB data chunks has about 2,500 chunks."""
_PNG_SIGNATURE = bytes.fromhex("89504e470d0a1a0a")
_JPEG_START = bytes.fromhex("ffd8ff")
_MARKER_PREFIX = 0xFF
_START_OF_SCAN = 0xFFDA
_FILL = 0xFFFF
_ESCAPED = 0xFF00
_PNG_INFLATED_CHUNKS = frozenset({b"zTXt", b"iTXt", b"iCCP"})
_PNG_CHUNK_OVERHEAD = 12  # length, type and checksum
_ZLIB_MAX_EXPANSION = 1032
_RIFF_HEADER = 12
_WEBP_HEADER = 30
_VP8L_SIGNATURE = 0x2F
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
    TOO_MUCH_METADATA = "too_much_metadata"
    UNSUPPORTED_PIXEL_FORMAT = "unsupported_pixel_format"


class ImageInputError(ValueError):
    """The bytes are not an acceptable image (type, size, dimensions, or corruption)."""

    def __init__(
        self, message: str, kind: ImageProblem = ImageProblem.UNDECODABLE, limit: int | None = None
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.limit = limit
        """For ``TOO_MANY_BYTES`` and ``TOO_MANY_PIXELS``: the limit that applied."""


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
    """Validates untrusted bytes against configured limits and decodes them to RGB pixels.

    With ``max_side`` (uploads), an image whose longer side exceeds it is returned with its longer side at
    most ``max_side``: a JPEG is decoded at the smallest reduced scale (1/2, 1/4, 1/8) whose longer side is
    still at least half of ``max_side`` and then resampled (Lanczos) if it is still too large, so it comes out
    between half and all of ``max_side``; other types are resampled to exactly ``max_side``. Only the reduced
    pixels are copied out. An image that already fits is returned unchanged, pixel for pixel. Without
    ``max_side`` (collection, evaluation) nothing is resized. With ``max_metadata`` (uploads), a PNG whose
    text and colour-profile chunks could make Pillow hold or inflate more bytes is refused before it is
    opened (``png_metadata_size``), and with ``max_steps`` (uploads) a PNG or JPEG whose header Pillow would
    walk in more steps (``parser_steps``). Either way only the orientation tag of the EXIF block is read.
    """

    def __init__(
        self,
        *,
        max_bytes: int,
        max_pixels: int,
        allowed_mimes: tuple[str, ...],
        max_side: int | None = None,
        max_metadata: int | None = None,
        max_steps: int | None = None,
    ) -> None:
        unknown = sorted(set(allowed_mimes) - SUPPORTED_MIME_TYPES)
        if not allowed_mimes or unknown:
            raise ValueError(
                f"allowed image types must be a non-empty subset of {sorted(SUPPORTED_MIME_TYPES)}; "
                f"not decodable here: {unknown}"
            )
        if any(value is not None and value < 1 for value in (max_side, max_metadata, max_steps)):
            raise ValueError("max_side, max_metadata and max_steps must be positive")
        self._max_bytes = max_bytes
        self._max_pixels = max_pixels
        self._allowed = allowed_mimes
        self._max_side = max_side
        self._max_metadata = max_metadata
        self._max_steps = max_steps
        # Only the decoders of the accepted types are ever run on untrusted bytes.
        self._formats = [name for mime, name in _DECODER_OF_MIME.items() if mime in allowed_mimes]

    def decode(self, data: bytes) -> tuple[DecodedImage, str]:
        if len(data) > self._max_bytes:
            raise ImageInputError(
                f"image exceeds {self._max_bytes} bytes", ImageProblem.TOO_MANY_BYTES, self._max_bytes
            )
        _allow_pixels(self._max_pixels)
        self._check_declarations(data)
        try:
            mime = self._probe(data)
            return self._pixels(data), mime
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
            raise ImageInputError(
                "image has too many pixels", ImageProblem.TOO_MANY_PIXELS, self._max_pixels
            ) from exc
        except Exception as exc:
            # A decoder may fail on hostile bytes in ways it does not document (a malformed EXIF block raises
            # ``struct.error``): whatever it is, the bytes are refused.
            raise ImageInputError(f"cannot decode image: {type(exc).__name__}") from exc

    def _check_declarations(self, data: bytes) -> None:
        """What a file declares and Pillow would act on while opening it, checked before Pillow sees it."""
        if "WEBP" in self._formats:
            declared = webp_canvas_size(data)
            webp_limit = max(1, self._max_pixels // WEBP_PIXEL_SHARE)
            if declared is not None and declared[0] * declared[1] > webp_limit:
                # Pillow's WebP opener allocates the whole canvas when the file is opened.
                raise ImageInputError("image has too many pixels", ImageProblem.TOO_MANY_PIXELS, webp_limit)
        if self._max_steps is not None and parser_steps(data, self._max_steps) > self._max_steps:
            # Pillow walks PNG chunks and JPEG markers one by one in Python: a file of 20 MB made of empty
            # chunks or tiny segments held a worker for 20 to 30 s. Checked first, so that
            # the walk below is bounded too.
            raise ImageInputError("image has too many metadata segments", ImageProblem.TOO_MUCH_METADATA)
        limit = self._max_metadata
        if limit is not None and "PNG" in self._formats and png_metadata_size(data) > limit:
            # Pillow parses every text chunk and colour profile of a PNG while opening and loading it, a
            # compressed one inflating up to a thousandfold (20,000 small profiles cost 30 s), and holds
            # the text at up to 4 bytes a character.
            raise ImageInputError("image carries too much metadata", ImageProblem.TOO_MUCH_METADATA)

    def _probe(self, data: bytes) -> str:
        """The accepted type, from the header and the file's structure, without decoding any pixel. The
        probe is released when this returns, so what it parsed is not held while the pixels are decoded."""
        with Image.open(io.BytesIO(data), formats=self._formats) as probe:
            mime = _FORMAT_TO_MIME.get(probe.format or "", "")
            if mime not in self._allowed:
                raise ImageInputError(
                    f"unsupported image type {probe.format!r}", ImageProblem.UNSUPPORTED_TYPE
                )
            limit = (
                max(1, self._max_pixels // WEBP_PIXEL_SHARE) if probe.format == "WEBP" else self._max_pixels
            )
            if probe.width * probe.height > limit:
                raise ImageInputError("image has too many pixels", ImageProblem.TOO_MANY_PIXELS, limit)
            if probe.mode in _UNSUPPORTED_PIXEL_MODES:
                raise ImageInputError(
                    "image has an unsupported pixel format", ImageProblem.UNSUPPORTED_PIXEL_FORMAT
                )
            probe.verify()
        return mime

    def _pixels(self, data: bytes) -> DecodedImage:
        """The RGB pixels, turned upright, reduced when ``max_side`` asks for it. Each intermediate image is
        closed as soon as the next exists, so at most two full-size buffers are alive at once."""
        side = self._max_side
        with Image.open(io.BytesIO(data), formats=self._formats) as opened:
            if side is not None and max(opened.size) > side:
                # JPEG only: decode at 1/2, 1/4 or 1/8 scale, never below half the limit, so a photograph
                # larger than the limit is decoded at a fraction of its pixels.
                opened.draft("RGB", _fitting(opened.size, max(1, side // 2)))
            opened.load()
            image = _upright(opened)
            if image is not opened:
                opened.close()
            rgb = image if image.mode == "RGB" else image.convert("RGB")
            if rgb is not image:
                image.close()
            if side is not None and max(rgb.size) > side:
                rgb.thumbnail((side, side), Image.Resampling.LANCZOS)
            return DecodedImage(rgb.width, rgb.height, rgb.tobytes())


_TRANSPOSE_OF_ORIENTATION: Final = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


def _upright(image: Image.Image) -> Image.Image:
    """The image turned as its orientation tag says: the pixels of ``ImageOps.exif_transpose`` (same tag,
    same transposition), without rewriting the EXIF block, which decodes every tag in it (a hostile block of
    19 MB cost 1.9 GB and 11 s that way). Only the orientation tag is read."""
    orientation = image.getexif().get(ExifTags.Base.Orientation, 1)
    try:
        # Looked up as ``exif_transpose`` does, so 6.0 or the rational 6/1 turn the image as 6 does.
        method = _TRANSPOSE_OF_ORIENTATION.get(orientation)
    except TypeError:  # an unhashable value names no orientation
        method = None
    return image if method is None else image.transpose(method)


def parser_steps(data: bytes, stop_after: int) -> int:
    """How many steps Pillow's header parser takes on a file, counted up to just past ``stop_after``: for a
    PNG its chunks, for a JPEG the markers and the stray bytes before the first scan, which Pillow walks one
    by one in Python. 0 for other bytes (WebP is parsed by libwebp)."""
    if data.startswith(_PNG_SIGNATURE):
        return _png_chunks(data, stop_after)
    if data.startswith(_JPEG_START):
        return _jpeg_steps(data, stop_after)
    return 0


def _png_chunks(data: bytes, stop_after: int) -> int:
    count = 0
    offset = len(_PNG_SIGNATURE)
    while offset + _PNG_CHUNK_OVERHEAD <= len(data) and count <= stop_after:
        count += 1
        if data[offset + 4 : offset + 8] == b"IEND":
            break
        offset += _PNG_CHUNK_OVERHEAD + int.from_bytes(data[offset : offset + 4], "big")
    return count


def _jpeg_steps(data: bytes, stop_after: int) -> int:
    """The turns of Pillow's JPEG opener loop (``JpegImageFile._open``) until the start of scan, from Pillow's
    own marker table: one per stray byte (counted, not walked), per fill byte, per marker without a length
    (end of image included: Pillow reads on after it) and per marker segment, skipped by its length."""
    markers = JpegImagePlugin.MARKER
    steps = 0
    position = 2  # Pillow reads the first three bytes and starts again at the 0xFF that ends them
    end = len(data)
    while position < end - 1 and steps <= stop_after:
        if data[position] != _MARKER_PREFIX:
            following = data.find(_MARKER_PREFIX, position)
            if following < 0:
                return steps + end - position
            steps += following - position
            position = following
            continue
        marker = (_MARKER_PREFIX << 8) | data[position + 1]
        steps += 1
        if marker == _START_OF_SCAN:
            break
        if marker in markers:
            if markers[marker][2] is None:
                position += 2
            else:  # the handler reads the length and, when it is at least 2, the rest of the segment
                position += 2 + max(2, int.from_bytes(data[position + 2 : position + 4], "big"))
        elif marker == _FILL:  # the second 0xFF starts the next marker
            position += 1
        elif marker == _ESCAPED:
            position += 2
        else:  # Pillow stops: "no marker found"
            break
    return steps


def png_metadata_size(data: bytes) -> int:
    """The most bytes the metadata chunks of a PNG file make Pillow hold or inflate, from the chunk headers
    alone: a text chunk (``tEXt``) counts its length; a compressed text chunk (``zTXt``, ``iTXt``) or colour
    profile (``iCCP``) the most it can inflate to (zlib expands at most about 1032-fold, and Pillow stops a
    chunk at ``MAX_TEXT_CHUNK``). Text is held at up to 4 bytes a character. 0 for bytes that are not PNG."""
    if not data.startswith(_PNG_SIGNATURE):
        return 0
    total = 0
    offset = len(_PNG_SIGNATURE)
    while offset + _PNG_CHUNK_OVERHEAD <= len(data):
        length = int.from_bytes(data[offset : offset + 4], "big")
        kind = data[offset + 4 : offset + 8]
        if kind == b"IEND":
            break
        if kind == b"tEXt":
            total += length
        elif kind in _PNG_INFLATED_CHUNKS:
            total += max(length, min(PngImagePlugin.MAX_TEXT_CHUNK, length * _ZLIB_MAX_EXPANSION))
        offset += _PNG_CHUNK_OVERHEAD + length
    return total


def webp_canvas_size(data: bytes) -> tuple[int, int] | None:
    """The canvas size a WebP file declares (simple lossy, lossless or extended format), or ``None`` when the
    bytes are not a WebP header this function can read (Pillow then decides)."""
    if len(data) < _WEBP_HEADER or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    kind = data[12:16]
    if kind == b"VP8X":
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
        return width, height
    if kind == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
        width = int.from_bytes(data[26:28], "little") & 0x3FFF
        height = int.from_bytes(data[28:30], "little") & 0x3FFF
        return width, height
    if kind == b"VP8L" and data[20] == _VP8L_SIGNATURE:
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    return None


def _fitting(size: tuple[int, int], limit: int) -> tuple[int, int]:
    """The size, kept in proportion, whose longer side is ``limit``."""
    width, height = size
    scale = limit / max(width, height)
    return max(1, round(width * scale)), max(1, round(height * scale))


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
