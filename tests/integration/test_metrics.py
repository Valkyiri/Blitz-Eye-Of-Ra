"""Operational metrics (Milestone 11, D-038): ``GET /v1/metrics`` counts requests, errors, the outcome and
duration of each processing stage and the current load; every key is the service's own value, the number of
keys does not grow with what clients send, nothing a client sent appears, and only a loopback client reads
them. SYNTHETIC service and images."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import api_errors
from eye_of_ra.interfaces.api import create_app
from eye_of_ra.interfaces.metrics import BUCKET_BOUNDS, ServiceMetrics
from tests import fakes
from tests.api_world import ApiWorld, build_world, image_part

pytestmark = pytest.mark.integration
SPHINX = "lm_great_sphinx"
LOCAL = ("127.0.0.1", 50123)


def _local(world: ApiWorld) -> TestClient:
    return TestClient(world.client.app, client=LOCAL)


def test_requests_errors_stages_and_load_are_counted(tmp_path: Path, registry: LandmarkRegistry) -> None:
    world = build_world(tmp_path, registry)
    client = _local(world)
    image = fakes.landmark_jpeg(SPHINX, 3)
    assert client.post("/v1/identify", files=image_part(image)).status_code == 200
    assert (
        client.post("/v1/ask", files=image_part(image), data={"question": "When was it built?"}).status_code
        == 200
    )
    assert client.post("/v1/identify", files=image_part(b"not an image")).status_code == 400
    buffer = io.BytesIO()
    Image.new("I;16", (8, 8), 30_000).save(buffer, format="PNG")
    assert client.post("/v1/identify", files=image_part(buffer.getvalue())).status_code == 415
    assert client.get("/v1/nothing").status_code == 404
    world.client.app.state.admission.work_seconds = 0.05  # type: ignore[attr-defined]
    real = world.pipeline.answer

    def slow(*args: Any, **kwargs: Any) -> Any:
        time.sleep(0.3)
        return real(*args, **kwargs)

    world.pipeline.answer = slow  # type: ignore[method-assign]
    assert (
        client.post("/v1/identify", files=image_part(image)).json()["code"] == api_errors.PROCESSING_TIMEOUT
    )
    time.sleep(0.4)  # the computation that timed out ends
    body = client.get("/v1/metrics").json()
    assert body["requests"]["/v1/identify"] == {"200": 1, "400": 1, "415": 1, "503": 1}
    assert body["requests"]["/v1/ask"] == {"200": 1} and body["requests"]["-"] == {"404": 1}
    assert body["errors"] == {
        api_errors.INVALID_IMAGE: 1,
        api_errors.NOT_FOUND: 1,
        api_errors.PROCESSING_TIMEOUT: 1,
        api_errors.UNSUPPORTED_PIXEL_FORMAT: 1,
    }
    assert body["processing"]["decode"] == {
        "refused:undecodable": 1,
        "refused:unsupported_pixel_format": 1,
        "succeeded": 3,
    }
    assert body["processing"]["recognise"] == {"processing_timeout": 1, "succeeded": 2}
    durations = body["durations"]["recognise"]
    assert (
        durations["count"] == 2 and sum(durations["buckets"].values()) == 2 and durations["max_seconds"] < 5
    )
    assert list(durations["buckets"]) == [f"le_{bound:g}" for bound in BUCKET_BOUNDS] + ["above"]
    assert body["load"] == {"admitted": 0, "processing": 0, "capacity": 6, "processing_limit": 2}
    assert body["uptime_seconds"] > 0


def test_the_keys_do_not_grow_with_what_clients_send(tmp_path: Path, registry: LandmarkRegistry) -> None:
    world = build_world(tmp_path, registry)
    client = _local(world)
    for number in range(300):
        client.get(f"/v1/secret7f3-{number}?token=secret7f3", headers={"Cookie": "session=secret7f3"})
        client.request("XSECRET7F3", "/v1/health")
    client.post(
        "/v1/identify?q=secret7f3",
        files=image_part(fakes.landmark_jpeg(SPHINX, 3), name="secret7f3.jpg"),
        headers={"X-Planted": "secret7f3", "User-Agent": "secret7f3"},
    )
    body = client.get("/v1/metrics").json()
    assert set(body["requests"]) == {"-", "/v1/health", "/v1/identify"}
    assert body["requests"]["-"] == {"404": 300} and body["requests"]["/v1/health"] == {"405": 300}
    assert set(body["errors"]) == {api_errors.NOT_FOUND, api_errors.METHOD_NOT_ALLOWED}
    assert "secret7f3" not in json.dumps(body).lower()


def test_only_a_client_on_this_machine_reads_the_metrics(tmp_path: Path, registry: LandmarkRegistry) -> None:
    world = build_world(tmp_path, registry)
    for address in ("192.168.1.10", "10.0.0.2", "testclient"):
        response = TestClient(world.client.app, client=(address, 4000)).get("/v1/metrics")
        assert response.status_code == 404 and response.json()["code"] == api_errors.NOT_FOUND
    assert TestClient(world.client.app, client=("::1", 4000)).get("/v1/metrics").status_code == 200
    assert _local(world).get("/v1/metrics").status_code == 200


def test_a_stage_must_be_known_and_durations_fall_in_fixed_buckets() -> None:
    metrics = ServiceMetrics()
    with pytest.raises(ValueError, match="unknown stage"):
        metrics.record_stage("secret7f3", "succeeded", 0.1)
    for seconds in (0.01, 0.2, 3.0, 120.0):
        metrics.record_stage("decode", "succeeded", seconds)
    metrics.record_stage("decode", "failed", 9.0)  # a failure counts, its duration does not
    summary = metrics.snapshot({})["durations"]["decode"]
    assert summary["count"] == 4 and summary["max_seconds"] == 120.0
    assert summary["buckets"]["le_0.05"] == 1 and summary["buckets"]["le_0.25"] == 1
    assert summary["buckets"]["le_5"] == 1 and summary["buckets"]["above"] == 1


def test_refusals_before_routing_count_under_the_route_their_path_names(
    tmp_path: Path, registry: LandmarkRegistry
) -> None:
    """The admission and the host guard answer before the router runs; such a refusal of an upload still
    counts under ``/v1/identify``, never under ``-`` (closeout review)."""
    world = build_world(tmp_path, registry)
    client = _local(world)
    admission = world.client.app.state.admission  # type: ignore[attr-defined]
    image = fakes.landmark_jpeg(SPHINX, 3)
    taken = [admission.try_admit() for _ in range(admission.capacity)]
    try:
        refused = client.post("/v1/identify", files=image_part(image))
    finally:
        for _ in taken:
            admission.leave()
    assert all(taken) and refused.json()["code"] == api_errors.OVERLOADED
    guarded = TestClient(
        create_app(lambda: world.pipeline, world.settings, allowed_hosts=("127.0.0.1",)),
        base_url="http://rebound.example",
        client=LOCAL,
    )
    assert guarded.post("/v1/identify", files=image_part(image)).json()["code"] == api_errors.INVALID_HOST
    body = client.get("/v1/metrics").json()
    assert body["requests"] == {"/v1/identify": {"503": 1}}
    assert body["errors"] == {api_errors.OVERLOADED: 1} and body["processing"]["decode"] == {}
    guarded_body = TestClient(guarded.app, base_url="http://127.0.0.1:8123", client=LOCAL).get("/v1/metrics")
    assert guarded_body.json()["requests"] == {"/v1/identify": {"400": 1}}


def test_a_failure_of_the_model_is_counted_as_failed_without_a_duration(
    tmp_path: Path, registry: LandmarkRegistry
) -> None:
    world = build_world(tmp_path, registry, raise_server_exceptions=False)
    client = _local(world)

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("secret7f3 model failure")

    world.pipeline.answer = broken  # type: ignore[method-assign]
    response = client.post("/v1/identify", files=image_part(fakes.landmark_jpeg(SPHINX, 3)))
    assert response.status_code == 500 and response.json()["code"] == api_errors.INTERNAL_ERROR
    body = client.get("/v1/metrics").json()
    assert body["processing"]["recognise"] == {"failed": 1} and body["durations"]["recognise"]["count"] == 0
    assert body["requests"]["/v1/identify"] == {"500": 1} and "secret7f3" not in json.dumps(body)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/v1/identify", "/v1/identify"),
        ("/v1/ask", "/v1/ask"),
        ("/v1/landmarks/lm_x", "-"),
        ("/v1/secret", "-"),
    ],
)
def test_a_request_without_a_matched_route_is_named_only_by_a_declared_template(
    tmp_path: Path, registry: LandmarkRegistry, path: str, expected: str
) -> None:
    world = build_world(tmp_path, registry)
    scope = {"type": "http", "path": path, "app": world.client.app}
    assert api_errors.declared_route(scope) == expected
