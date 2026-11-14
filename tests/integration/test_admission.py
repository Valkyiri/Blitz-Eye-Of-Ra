"""Admission of uploads and failure injection (Milestone 11, D-038): a bounded number of uploads inside the
service, refused at once beyond it, deadlines for the body, the wait and the processing, exact accounting
whatever the outcome, and a service that stays usable after every failure. SYNTHETIC service and images.
"""

from __future__ import annotations

import asyncio
import gc
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from starlette.types import Message, Receive, Scope, Send

from eye_of_ra.adapters.image_store import PillowDecoder
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import api_errors
from eye_of_ra.interfaces.admission import (
    RETRY_AFTER_SECONDS,
    AdmissionMiddleware,
    UploadAdmission,
)
from eye_of_ra.interfaces.api_errors import ApiError
from tests import fakes
from tests.api_world import ApiWorld, build_world, image_part

pytestmark = pytest.mark.integration
SPHINX = "lm_great_sphinx"


def _admission(
    *, processing: int = 1, waiting: int = 2, work: float = 10.0, wait: float = 10.0
) -> UploadAdmission:
    return UploadAdmission(
        processing=processing, waiting=waiting, wait_seconds=wait, work_seconds=work, body_seconds=5.0
    )


def _slow(world: ApiWorld, seconds: float) -> None:
    real = world.pipeline.answer

    def slow_answer(*args: Any, **kwargs: Any) -> Any:
        time.sleep(seconds)
        return real(*args, **kwargs)

    world.pipeline.answer = slow_answer  # type: ignore[method-assign]


def _admission_of(world: ApiWorld) -> UploadAdmission:
    admission = world.client.app.state.admission  # type: ignore[attr-defined]
    assert isinstance(admission, UploadAdmission)
    return admission


def _is_overloaded(response: Any) -> bool:
    body = response.json()
    return bool(
        response.status_code == 503
        and body["code"] == api_errors.OVERLOADED
        and body["detail"] == api_errors.OVERLOADED_DETAIL
        and response.headers["retry-after"] == str(RETRY_AFTER_SECONDS)
        and body["request_id"] == response.headers["x-request-id"]
    )


# ----- admission -------------------------------------------------------------------------------------------


def test_an_upload_beyond_the_capacity_is_refused_before_its_body_is_read() -> None:
    admission = _admission(processing=1, waiting=2)
    inside = 0
    release = asyncio.Event()

    async def application(scope: Scope, receive: Receive, send: Send) -> None:
        nonlocal inside
        if scope["method"] == "POST":  # the uploads stay inside until released; other requests answer at once
            inside += 1
            await release.wait()
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    middleware = AdmissionMiddleware(application, admission)
    reads = 0

    async def receive() -> Message:
        nonlocal reads
        reads += 1
        return {"type": "http.request", "body": b"", "more_body": False}

    async def run() -> list[list[Message]]:
        answers: list[list[Message]] = [[] for _ in range(5)]

        def collector(index: int) -> Send:
            async def send(message: Message) -> None:
                answers[index].append(message)

            return send

        def scope(path: str = "/v1/identify", method: str = "POST") -> Scope:
            return {"type": "http", "method": method, "path": path, "headers": [], "state": {}}

        held = [asyncio.create_task(middleware(scope(), receive, collector(i))) for i in range(3)]
        await asyncio.sleep(0.05)
        assert inside == 3 and admission.admitted == 3  # the capacity: one processing, two waiting
        await middleware(scope(), receive, collector(3))  # one more upload: answered at once
        assert inside == 3 and reads == 0  # not passed on, and nothing of any body was read here
        await middleware(scope("/v1/limits", "GET"), receive, collector(4))  # other requests are not counted
        release.set()
        await asyncio.gather(*held)
        return answers

    answers = asyncio.run(run())
    start = answers[3][0]
    headers = {bytes(name).decode(): bytes(value).decode() for name, value in start["headers"]}
    assert start["status"] == 503 and headers["retry-after"] == str(RETRY_AFTER_SECONDS)
    body = json.loads(answers[3][1]["body"])
    assert body["code"] == api_errors.OVERLOADED and body["request_id"] == headers["x-request-id"]
    assert [answer[0]["status"] for answer in answers[:3]] == [204, 204, 204]
    assert admission.admitted == 0


def test_a_burst_of_uploads_gets_the_capacity_and_the_rest_are_told_to_retry(
    tmp_path: Path, registry: LandmarkRegistry
) -> None:
    world = build_world(tmp_path, registry, max_concurrent_inference=1, max_waiting_uploads=2)
    _slow(world, 0.4)
    image = fakes.landmark_jpeg(SPHINX, 3)
    outcomes: list[tuple[int, float, Any]] = []
    lock = threading.Lock()
    with world.client as client:  # one event loop, as under the web server

        def send() -> None:
            started = time.perf_counter()
            response = client.post("/v1/identify", files=image_part(image))
            with lock:
                outcomes.append((response.status_code, time.perf_counter() - started, response))

        threads = [threading.Thread(target=send) for _ in range(10)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        admission = _admission_of(world)
        assert admission.admitted == 0 and admission.busy == 0  # every ticket and slot given back
        assert client.post("/v1/identify", files=image_part(image)).status_code == 200  # usable again
    statuses = sorted(status for status, _elapsed, _response in outcomes)
    assert statuses.count(200) >= 3 and set(statuses) <= {200, 503} and len(statuses) == 10
    refused = [(elapsed, response) for status, elapsed, response in outcomes if status == 503]
    assert refused and all(_is_overloaded(response) for _elapsed, response in refused)
    assert max(elapsed for elapsed, _response in refused) < 0.4  # at once, not after waiting a turn


def test_an_upload_that_waits_too_long_for_its_turn_is_told_to_retry(
    tmp_path: Path, registry: LandmarkRegistry
) -> None:
    world = build_world(
        tmp_path, registry, max_concurrent_inference=1, max_waiting_uploads=2, upload_wait_seconds=1.0
    )
    _slow(world, 1.8)
    image = fakes.landmark_jpeg(SPHINX, 3)
    responses: list[Any] = []
    with world.client as client:

        def send() -> None:
            responses.append(client.post("/v1/identify", files=image_part(image)))

        first = threading.Thread(target=send)
        first.start()
        time.sleep(0.2)
        started = time.perf_counter()
        send()
        waited = time.perf_counter() - started
        first.join(timeout=30)
        assert _admission_of(world).busy == 0
    assert sorted(response.status_code for response in responses) == [200, 503]
    assert _is_overloaded(next(response for response in responses if response.status_code == 503))
    assert 0.9 < waited < 1.7  # refused when the wait passed, not when the first upload ended


def test_processing_that_runs_too_long_is_answered_and_its_slot_kept_until_it_ends(
    tmp_path: Path, registry: LandmarkRegistry
) -> None:
    world = build_world(tmp_path, registry, max_concurrent_inference=1)
    _slow(world, 0.8)
    image = fakes.landmark_jpeg(SPHINX, 3)
    with world.client as client:
        admission = _admission_of(world)
        admission.work_seconds = 0.2  # the setting's floor is 5 s: shortened for the test only
        response = client.post("/v1/identify", files=image_part(image))
        body = response.json()
        assert response.status_code == 503 and body["code"] == api_errors.PROCESSING_TIMEOUT
        assert response.headers["retry-after"] == str(RETRY_AFTER_SECONDS)
        assert body["detail"] == api_errors.PROCESSING_TIMEOUT_DETAIL
        assert admission.busy == 1  # the computation still runs: its slot is not given to anyone
        deadline = time.monotonic() + 5
        while admission.busy and time.monotonic() < deadline:
            time.sleep(0.02)
        assert admission.busy == 0 and admission.admitted == 0
        admission.work_seconds = 10.0
        assert client.post("/v1/identify", files=image_part(image)).status_code == 200


def test_a_body_that_arrives_too_slowly_is_answered_408(tmp_path: Path, registry: LandmarkRegistry) -> None:
    world = build_world(tmp_path, registry)
    app = world.client.app
    _admission_of(world).body_seconds = 0.3
    boundary = "b0undary"
    head = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="a.jpg"\r\n'
        "Content-Type: image/jpeg\r\n\r\n"
    ).encode()
    sent: list[Message] = []

    async def run() -> None:
        chunks = [head, b"\xff\xd8\xff"]

        async def receive() -> Message:
            if chunks:
                return {"type": "http.request", "body": chunks.pop(0), "more_body": True}
            await asyncio.sleep(5)  # the rest of the body never comes in time
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: Message) -> None:
            sent.append(message)

        scope: Scope = {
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
                (b"content-type", f"multipart/form-data; boundary={boundary}".encode()),
            ],
            "client": ("127.0.0.1", 5000),
            "server": ("testserver", 80),
        }
        started = time.perf_counter()
        await app(scope, receive, send)
        assert time.perf_counter() - started < 3

    asyncio.run(run())
    assert sent[0]["status"] == 408
    body = json.loads(b"".join(message.get("body", b"") for message in sent[1:]))
    assert body["code"] == api_errors.REQUEST_TIMEOUT and body["detail"] == api_errors.REQUEST_TIMEOUT_DETAIL
    assert _admission_of(world).admitted == 0


# ----- cancellation and accounting ----------------------------------------------------------------------


def test_repeated_cancellation_cannot_take_more_threads_than_the_processing_bound(
    caplog: pytest.LogCaptureFixture,
) -> None:
    admission = _admission(processing=2, waiting=30)
    lock = threading.Lock()
    running = 0
    peak = 0

    def work(fail: bool) -> None:
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        try:
            time.sleep(0.05)
            if fail:
                raise RuntimeError("worker failure with secret7f3")
        finally:
            with lock:
                running -= 1

    async def request(fail: bool) -> None:
        async with admission.slot() as lease:
            await lease.run(work, fail)

    async def run() -> None:
        for wave in range(10):
            tasks = [asyncio.create_task(request(fail=(wave + i) % 2 == 0)) for i in range(4)]
            await asyncio.sleep(0.01)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        while admission.busy:
            await asyncio.sleep(0.01)

    with caplog.at_level(logging.DEBUG):
        asyncio.run(run())
        gc.collect()
    assert peak <= 2 and running == 0 and admission.busy == 0
    assert "secret7f3" not in caplog.text and "never retrieved" not in caplog.text


def test_failures_leave_the_service_usable_and_the_accounting_exact(
    tmp_path: Path, registry: LandmarkRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = build_world(tmp_path, registry, raise_server_exceptions=False)
    image = fakes.landmark_jpeg(SPHINX, 3)
    real_decode = PillowDecoder.decode
    real_answer = world.pipeline.answer
    with world.client as client:
        admission = _admission_of(world)

        def decoder_failure(self: PillowDecoder, data: bytes) -> Any:
            raise RuntimeError("decoder failure")

        monkeypatch.setattr(PillowDecoder, "decode", decoder_failure)
        assert (
            client.post("/v1/identify", files=image_part(image)).json()["code"] == api_errors.INTERNAL_ERROR
        )
        monkeypatch.setattr(PillowDecoder, "decode", real_decode)

        def model_failure(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("model failure")

        world.pipeline.answer = model_failure  # type: ignore[method-assign]
        response = client.post("/v1/ask", files=image_part(image), data={"question": "When was it built?"})
        assert response.status_code == 500 and response.json()["code"] == api_errors.INTERNAL_ERROR
        world.pipeline.answer = real_answer  # type: ignore[method-assign]
        too_long = client.post("/v1/ask", files=image_part(image), data={"question": "x" * 5000})
        assert too_long.status_code == 422 and too_long.json()["code"] == api_errors.INVALID_QUESTION
        assert client.post("/v1/identify", files=image_part(b"not an image")).status_code == 400
        assert admission.admitted == 0 and admission.busy == 0
        assert client.post("/v1/identify", files=image_part(image)).status_code == 200


def test_a_lease_refuses_a_second_computation_while_one_runs() -> None:
    admission = _admission()

    async def run() -> None:
        async with admission.slot() as lease:
            first = asyncio.ensure_future(lease.run(time.sleep, 0.1))
            await asyncio.sleep(0.01)
            with pytest.raises(RuntimeError, match="one computation at a time"):
                await lease.run(time.sleep, 0.1)
            await first

    asyncio.run(run())
    assert admission.busy == 0


def test_the_bounds_must_be_meaningful() -> None:
    for options in ({"processing": 0}, {"waiting": -1}, {"wait": 0.0}, {"work": -1.0}):
        with pytest.raises(ValueError, match="processing must be at least 1"):
            _admission(**options)
    assert isinstance(ApiError(503, api_errors.OVERLOADED, "x", retry_after=3).retry_after, int)


# ----- the request log line --------------------------------------------------------------------------------


def test_one_line_per_request_names_the_route_status_code_and_decision_only(
    tmp_path: Path, registry: LandmarkRegistry, caplog: pytest.LogCaptureFixture
) -> None:
    world = build_world(tmp_path, registry)
    image = fakes.landmark_jpeg(SPHINX, 3)
    with caplog.at_level(logging.INFO, logger="eye_of_ra.requests"):
        world.client.post("/v1/identify?token=secret7f3", files=image_part(image, name="secret7f3.jpg"))
        world.client.get("/v1/nothing/secret7f3")
        world.client.get("/v1/evidence/images/img_0000000000000000")
        world.client.request("XSECRET7F3-token", "/v1/health")  # any token may be sent as a method
    lines = [record for record in caplog.records if record.name == "eye_of_ra.requests"]
    assert [(r.method, r.route, r.status, r.code) for r in lines] == [  # type: ignore[attr-defined]
        ("POST", "/v1/identify", 200, None),
        ("GET", "-", 404, api_errors.NOT_FOUND),
        ("GET", "/v1/evidence/images/{image_id}", 404, api_errors.EVIDENCE_IMAGE_NOT_FOUND),
        ("other", "/v1/health", 405, api_errors.METHOD_NOT_ALLOWED),
    ]
    assert lines[0].decision == "identified"  # type: ignore[attr-defined]
    assert all(isinstance(record.duration_ms, float) for record in lines)  # type: ignore[attr-defined]
    assert "secret7f3" not in caplog.text.lower()


# ----- memory under a burst (operating-system peak, fresh process) -----------------------------------------

BURST_PROBE = Path(__file__).resolve().parents[1] / "burst_probe.py"


def test_memory_stays_bounded_however_many_large_uploads_arrive_at_once(tmp_path: Path) -> None:
    """24 concurrent uploads of a 15 MB JPEG (tests/burst_probe.py): six are admitted and answered, the rest
    refused at once, and the peak memory of the process rises by about 0.2 GB. Measured at Milestone 11
    (reports/milestone_11_security_reliability.md): +195 MB; the code of Milestone 10, which admitted every
    upload, rose by +467 MB for 24 and +835 MB for 48."""
    import subprocess  # noqa: PLC0415
    import sys  # noqa: PLC0415

    image = tmp_path / "large.jpg"
    root = BURST_PROBE.parents[1]
    made = subprocess.run(
        [sys.executable, str(BURST_PROBE), "--make-image", str(image)],
        capture_output=True,
        timeout=180,
        check=False,
        cwd=root,
    )
    assert made.returncode == 0, made.stderr[-1500:]
    completed = subprocess.run(
        [sys.executable, str(BURST_PROBE), str(tmp_path / "world"), str(image), "24", "1"],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=root,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr[-1500:]
    measured = json.loads(completed.stdout.strip().splitlines()[-1])
    assert measured["admission"] is True and measured["body_mb"] > 14
    assert measured["statuses"] == {"200": 6, "503": 18}, measured
    assert measured["refused_max_s"] < 0.5, measured  # refused at once, before the body was read
    assert measured["peak_rise_mb"] < 320, measured
