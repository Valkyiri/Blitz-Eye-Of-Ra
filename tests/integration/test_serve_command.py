"""``eye-of-ra serve`` (Milestone 10): it loads the pipeline before it listens, refuses to start a service
that cannot recognise anything, and warns when it is asked to listen beyond the local machine. The pipeline
is SYNTHETIC and no socket is opened: ``uvicorn.run`` is replaced by a recorder.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient

from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import cli_slice, composition
from eye_of_ra.interfaces.cli import main
from eye_of_ra.interfaces.composition import PipelineUnavailableError, catalogue_sources
from tests import fakes
from tests.api_world import build_world, image_part

pytestmark = pytest.mark.integration


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Calls of ``uvicorn.run`` instead of a running server."""
    calls: list[dict[str, Any]] = []

    def record(app: Any, **options: Any) -> None:
        calls.append({"app": app, **options})

    monkeypatch.setattr(uvicorn, "run", record)
    return calls


def test_serve_does_not_start_without_a_pipeline(
    monkeypatch: pytest.MonkeyPatch, served: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    def unavailable(_settings: Settings) -> Any:
        raise PipelineUnavailableError("missing slice artifacts: gallery, calibration")

    monkeypatch.setattr(composition, "cached_pipeline", unavailable)
    assert main(["serve"]) == cli_slice.EXIT_FAILED
    captured = capsys.readouterr()
    assert served == [], "a service that cannot recognise anything was started"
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
    assert served == [] and "cannot be started (OSError)" in capsys.readouterr().err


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
    assert len(loads) == 1 and len(served) == 1  # loaded once, before listening
    call = served[0]
    assert (call["host"], call["port"]) == ("127.0.0.1", 8123)
    assert call["access_log"] is False  # client addresses are not written to a log
    assert "http://127.0.0.1:8123/" in captured.out and "4 landmarks" in captured.out
    assert "WARNING" not in captured.err
    # what was handed to the server is the application with the page and the API, on the loaded pipeline
    client = TestClient(call["app"])
    assert client.get("/").status_code == 200 and client.get("/v1/landmarks").json()["count"] == 4
    assert (
        client.post("/v1/identify", files=image_part(fakes.landmark_jpeg("lm_great_sphinx", 3))).status_code
        == 200
    )
    assert len(loads) == 1  # requests do not load it again


def test_serve_warns_when_it_listens_beyond_this_machine(
    tmp_path: Path,
    registry: LandmarkRegistry,
    monkeypatch: pytest.MonkeyPatch,
    served: list[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    world = build_world(tmp_path, registry)
    monkeypatch.setattr(composition, "cached_pipeline", lambda _settings: world.pipeline)
    assert main(["serve", "--host", "0.0.0.0"]) == cli_slice.EXIT_OK  # noqa: S104 - nothing is bound here
    captured = capsys.readouterr()
    assert served[0]["host"] == "0.0.0.0"  # noqa: S104
    assert (
        "WARNING" in captured.err and "no authentication" in captured.err and "Milestone 11" in captured.err
    )
    assert "http://127.0.0.1:8000/" in captured.out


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
    for variable, value, expected in (
        ("EYE_OF_RA_PERSIST_USER_IMAGES", "true", "uploads are never stored"),
        ("EYE_OF_RA_ALLOWED_MIME_TYPES", '["image/gif"]', "not decodable here: ['image/gif']"),
        ("EYE_OF_RA_ALLOWED_MIME_TYPES", "[]", "non-empty subset"),
    ):
        with monkeypatch.context() as patched:
            patched.setenv(variable, value)
            assert main(["serve"]) == cli_slice.EXIT_USAGE
        captured = capsys.readouterr()
        assert "The settings cannot be served" in captured.err and expected in captured.err, captured.err
    assert served == [] and loads == []


def test_serve_logs_this_package_with_time_level_and_name_and_nothing_about_websockets(
    tmp_path: Path,
    registry: LandmarkRegistry,
    monkeypatch: pytest.MonkeyPatch,
    served: list[dict[str, Any]],
) -> None:
    world = build_world(tmp_path, registry)
    monkeypatch.setattr(composition, "cached_pipeline", lambda _settings: world.pipeline)
    package = logging.getLogger("eye_of_ra")
    monkeypatch.setattr(package, "handlers", [])
    monkeypatch.setattr(package, "propagate", True)
    monkeypatch.setattr(package, "level", package.level)
    assert main(["serve"]) == cli_slice.EXIT_OK
    assert served[0]["ws"] == "none" and served[0]["access_log"] is False
    (handler,) = package.handlers
    record = logging.LogRecord(
        "eye_of_ra.api", logging.WARNING, __file__, 1, "pipeline unavailable: x", (), None
    )
    line = handler.format(record)
    assert " WARNING eye_of_ra.api: pipeline unavailable: x" in line and line[:4].isdigit()
    assert package.propagate is False and package.level == logging.INFO
    # a second start in the same process does not add a second handler
    assert main(["serve"]) == cli_slice.EXIT_OK and len(package.handlers) == 1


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
