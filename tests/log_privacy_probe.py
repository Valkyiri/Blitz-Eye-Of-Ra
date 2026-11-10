"""Drives the service with the logging configuration of ``serve``, for
``tests/integration/test_log_privacy.py``.

Run as a script in a fresh process: ``python -W default tests/log_privacy_probe.py <scratch folder>``. Every
log line goes to the standard error stream exactly as under ``serve``; the standard output gets one JSON
object with the status of each request. Planted values (``TOKEN``) travel in every place a client controls,
and local paths in the failures of the service. The service is SYNTHETIC (``tests/api_world.py``).
"""

from __future__ import annotations

import io
import json
import logging.config
import struct
import sys
import warnings
import zlib
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

from eye_of_ra.adapters.registry_loader import load_registry
from eye_of_ra.application.pipeline import SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.interfaces.api import create_app
from eye_of_ra.interfaces.composition import PipelineUnavailableError
from eye_of_ra.interfaces.service_logging import capture_warnings, service_log_config
from tests import fakes
from tests.api_world import build_world

TOKEN = "PLANTED7F3"  # noqa: S105 - a planted value, not a credential
SECRET_USER = "secretuser7f3"  # noqa: S105 - a planted user name
ROOT = Path(__file__).resolve().parents[1]
UNAVAILABLE_PATHS = (
    str(ROOT / "artifacts" / "calibration.json"),
    f"{str(ROOT).lower()}\\artifacts {chr(0x1F4C1)} {chr(0x81)}",
    f"C:\\Users\\{SECRET_USER}\\artifacts\\gallery",
    f"/home/{SECRET_USER}/corpus",
    f"D:\\My Eye Data\\{SECRET_USER}\\gallery.npz",
    f"/srv/{SECRET_USER}/x",
    f"file://localhost/home/{SECRET_USER}/y",
    f"//server/share/{SECRET_USER}/y",
    f"~{SECRET_USER}/z",
    f"C:\\Users\\Smith, {SECRET_USER}\\x.txt",
    f"\\Users\\{SECRET_USER}\\x",
)
"""Paths in an unavailable pipeline's reason, one per line: a path in free text runs to its line's end."""


def jpeg_with_planted_content() -> bytes:
    """A landmark JPEG carrying the token in its EXIF description and in a comment segment."""
    image = Image.open(io.BytesIO(fakes.landmark_jpeg("lm_great_sphinx", 3)))
    exif = image.getexif()
    exif[0x010E] = f"description {TOKEN}"
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif, comment=f"comment {TOKEN}".encode())
    return buffer.getvalue()


def png_declaring(width: int, height: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IEND", b"")


def webp_declaring(width: int, height: int) -> bytes:
    body = bytes(4) + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    payload = b"WEBP" + b"VP8X" + len(body).to_bytes(4, "little") + body
    return b"RIFF" + len(payload).to_bytes(4, "little") + payload


def png_with_expanding_text() -> bytes:
    """A small PNG whose compressed text chunks would expand to millions of characters."""
    info = PngImagePlugin.PngInfo()
    for number in range(12):
        info.add_itxt(f"note {TOKEN} {number}", TOKEN * 100_000, zip=True)
    buffer = io.BytesIO()
    Image.new("RGB", (32, 24)).save(buffer, format="PNG", pnginfo=info)
    return buffer.getvalue()


def main() -> None:
    logging.config.dictConfig(service_log_config("DEBUG"))
    capture_warnings()  # as ``serve`` does
    scratch = Path(sys.argv[1])
    registry = load_registry(ROOT / "data" / "landmarks.json")
    world = build_world(scratch / "world", registry)
    statuses: dict[str, int] = {}
    headers = {"X-Planted": f"header {TOKEN}", "User-Agent": f"agent {TOKEN}", "Cookie": f"session={TOKEN}"}
    name = f"holiday {TOKEN}.jpg"
    with TestClient(create_app(lambda: world.pipeline, world.settings)) as client:

        def post(key: str, path: str, payload: bytes, **extra: object) -> None:
            files = {"image": (name, payload, "image/jpeg")}
            response = client.post(f"{path}?q={TOKEN}", files=files, headers=headers, **extra)  # type: ignore[arg-type]
            statuses[key] = response.status_code

        post("identify", "/v1/identify", jpeg_with_planted_content())
        post("ask", "/v1/ask", jpeg_with_planted_content(), data={"question": f"When was {TOKEN} built?"})
        post("too long", "/v1/ask", jpeg_with_planted_content(), data={"question": TOKEN * 100})
        post("not an image", "/v1/identify", f"not an image {TOKEN}".encode())
        post("bomb header", "/v1/identify", png_declaring(9470, 9470))
        post("webp header", "/v1/identify", webp_declaring(16000, 16000))
        response = client.post(
            "/v1/identify",
            content=f"--b\r\nX{TOKEN}@: y\r\n\r\nz".encode(),
            headers={**headers, "Content-Type": "multipart/form-data; boundary=b"},
        )
        statuses["malformed body"] = response.status_code

        post("text bomb", "/v1/identify", png_with_expanding_text())
        real_answer = world.pipeline.answer

        def warning_answer(*args: Any, **kwargs: Any) -> Any:
            # A library warning raised while a request is processed, quoting a value of the request.
            warnings.warn(f"invalid value {TOKEN} encountered", RuntimeWarning, stacklevel=1)
            warnings.warn(
                f"user warning {TOKEN} at C:\\Users\\{SECRET_USER}\\x.py", UserWarning, stacklevel=1
            )
            return real_answer(*args, **kwargs)

        world.pipeline.answer = warning_answer  # type: ignore[method-assign]
        post("warning", "/v1/identify", jpeg_with_planted_content())

        def broken(*_args: object, **_kwargs: object) -> object:
            raise RuntimeError(f"{TOKEN} at C:\\Users\\{SECRET_USER}\\photos and /home/{SECRET_USER}/x")

        world.pipeline.answer = broken  # type: ignore[method-assign,assignment]
        post("fault", "/v1/ask", jpeg_with_planted_content(), data={"question": TOKEN})

    def unavailable() -> SlicePipeline:
        raise PipelineUnavailableError("missing slice artifacts:\n" + "\n".join(UNAVAILABLE_PATHS))

    with TestClient(create_app(unavailable, Settings(_env_file=None))) as client:
        statuses["unavailable"] = client.get("/v1/landmarks", headers=headers).status_code
    print(json.dumps(statuses))  # noqa: T201 - the result goes to the calling test


if __name__ == "__main__":
    main()
