"""``eye-of-ra serve`` (Milestone 10): it loads the pipeline before it listens, refuses to start a service
that cannot recognise anything, and warns when it is asked to listen beyond the local machine. The pipeline
is SYNTHETIC and no socket is opened: ``uvicorn.run`` is replaced by a recorder.
"""

from __future__ import annotations

import logging
import logging.config
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient

from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import cli_slice, composition, service_logging
from eye_of_ra.interfaces.cli import main
from eye_of_ra.interfaces.composition import PipelineUnavailableError, catalogue_sources
from eye_of_ra.interfaces.http_protocol import HeaderDeadlineH11Protocol
from eye_of_ra.interfaces.service_logging import service_log_config
from tests import fakes
from tests.api_world import build_world, image_part

pytestmark = pytest.mark.integration


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Calls of ``uvicorn.run`` instead of a running server. The logging configuration ``serve`` applies is
    recorded instead of applied, so that it does not reach the logging of the other tests."""
    calls: list[dict[str, Any]] = []

    def record(app: Any, **options: Any) -> None:
        calls.append({"app": app, **options})

    def configure(config: dict[str, Any]) -> None:
        calls.append({"dict_config": config})

    monkeypatch.setattr(uvicorn, "run", record)
    monkeypatch.setattr(logging.config, "dictConfig", configure)
    monkeypatch.setattr(service_logging, "capture_warnings", lambda: calls.append({"capture_warnings": True}))
    return calls


def _runs(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [call for call in calls if "app" in call]


def test_serve_does_not_start_without_a_pipeline(
    monkeypatch: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    def unavailable(_settings: Settings) -> Any:
        raise PipelineUnavailableError("missing slice artifacts: gallery, calibration")

    monkeypatch.setattr(composition, "cached_pipeline", unavailable)
    assert main(["serve"]) == cli_slice.EXIT_FAILED
    captured = capsys.readouterr()
    assert _runs(served) == [], "a service that cannot recognise anything was started"
    assert "cannot be started (PipelineUnavailableError)" in captured.err
    assert "missing slice artifacts" in captured.err  # the operator sees the reason on the console
    assert cli_slice.SERVE_SETUP_HELP in captured.err and "README.md" in captured.err
    assert captured.out == ""


def test_serve_does_not_start_when_the_model_cannot_be_loaded(
    monkeypatch: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    def no_weights(_settings: Settings) -> Any:
        raise OSError("encoder weights are not in the local cache")

    monkeypatch.setattr(composition, "cached_pipeline", no_weights)
    assert main(["serve"]) == cli_slice.EXIT_FAILED
    assert _runs(served) == [] and "cannot be started (OSError)" in capsys.readouterr().err


def test_serve_loads_the_pipeline_first_and_serves_the_application(
    tmp_path: Path,
    registry: LandmarkRegistry,
    monkeypatch: pytest.MonkeyPatch,
    served: list[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    world = build_world(tmp_path, registry)
    loads: list[Settings] = []

    def loaded(settings: Settings) -> Any:
        loads.append(settings)
        return world.pipeline

    monkeypatch.setattr(composition, "cached_pipeline", loaded)
    assert main(["serve", "--port", "8123"]) == cli_slice.EXIT_OK
    captured = capsys.readouterr()
    assert len(loads) == 1 and len(_runs(served)) == 1  # loaded once, before listening
    call = _runs(served)[0]
    assert (call["host"], call["port"]) == ("127.0.0.1", 8123)
    assert call["access_log"] is False  # client addresses are not written to a log
    # Milestone 11: a bound on connections, and requests in progress may finish when the server stops
    assert call["limit_concurrency"] == cli_slice.MAX_CONNECTIONS
    assert call["http"] is HeaderDeadlineH11Protocol  # idle connections cannot hold the cap
    assert call["timeout_graceful_shutdown"] == cli_slice.GRACEFUL_SHUTDOWN_SECONDS
    assert "http://127.0.0.1:8123/" in captured.out and "4 landmarks" in captured.out
    assert "WARNING" not in captured.err
    # what was handed to the server is the application with the page and the API, on the loaded pipeline
    client = TestClient(call["app"], base_url="http://127.0.0.1:8123")
    assert client.get("/").status_code == 200 and client.get("/v1/landmarks").json()["count"] == 4
    # and it answers only requests addressed to this machine (a rebound domain name sends its own name)
    for host in ("evil.example", "evil.example:8123", "192.168.1.10:8123"):
        refused = client.get("/v1/health", headers={"Host": host})
        assert refused.status_code == 400 and refused.json()["code"] == "invalid_host"
    for host in ("localhost:8123", "[::1]:8123", "127.0.0.1"):
        assert client.get("/v1/health", headers={"Host": host}).status_code == 200
    assert (
        client.post("/v1/identify", files=image_part(fakes.landmark_jpeg("lm_great_sphinx", 3))).status_code
        == 200
    )
    assert len(loads) == 1  # requests do not load it again


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.10", "example.org"])  # noqa: S104 - not bound
def test_serve_refuses_to_listen_beyond_this_machine(
    monkeypatch: pytest.MonkeyPatch,
    served: list[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
    host: str,
) -> None:
    """Milestone 11 (D-038): without authentication or a per-client rate limit, the demonstration is not
    served to a network; it used to start with a warning. Refused before anything is loaded."""

    def loading(_settings: Settings) -> Any:
        raise AssertionError("nothing may be loaded for an address that is refused")

    monkeypatch.setattr(composition, "cached_pipeline", loading)
    assert main(["serve", "--host", host]) == cli_slice.EXIT_USAGE
    captured = capsys.readouterr()
    assert captured.err.strip() == cli_slice.REMOTE_REFUSED and captured.out == ""
    assert _runs(served) == []


def test_serve_prints_an_address_a_browser_accepts_for_ipv6(
    tmp_path: Path,
    registry: LandmarkRegistry,
    monkeypatch: pytest.MonkeyPatch,
    served: list[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    world = build_world(tmp_path, registry)
    monkeypatch.setattr(composition, "cached_pipeline", lambda _settings: world.pipeline)
    assert main(["serve", "--host", "::1", "--port", "9000"]) == cli_slice.EXIT_OK
    captured = capsys.readouterr()
    assert "http://[::1]:9000/" in captured.out and "WARNING" not in captured.err  # loopback


def test_serve_refuses_a_setting_the_service_cannot_honour_before_loading_anything(
    monkeypatch: pytest.MonkeyPatch,
    served: list[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    loads: list[Settings] = []

    def loading(settings: Settings) -> Any:
        loads.append(settings)
        raise AssertionError("the pipeline must not be loaded for settings that cannot be served")

    monkeypatch.setattr(composition, "cached_pipeline", loading)
    # Milestone 11: refused where the settings are read, before any command runs (D-038)
    for variable, value, expected in (
        ("EYE_OF_RA_PERSIST_USER_IMAGES", "true", "persist_user_images: storing uploads is not implemented"),
        (
            "EYE_OF_RA_ALLOWED_MIME_TYPES",
            '["image/gif"]',
            "allowed_mime_types: must be a non-empty list of types",
        ),
        ("EYE_OF_RA_ALLOWED_MIME_TYPES", "[]", "allowed_mime_types: must be a non-empty list of distinct"),
    ):
        with monkeypatch.context() as patched:
            patched.setenv(variable, value)
            assert main(["serve"]) == cli_slice.EXIT_USAGE
        captured = capsys.readouterr()
        assert captured.err.startswith("error: invalid configuration: ") and expected in captured.err, (
            captured.err
        )
        assert "Traceback" not in captured.err
    assert _runs(served) == [] and loads == []


def test_serve_logs_json_lines_with_no_access_log_and_no_websocket(
    tmp_path: Path,
    registry: LandmarkRegistry,
    monkeypatch: pytest.MonkeyPatch,
    served: list[dict[str, Any]],
) -> None:
    world = build_world(tmp_path, registry)
    monkeypatch.setattr(composition, "cached_pipeline", lambda _settings: world.pipeline)
    monkeypatch.setenv("EYE_OF_RA_LOG_LEVEL", "warning")
    assert main(["serve"]) == cli_slice.EXIT_OK
    (configured,) = [call["dict_config"] for call in served if "dict_config" in call]
    (run,) = _runs(served)
    assert configured == service_log_config("WARNING")  # applied before the pipeline is loaded
    assert run["log_config"] == configured and run["access_log"] is False and run["ws"] == "none"
    loggers = configured["loggers"]
    assert loggers["uvicorn.access"]["handlers"] == [] and loggers["uvicorn.access"]["propagate"] is False
    assert loggers["python_multipart"]["handlers"] == [] and loggers["python_multipart"]["propagate"] is False
    assert loggers["eye_of_ra"]["level"] == "WARNING" and configured["root"]["level"] == "WARNING"
    assert configured["formatters"]["json"]["()"].endswith("service_logging.JsonLogFormatter")
    # Python warnings go to the same log, before the pipeline loads (torch and numpy warn while loading).
    assert [next(iter(call)) for call in served] == ["dict_config", "capture_warnings", "app"]


@pytest.mark.parametrize("failure", [ValueError("Expecting value: line 1 column 1"), KeyError("threshold")])
def test_an_unexpected_failure_while_loading_is_a_sentence_not_a_traceback(
    monkeypatch: pytest.MonkeyPatch,
    served: list[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
    failure: Exception,
) -> None:
    def broken(_settings: Settings) -> Any:
        raise failure

    monkeypatch.setattr(composition, "cached_pipeline", broken)
    assert main(["serve"]) == cli_slice.EXIT_FAILED
    err = capsys.readouterr().err
    assert f"The recognition pipeline cannot be started ({type(failure).__name__})" in err
    assert "Traceback" not in err and _runs(served) == []


def test_only_quotable_documents_with_a_web_address_enter_the_catalogue() -> None:
    """SYNTHETIC corpus metadata: the catalogue lists a document only when it has a title, a publisher, a
    landmark, a license, a scope and an http(s) address. A local path never reaches a client."""

    def document(doc_id: str, **changes: Any) -> dict[str, Any]:
        base = {
            "doc_id": doc_id,
            "title": f"Synthetic {doc_id}",
            "publisher": "Synthetic Publisher",
            "kind": "wikipedia",
            "url": f"https://example.invalid/{doc_id}",
            "license": "CC-BY-SA-4.0",
            "landmark_id": "lm_great_sphinx",
            "scope": "site",
            "retrieved_at": "2026-11-09T20:51:27Z",
            "revision_id": 7,
        }
        return {**base, **changes}

    metadata = {
        "documents": [
            document("wiki:good"),
            document("wiki:no-title", title=""),
            document("wiki:no-publisher", publisher=None),
            document("wiki:no-landmark", landmark_id=""),
            document("wiki:local-file", url="file:///C:/corpus/secret.txt"),
            document("wiki:local-path", url="C:\\corpus\\secret.txt"),
            document("wiki:no-url", url=None),
            document("wiki:no-license", license=""),
            document("wiki:no-scope", scope=None),
            "not a document",
        ]
    }
    listed = catalogue_sources(metadata)
    assert [source.doc_id for source in listed] == ["wiki:good"]
    (good,) = listed
    assert (good.landmark_id, good.scope, good.license) == ("lm_great_sphinx", "site", "CC-BY-SA-4.0")
    assert good.url == "https://example.invalid/wiki:good" and good.retrieved_at == "2026-11-09"
    assert catalogue_sources({}) == ()
