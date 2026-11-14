"""What the service logs (Milestone 10 closeout, N3 and N5), checked on the actual output of the logging
configuration of ``serve`` in a fresh process (``tests/log_privacy_probe.py``): every line is one JSON object,
the application's events are there with their request id, code and cause, and nothing a client sent (file
name, question, header, cookie, query, image content) and no local path appears, also when the service fails
with an exception that quotes them. Library warnings carrying upload values are not printed. SYNTHETIC."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from typing import Any

import pytest

from tests.conftest import REPO_ROOT
from tests.log_privacy_probe import SECRET_USER, TOKEN

pytestmark = pytest.mark.integration
PROBE = REPO_ROOT / "tests" / "log_privacy_probe.py"
LOCAL_PATH = re.compile(r"[A-Za-z]:\\|[A-Za-z]:/|/home/|/Users/")


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    scratch = tmp_path_factory.mktemp("logs")
    completed = subprocess.run(
        [sys.executable, "-W", "default", str(PROBE), str(scratch)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        check=False,
        cwd=REPO_ROOT,
    )
    assert completed.returncode == 0, completed.stderr[-3000:]
    lines = [line for line in completed.stderr.splitlines() if line.strip()]
    return {"statuses": json.loads(completed.stdout.strip().splitlines()[-1]), "lines": lines}


def test_the_requests_were_answered_as_documented(run: dict[str, Any]) -> None:
    assert run["statuses"] == {
        "identify": 200,
        "ask": 200,
        "too long": 422,
        "not an image": 400,
        "bomb header": 413,
        "webp header": 413,
        "malformed body": 400,
        "text bomb": 400,
        "warning": 200,
        "fault": 500,
        "unavailable": 503,
    }


def test_every_line_is_one_json_object(run: dict[str, Any]) -> None:
    assert run["lines"], "nothing was logged"
    for line in run["lines"]:
        entry = json.loads(line)  # a warning printed by a library would not parse
        assert {"time", "level", "logger", "message"} <= set(entry), line
        assert entry["time"].endswith("Z") and entry["level"] in {"DEBUG", "INFO", "WARNING", "ERROR"}


def test_nothing_a_client_sent_and_no_local_path_is_logged(run: dict[str, Any]) -> None:
    text = "\n".join(run["lines"])
    assert TOKEN not in text  # file name, question, header, cookie, query, image content, exception message
    assert SECRET_USER not in text
    # in the values as written, not in their JSON form (where a newline is the two characters of an escape)
    values = "\n".join(str(value) for line in run["lines"] for value in json.loads(line).values())
    assert not LOCAL_PATH.search(values), LOCAL_PATH.search(values)


def test_the_events_an_operator_needs_are_logged_with_their_fields(run: dict[str, Any]) -> None:
    entries = [json.loads(line) for line in run["lines"]]
    refused = [entry for entry in entries if entry["message"] == "upload refused"]
    assert {(entry["code"], entry["cause"]) for entry in refused} >= {
        ("invalid_image", "UnidentifiedImageError"),
        ("image_too_many_pixels", "too_many_pixels"),
        ("invalid_image", "too_much_metadata"),
    }
    assert all(re.fullmatch(r"[0-9a-f-]{36}", entry["request_id"]) for entry in refused)
    (unhandled,) = [entry for entry in entries if entry["message"].startswith("unhandled RuntimeError")]
    assert (
        unhandled["level"] == "ERROR"
        and unhandled["cause"] == "RuntimeError"
        and unhandled["status"] == "500"
    )
    assert "tests/log_privacy_probe.py" in unhandled["message"]  # where it happened, within the repository
    (missing,) = [entry for entry in entries if entry["message"].startswith("pipeline unavailable")]
    # Windows folders match regardless of case; on POSIX the lowercased repository is another folder.
    lowered = "artifacts \U0001f4c1 \x81" if sys.platform == "win32" else missing["message"].split("\n")[2]
    assert missing["message"].split("\n") == [
        "pipeline unavailable: missing slice artifacts:",
        "artifacts/calibration.json",
        lowered,
        "<path>",
        "<home>",
        "<path>",
        "<path>",
        "<path>",
        "<path>",
        "<home>",
        "<path>",
        "<path>",
    ]
    assert lowered.startswith(("artifacts", "<"))
    # Python warnings raised during a request: their category and where, as JSON, without their text.
    raised = {entry["cause"]: entry for entry in entries if entry["logger"] == "py.warnings"}
    assert set(raised) >= {"RuntimeWarning", "UserWarning"}
    assert all(
        entry["message"].startswith("warning raised at tests/log_privacy_probe.py:")
        for entry in raised.values()
    )


def test_one_request_line_per_request_without_what_the_client_sent(run: dict[str, Any]) -> None:
    """Milestone 11 (NFR-7): every request, refused or not, leaves one line with its declared route, status,
    error code and decision; the planted values travelled in the query, the file name and the headers."""
    entries = [json.loads(line) for line in run["lines"]]
    requests = [entry for entry in entries if entry["logger"] == "eye_of_ra.requests"]
    assert len(requests) == len(run["statuses"])  # one line for each request the probe sent
    assert {entry["route"] for entry in requests} <= {"/v1/identify", "/v1/ask", "/v1/landmarks", "-"}
    assert all(entry["message"] == "request" and entry["duration_ms"] for entry in requests)
    by_status = {(entry["route"], entry["status"], entry.get("code")) for entry in requests}
    assert ("/v1/ask", "500", "internal_error") in by_status
    assert ("/v1/identify", "413", "image_too_many_pixels") in by_status
    assert ("/v1/landmarks", "503", "pipeline_unavailable") in by_status
    assert any(entry.get("decision", "").startswith(("identified", "unknown:")) for entry in requests)
