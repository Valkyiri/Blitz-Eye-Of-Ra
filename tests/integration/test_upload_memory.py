"""Peak process memory of decoding an upload (Milestone 10 closeout, N1), measured by the operating system
in a fresh process for each image (``tests/memory_probe.py``), and the bound on concurrent decoding and
inference.

The bounds hold with a margin on the measurements of the closeout (Windows, peak working set: a 24-megapixel
JPEG 59 MB, PNG 165 MB, a 12-megapixel WebP 210 MB) and fail for the decoder as committed before it (231 MB
for JPEG and PNG, a refused WebP that still allocated about 400 MB). Images are SYNTHETIC.
"""

from __future__ import annotations

import io
import json
import logging
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

from eye_of_ra.adapters.image_store import PillowDecoder
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces.admission import UploadAdmission
from eye_of_ra.interfaces.api import create_app
from tests import fakes
from tests.api_world import build_world, image_part
from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.integration
PROBE = REPO_ROOT / "tests" / "memory_probe.py"


def _probe(path: Path) -> dict[str, Any]:
    completed = subprocess.run(
        [sys.executable, str(PROBE), str(path)],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
        cwd=REPO_ROOT,
    )
    assert completed.returncode == 0, completed.stderr[-1500:]
    return dict(json.loads(completed.stdout.strip().splitlines()[-1]))


@pytest.fixture(scope="module")
def large_images(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("large")
    picture = Image.linear_gradient("L").resize((6000, 4000)).convert("RGB")  # 24 megapixels
    files: dict[str, Path] = {}
    for name, image_format, options in (
        ("jpeg_24mp", "JPEG", {"quality": 85}),
        ("png_24mp", "PNG", {"compress_level": 9}),
    ):
        buffer = io.BytesIO()
        picture.save(buffer, format=image_format, **options)
        files[name] = folder / f"{name}.bin"
        files[name].write_bytes(buffer.getvalue())
    buffer = io.BytesIO()
    picture.resize((4000, 3000)).save(buffer, format="WEBP", quality=80, method=0)  # 12 megapixels
    files["webp_12mp"] = folder / "webp_12mp.bin"
    files["webp_12mp"].write_bytes(buffer.getvalue())
    # a 30-byte WebP that declares a 16000 x 16000 canvas
    chunk = bytes(4) + (15999).to_bytes(3, "little") + (15999).to_bytes(3, "little")
    body = b"WEBP" + b"VP8X" + len(chunk).to_bytes(4, "little") + chunk
    files["webp_declares_256mp"] = folder / "webp_declares_256mp.bin"
    files["webp_declares_256mp"].write_bytes(b"RIFF" + len(body).to_bytes(4, "little") + body)
    buffer = io.BytesIO()
    Image.linear_gradient("L").resize((7071, 7071)).save(buffer, format="PNG", compress_level=9)  # 50 MP
    files["png_50mp"] = folder / "png_50mp.bin"
    files["png_50mp"].write_bytes(buffer.getvalue())
    # Found by the second recheck: a 10 MB EXIF block with the orientation tag, which ImageOps.exif_transpose
    # decodes tag by tag to rewrite it (about 1 GB), and text chunks that expand a thousandfold.
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), (90, 120, 150)).save(buffer, format="PNG", exif=large_exif(5_000_000))
    files["png_exif_10mb_orientation_6"] = folder / "png_exif.bin"
    files["png_exif_10mb_orientation_6"].write_bytes(buffer.getvalue())
    files["png_itxt_63_chunks"] = folder / "png_itxt_63.bin"
    files["png_itxt_63_chunks"].write_bytes(_texts(63))
    files["png_itxt_7_chunks"] = folder / "png_itxt_7.bin"
    files["png_itxt_7_chunks"].write_bytes(_texts(7))
    return files


def large_exif(values: int) -> bytes:
    """A big-endian EXIF block: orientation 6 and one unknown SHORT tag holding ``values`` zeros."""
    entries = [
        (0x0112, 3, 1, (6 << 16).to_bytes(4, "big")),
        (0xC000, 3, values, (8 + 2 + 24 + 4).to_bytes(4, "big")),
    ]
    ifd = len(entries).to_bytes(2, "big")
    for tag, kind, count, value in entries:
        ifd += tag.to_bytes(2, "big") + kind.to_bytes(2, "big") + count.to_bytes(4, "big") + value
    return bytes.fromhex("4d4d002a") + (8).to_bytes(4, "big") + ifd + bytes(4) + bytes(2 * values)


def _texts(chunks: int) -> bytes:
    """A small PNG with compressed text chunks of a million characters each, one outside the BMP (so Python
    holds each at 4 bytes a character)."""
    info = PngImagePlugin.PngInfo()
    for number in range(chunks):
        info.add_itxt(f"note{number}", chr(0x1F4C1) + "a" * 999_999, zip=True)
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48)).save(buffer, format="PNG", pnginfo=info)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("name", "bound_mb", "expected"),
    [
        ("jpeg_24mp", 120, {"mime": "image/jpeg"}),
        ("png_24mp", 200, {"mime": "image/png"}),
        ("webp_12mp", 420, {"mime": "image/webp"}),
        ("webp_declares_256mp", 40, {"refused": "too_many_pixels"}),
        ("png_50mp", 40, {"refused": "too_many_pixels"}),
        ("png_exif_10mb_orientation_6", 120, {"mime": "image/png"}),
        ("png_itxt_63_chunks", 40, {"refused": "too_much_metadata"}),
        ("png_itxt_7_chunks", 120, {"mime": "image/png"}),
    ],
)
def test_the_peak_memory_of_a_decode_is_bounded(
    large_images: dict[str, Path], name: str, bound_mb: int, expected: dict[str, str]
) -> None:
    measured = _probe(large_images[name])
    for key, value in expected.items():
        assert measured.get(key) == value, measured
    if "mime" in expected:
        assert max(measured["width"], measured["height"]) <= 3072  # reduced before recognition
    if name == "png_exif_10mb_orientation_6":
        assert (measured["width"], measured["height"]) == (48, 64)  # turned upright from the one tag read
    assert measured["peak_rise_mb"] < bound_mb, measured
    assert measured["cpu_seconds"] < 10, measured  # the EXIF block once cost 11 s, a RATIONAL one 42 s


def test_at_most_the_configured_number_of_uploads_are_processed_at_once(
    tmp_path: Path, registry: LandmarkRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    # eight uploads, all admitted (two processing, six waiting): the bound on processing is what is tested
    world = build_world(tmp_path, registry, max_concurrent_inference=2, max_waiting_uploads=6)
    active = 0
    peak = 0
    held = 0  # decoded images that exist: one slot covers decoding and recognition, so at most two
    peak_held = 0
    lock = threading.Lock()
    real_answer = world.pipeline.answer
    real_decode = PillowDecoder.decode

    def counted_decode(self: PillowDecoder, data: bytes) -> Any:
        nonlocal held, peak_held
        decoded = real_decode(self, data)
        with lock:
            held += 1
            peak_held = max(peak_held, held)
        return decoded

    def slow_answer(*args: Any, **kwargs: Any) -> Any:
        nonlocal active, peak, held
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.15)
        try:
            return real_answer(*args, **kwargs)
        finally:
            with lock:
                active -= 1
                held -= 1

    monkeypatch.setattr(PillowDecoder, "decode", counted_decode)
    world.pipeline.answer = slow_answer  # type: ignore[method-assign]
    app = create_app(lambda: world.pipeline, world.settings)
    statuses: list[int] = []
    with TestClient(app) as client:  # one event loop for all requests, as under the web server

        def send(seed: int) -> None:
            response = client.post(
                "/v1/identify", files=image_part(fakes.landmark_jpeg("lm_great_sphinx", seed))
            )
            statuses.append(response.status_code)

        threads = [threading.Thread(target=send, args=(seed,)) for seed in range(8)]
        started = time.perf_counter()
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        elapsed = time.perf_counter() - started
        assert client.get("/v1/health").json() == {"status": "ok"}  # waiting uploads hold no worker thread
    assert statuses == [200] * 8
    assert peak == 2, f"{peak} uploads were processed at once"
    assert peak_held == 2, f"{peak_held} decoded images were held at once"
    assert elapsed >= 4 * 0.15  # eight uploads, two at a time


def test_a_cancelled_request_keeps_its_slot_until_its_thread_has_finished(
    tmp_path: Path, registry: LandmarkRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Found at the second recheck: a request cancelled while its image was decoded freed its slot at once,
    and a third decode started beside the two the bound allows (a running thread cannot be stopped)."""
    import asyncio  # noqa: PLC0415

    import httpx  # noqa: PLC0415

    world = build_world(tmp_path, registry, max_concurrent_inference=2, max_waiting_uploads=10)
    threads = 0
    peak = 0
    lock = threading.Lock()
    real_decode = PillowDecoder.decode

    def slow_decode(self: PillowDecoder, data: bytes) -> Any:
        nonlocal threads, peak
        with lock:
            threads += 1
            peak = max(peak, threads)
        try:
            time.sleep(0.05)
            return real_decode(self, data)
        finally:
            with lock:
                threads -= 1

    monkeypatch.setattr(PillowDecoder, "decode", slow_decode)
    app = create_app(lambda: world.pipeline, world.settings)

    async def run() -> tuple[list[Any], int]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            data = fakes.landmark_jpeg("lm_great_sphinx", 1)
            tasks = [
                asyncio.create_task(client.post("/v1/identify", files=image_part(data))) for _ in range(12)
            ]
            await asyncio.sleep(0.08)
            for task in tasks[::2]:
                task.cancel()
            outcomes = await asyncio.gather(*tasks, return_exceptions=True)
            after = await client.post("/v1/identify", files=image_part(data))
            return outcomes, after.status_code

    outcomes, after = asyncio.run(run())
    cancelled = [outcome for outcome in outcomes if isinstance(outcome, asyncio.CancelledError)]
    assert cancelled and len(cancelled) < len(outcomes) and after == 200
    assert peak == 2, f"{peak} decodes ran at once"


def test_a_request_cancelled_while_its_work_fails_is_cancelled(caplog: pytest.LogCaptureFixture) -> None:
    """Found by the verification of the corrections: the work's exception used to replace the cancellation;
    and by the final recheck: that exception, never retrieved, was logged with its message. Since Milestone 11
    the request is cancelled at once while its slot stays taken until the thread has finished."""
    import asyncio  # noqa: PLC0415
    import gc  # noqa: PLC0415

    admission = _admission(processing=1)
    finished: list[float] = []
    busy_while_running: list[int] = []

    def failing() -> None:
        time.sleep(0.2)
        busy_while_running.append(admission.busy)
        finished.append(time.perf_counter())
        raise ValueError("the work failed with secret7f3")

    async def request() -> None:
        async with admission.slot() as lease:
            await lease.run(failing)

    async def run() -> tuple[str, float, int]:
        task = asyncio.create_task(request())
        await asyncio.sleep(0.05)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            outcome = "cancelled"
        except ValueError:
            outcome = "failed"
        else:
            outcome = "returned"
        ended = time.perf_counter()
        busy_after_cancel = admission.busy
        while admission.busy:  # the slot comes back when the thread ends
            await asyncio.sleep(0.01)
        return outcome, ended, busy_after_cancel

    with caplog.at_level(logging.ERROR, logger="asyncio"):
        outcome, ended, busy_after_cancel = asyncio.run(run())
        gc.collect()  # asyncio reports an exception never retrieved when its task is collected
    assert outcome == "cancelled"
    assert finished and ended < finished[0]  # cancelled at once, not when the thread ended
    assert busy_after_cancel == 1 and busy_while_running == [1]  # the slot was kept for the thread
    assert admission.busy == 0 and admission.admitted == 0
    assert "secret7f3" not in caplog.text and "never retrieved" not in caplog.text


def test_the_bound_is_one_per_event_loop() -> None:
    import asyncio  # noqa: PLC0415

    admission = _admission(processing=1)
    seen: list[int] = []

    def work(value: int) -> int:
        seen.append(value)
        return value * 2

    async def one(value: int) -> int:
        async with admission.slot() as lease:
            return int(await lease.run(work, value))

    async def run_two() -> list[int]:
        return list(await asyncio.gather(one(1), one(2)))

    assert asyncio.run(run_two()) == [2, 4]
    assert asyncio.run(run_two()) == [2, 4]  # a second loop gets its own semaphore and works
    assert sorted(seen) == [1, 1, 2, 2] and admission.processing == 1 and admission.busy == 0


def _admission(*, processing: int = 2, waiting: int = 4) -> UploadAdmission:
    return UploadAdmission(
        processing=processing, waiting=waiting, wait_seconds=5.0, work_seconds=10.0, body_seconds=5.0
    )
