"""The deployment profiles on the composed service (tourism product T7, D-046 Proposed): production behind a
TLS proxy on the same host (HSTS, the one public host name, operator routes kept from the proxy's forwarded
requests), staging as a loopback-only simulation, readiness, ``serve`` and ``check-config``. SYNTHETIC
pipeline, stores and host names; nothing listens on a socket (``uvicorn.run`` is recorded, not run)."""

from __future__ import annotations

import json
import logging
import logging.config
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient

from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import api_errors, cli_slice, composition, service_logging
from eye_of_ra.interfaces.api import LOOPBACK_NAMES, create_app
from eye_of_ra.interfaces.cli import main
from eye_of_ra.interfaces.composition import PipelineUnavailableError, UnsupportedConfigurationError
from tests import fakes
from tests.api_world import ApiWorld, build_world, image_part
from tests.portal_world import build_portal_world

pytestmark = pytest.mark.integration

PUBLIC = "guide.example.org"
LOCAL = ("127.0.0.1", 50123)
HSTS = "max-age=31536000"


def _settings(world: ApiWorld, **changes: object) -> Settings:
    values: dict[str, object] = {"max_image_bytes": 400_000, "image_store_dir": world.store.root}
    values.update(changes)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


@pytest.fixture
def world(tmp_path: Path, registry: LandmarkRegistry) -> ApiWorld:
    return build_world(tmp_path, registry)


@pytest.fixture
def production(world: ApiWorld, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    settings = _settings(world, environment="production", public_host=PUBLIC)
    return create_app(lambda: world.pipeline, settings, allowed_hosts=LOOPBACK_NAMES | {PUBLIC})


def test_strict_profiles_are_never_built_without_their_host_guard(
    world: ApiWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    staging = _settings(world, environment="staging")
    production = _settings(world, environment="production", public_host=PUBLIC)
    for settings, wrong in (
        (staging, None),
        (staging, LOOPBACK_NAMES | {PUBLIC}),
        (production, None),
        (production, LOOPBACK_NAMES),
        (production, {PUBLIC}),
        (production, LOOPBACK_NAMES | {PUBLIC, "evil.example"}),
    ):
        with pytest.raises(UnsupportedConfigurationError, match="allowed_hosts"):
            create_app(lambda: world.pipeline, settings, allowed_hosts=wrong)
    create_app(lambda: world.pipeline, staging, allowed_hosts=LOOPBACK_NAMES)


def test_production_answers_its_public_host_through_the_proxy_with_hsts(production: Any) -> None:
    proxied = TestClient(production, base_url=f"https://{PUBLIC}", client=LOCAL)
    health = proxied.get("/v1/health")
    assert health.status_code == 200 and health.headers["strict-transport-security"] == HSTS
    assert proxied.get("/").headers["strict-transport-security"] == HSTS  # pages too
    refused = TestClient(production, base_url="https://evil.example", client=LOCAL).get("/v1/health")
    assert refused.status_code == 400 and refused.json()["code"] == api_errors.INVALID_HOST
    assert refused.headers["strict-transport-security"] == HSTS  # errors too
    # an upload from the public page is the service's own origin, not a cross-site request
    image = image_part(fakes.landmark_jpeg("lm_great_sphinx", 3))
    same = proxied.post("/v1/identify", files=image, headers={"Origin": f"https://{PUBLIC}"})
    assert same.status_code == 200, same.text
    other = proxied.post("/v1/identify", files=image, headers={"Origin": "https://evil.example"})
    assert other.status_code == 403 and other.json()["code"] == api_errors.CROSS_SITE_REQUEST


def test_development_sends_no_hsts(world: ApiWorld) -> None:
    assert "strict-transport-security" not in world.client.get("/v1/health").headers


def test_the_proxys_forwarded_requests_never_reach_the_operator_routes(production: Any) -> None:
    """The proxy runs on this machine, so its forwarded requests come from a loopback client; they carry the
    public host name and are refused. The operator on this machine, addressing a loopback name, is not."""
    for route in ("/v1/metrics", "/v1/ready"):
        proxied = TestClient(production, base_url=f"https://{PUBLIC}", client=LOCAL).get(route)
        assert proxied.status_code == 404 and proxied.json()["code"] == api_errors.NOT_FOUND, route
        remote = TestClient(production, base_url="http://127.0.0.1:8000", client=("192.0.2.7", 4000))
        assert remote.get(route).status_code == 404, route
        for host in ("127.0.0.1:8000", "localhost:8000", "[::1]:8000"):
            operator = TestClient(production, base_url=f"http://{host}", client=LOCAL).get(route)
            assert operator.status_code == 200, (route, host, operator.text)


def test_two_host_headers_never_reach_the_operator_routes(
    world: ApiWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T7 review F1: a strict profile is always built with the host guard, which refuses two Host headers
    (400) before the operator check could read either; the operator check also accepts exactly one."""
    import asyncio  # noqa: PLC0415

    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    settings = _settings(world, environment="staging")
    app = create_app(lambda: world.pipeline, settings, allowed_hosts=LOOPBACK_NAMES)
    for route in ("/v1/metrics", "/v1/ready"):
        for hosts in ((b"127.0.0.1", PUBLIC.encode()), (PUBLIC.encode(), b"127.0.0.1")):
            sent: list[dict[str, Any]] = []

            async def receive() -> dict[str, Any]:
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message: Any, box: list[dict[str, Any]] = sent) -> None:
                box.append(message)

            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": route,
                "raw_path": route.encode(),
                "query_string": b"",
                "root_path": "",
                "headers": [(b"host", hosts[0]), (b"host", hosts[1])],
                "client": LOCAL,
                "server": ("127.0.0.1", 8000),
                "state": {},
            }
            asyncio.run(app(scope, receive, send))
            start = next(message for message in sent if message["type"] == "http.response.start")
            assert start["status"] == 400, (route, hosts, start["status"])


def test_readiness_names_the_part_that_is_unavailable_and_never_why(
    world: ApiWorld, tmp_path: Path, registry: LandmarkRegistry
) -> None:
    local = TestClient(world.client.app, client=LOCAL)
    body = local.get("/v1/ready").json()
    assert body == {
        "status": "ready",
        "environment": "development",
        "pipeline": "ok",
        "portal": "off",
        "guest_guides": "off",
    }
    assert world.client.get("/v1/ready").status_code == 404  # not a client on this machine

    def missing() -> Any:
        raise PipelineUnavailableError("missing slice artifacts under C:/secret/place")

    broken = TestClient(create_app(missing, world.settings), client=LOCAL).get("/v1/ready")
    assert broken.status_code == 503 and broken.json()["code"] == api_errors.NOT_READY

    def failing() -> Any:  # T7 review F6: any failure of the pipeline is "not ready", not a 500
        raise RuntimeError("SYNTHETIC failure at C:/secret/place")

    other = TestClient(create_app(failing, world.settings), client=LOCAL).get("/v1/ready")
    assert other.status_code == 503 and other.json()["code"] == api_errors.NOT_READY
    assert "secret" not in other.text and "RuntimeError" not in other.text
    assert broken.json()["errors"] == [
        {"location": "pipeline", "message": "unavailable", "type": "readiness"}
    ]
    assert "secret" not in broken.text and "artifacts" not in broken.text

    portal = build_portal_world(tmp_path / "portal", registry)
    ready = TestClient(portal.api.client.app, client=LOCAL).get("/v1/ready").json()
    assert (ready["portal"], ready["guest_guides"]) == ("ok", "on")
    portal.store.path.write_bytes(b"not a database" * 64)  # the store breaks while the service runs
    down = TestClient(portal.api.client.app, client=LOCAL).get("/v1/ready")
    assert down.status_code == 503
    assert down.json()["errors"] == [{"location": "portal", "message": "unavailable", "type": "readiness"}]


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **options: calls.append({"app": app, **options}))
    monkeypatch.setattr(logging.config, "dictConfig", lambda config: None)
    monkeypatch.setattr(service_logging, "capture_warnings", lambda: None)
    return calls


def test_serve_in_production_listens_on_loopback_and_answers_the_public_host(
    world: ApiWorld,
    monkeypatch: pytest.MonkeyPatch,
    served: list[dict[str, Any]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    for name, value in (
        ("EYE_OF_RA_ENVIRONMENT", "production"),
        ("EYE_OF_RA_PUBLIC_HOST", PUBLIC),
        ("HF_HUB_OFFLINE", "1"),
    ):
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(composition, "cached_pipeline", lambda _settings: world.pipeline)
    with caplog.at_level(logging.INFO, logger="eye_of_ra.service"):
        assert main(["serve", "--port", "8000"]) == cli_slice.EXIT_OK
    assert served[0]["host"] == "127.0.0.1"
    proxied = TestClient(served[0]["app"], base_url=f"https://{PUBLIC}", client=LOCAL)
    assert proxied.get("/v1/landmarks").json()["count"] == 4
    assert proxied.get("/v1/landmarks").headers["strict-transport-security"] == HSTS
    started = [record.getMessage() for record in caplog.records if record.name == "eye_of_ra.service"]
    assert started == [
        "service starting: environment production, portal off, guest guides off, public host set"
    ]
    # the public host is never a name to listen on
    assert main(["serve", "--host", PUBLIC]) == cli_slice.EXIT_USAGE


def test_serve_and_every_command_refuse_production_with_the_development_identity(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    served: list[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    secret = "SYNTHETIC-production-must-refuse-this-secret!!"  # noqa: S105 - synthetic
    for name, value in (
        ("EYE_OF_RA_ENVIRONMENT", "production"),
        ("EYE_OF_RA_PUBLIC_HOST", PUBLIC),
        ("HF_HUB_OFFLINE", "1"),
        ("EYE_OF_RA_PORTAL_IDENTITY", "fake"),
        ("EYE_OF_RA_PORTAL_DEV_SECRET", secret),
        ("EYE_OF_RA_PORTAL_STORE_PATH", str(tmp_path / "portal.sqlite3")),
    ):
        monkeypatch.setenv(name, value)

    def loading(_settings: Settings) -> Any:
        raise AssertionError("nothing is loaded for a refused configuration")

    monkeypatch.setattr(composition, "cached_pipeline", loading)
    for command in (["serve"], ["check-config"], ["portal-dev-token", "--user", "usr_0123456789abcdef"]):
        assert main(command) == 2, command
        err = capsys.readouterr().err
        assert "portal_identity" in err and secret not in err and str(tmp_path) not in err, command
    assert served == []


def test_check_config_states_the_profile_without_a_secret_or_a_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    secret = "SYNTHETIC-development-secret-of-32-bytes!!"  # noqa: S105 - synthetic
    monkeypatch.setenv("EYE_OF_RA_PORTAL_IDENTITY", "fake")
    monkeypatch.setenv("EYE_OF_RA_PORTAL_DEV_SECRET", secret)
    monkeypatch.setenv("EYE_OF_RA_PORTAL_STORE_PATH", str(tmp_path / "portal.sqlite3"))
    assert main(["check-config", "--json"]) == 0
    out = capsys.readouterr().out
    facts = json.loads(out)
    assert facts["environment"] == "development" and facts["portal"] == "fake"
    assert (
        facts["guest_guides"] == "on" and facts["portal_store"] == "set" and facts["uploads_stored"] is False
    )
    assert secret not in out and str(tmp_path) not in out
    monkeypatch.delenv("EYE_OF_RA_PORTAL_IDENTITY")
    monkeypatch.delenv("EYE_OF_RA_PORTAL_DEV_SECRET")
    monkeypatch.delenv("EYE_OF_RA_PORTAL_STORE_PATH")
    monkeypatch.setenv("EYE_OF_RA_ENVIRONMENT", "staging")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    assert main(["check-config"]) == 0
    text = capsys.readouterr().out
    assert "environment: staging" in text and "strict rules: yes" in text and "public host: none" in text
