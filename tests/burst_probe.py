"""Peak process memory of the service under bursts of large uploads (Milestone 11, D-038), for
``tests/integration/test_admission.py`` and the benchmark of reports/milestone_11_security_reliability.md.

Run as a script in a fresh process: first ``python tests/burst_probe.py --make-image <image>`` (in its own
process, so that making the image does not set the peak measured here), then
``python tests/burst_probe.py <scratch folder> <image> <clients> <waves>``. It builds the SYNTHETIC service of
``tests/api_world.py`` (colour encoder, real image decoder) with the default image limits and sends ``waves``
bursts of ``clients`` concurrent uploads straight to the ASGI application: one copy of the request body
exists on the client side, sliced into 64 KiB messages, so the memory measured is the service's. It prints one
JSON object: the statuses, the latencies of answered and refused uploads, and how far the peak memory of the
process (peak working set on Windows, maximum resident set size elsewhere) rose above the level before the
first burst.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from PIL import Image

from tests.memory_probe import peak_resident_bytes

CHUNK = 64 * 1024
BOUNDARY = "burstprobeboundary"


def large_jpeg() -> bytes:
    """A 24-megapixel JPEG of noise, about 15 MB: valid, within every limit, costly to decode."""
    rng = np.random.default_rng(11)
    pixels = rng.integers(0, 256, size=(4000, 6000, 3), dtype=np.uint8)
    import io  # noqa: PLC0415

    buffer = io.BytesIO()
    Image.fromarray(pixels).save(buffer, format="JPEG", quality=80)
    return buffer.getvalue()


def multipart(image: bytes) -> bytes:
    head = (
        f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="image"; filename="burst.jpg"\r\n'
        "Content-Type: image/jpeg\r\n\r\n"
    ).encode()
    return head + image + f"\r\n--{BOUNDARY}--\r\n".encode()


async def upload(app: Any, body: bytes) -> tuple[int, float]:
    view = memoryview(body)
    offsets = list(range(0, len(body), CHUNK))
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        if offsets:
            start = offsets.pop(0)
            return {
                "type": "http.request",
                "body": bytes(view[start : start + CHUNK]),
                "more_body": bool(offsets),
            }
        await asyncio.sleep(3600)
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/identify",
        "raw_path": b"/v1/identify",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"testserver"),
            (b"content-type", f"multipart/form-data; boundary={BOUNDARY}".encode()),
            (b"content-length", str(len(body)).encode()),
        ],
        "client": ("127.0.0.1", 5000),
        "server": ("testserver", 80),
    }
    started = time.perf_counter()
    await app(scope, receive, send)
    return int(sent[0]["status"]), time.perf_counter() - started


def main() -> None:
    from eye_of_ra.adapters.registry_loader import load_registry  # noqa: PLC0415
    from eye_of_ra.config.settings import Settings  # noqa: PLC0415
    from tests.api_world import build_world  # noqa: PLC0415

    if sys.argv[1] == "--make-image":
        Path(sys.argv[2]).write_bytes(large_jpeg())
        return
    scratch, image, clients, waves = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    root = Path(__file__).resolve().parents[1]
    world = build_world(
        scratch, load_registry(root / "data" / "landmarks.json"), max_image_bytes=20 * 1024 * 1024
    )
    app = world.client.app
    body = multipart(image.read_bytes())
    admitted = "max_waiting_uploads" in Settings.model_fields  # Milestone 11 and later
    before = peak_resident_bytes()
    outcomes: list[tuple[int, float]] = []
    started = time.perf_counter()

    async def burst() -> None:
        outcomes.extend(await asyncio.gather(*(upload(app, body) for _ in range(clients))))

    for _wave in range(waves):
        asyncio.run(burst())
    elapsed = time.perf_counter() - started
    rise = max(0, peak_resident_bytes() - before)
    answered = sorted(seconds for status, seconds in outcomes if status == 200)
    refused = sorted(seconds for status, seconds in outcomes if status == 503)

    def percentile(values: list[float], share: float) -> float | None:
        return round(values[min(len(values) - 1, int(share * len(values)))], 3) if values else None

    print(  # noqa: T201 - the result goes to the calling test or benchmark
        json.dumps(
            {
                "admission": admitted,
                "body_mb": round(len(body) / 2**20, 1),
                "clients": clients,
                "waves": waves,
                "statuses": dict(Counter(status for status, _seconds in outcomes)),
                "answered_p50_s": percentile(answered, 0.5),
                "answered_p95_s": percentile(answered, 0.95),
                "refused_p50_s": percentile(refused, 0.5),
                "refused_max_s": round(refused[-1], 3) if refused else None,
                "elapsed_s": round(elapsed, 2),
                "peak_rise_mb": round(rise / 2**20, 1),
            }
        )
    )


if __name__ == "__main__":
    main()
