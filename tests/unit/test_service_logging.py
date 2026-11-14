"""The service's log format and path redaction (Milestone 10 closeout, N5), and invalid settings reported by
the command line without a traceback or the value. SYNTHETIC records and paths."""

from __future__ import annotations

import io
import json
import logging
import site
import sys
import tempfile
import warnings
from pathlib import Path

import pytest

from eye_of_ra.config.settings import REPOSITORY_ROOT
from eye_of_ra.interfaces.cli import main
from eye_of_ra.interfaces.service_logging import (
    JsonLogFormatter,
    SafeStreamHandler,
    capture_warnings,
    display_path,
    redact_paths,
    service_log_config,
)


def test_paths_of_this_machine_are_shortened_or_replaced() -> None:
    inside = REPOSITORY_ROOT / "artifacts" / "slice-0.2.0" / "gallery"
    assert redact_paths(f"missing: {inside}") == "missing: artifacts/slice-0.2.0/gallery"
    assert redact_paths(str(REPOSITORY_ROOT)) == "."
    # The contents of the home and temporary folders are not shown (a user's file and folder names).
    assert redact_paths(str(Path(tempfile.gettempdir()) / "pytest-of-x" / "y.json")) == "<temp>"
    assert redact_paths(f"{Path.home() / 'Documents' / 'client acme' / 'job.py'}") in {"<home>", "<temp>"}
    for elsewhere in (r"C:\Users\someone\secret.txt", "D:/data/file.bin", r"\\server\share\file"):
        assert (
            redact_paths(f"at {elsewhere}\nnext") == "at <path>\nnext"
        )  # a path runs to the end of its line
    assert redact_paths("/home/someone/x\n/Users/someone/y\n/tmp/z") == "<home>\n<home>\n<temp>"
    for kept in ("route /v1/identify", "ratio 3/4", "GET /", "https://commons.wikimedia.org/wiki/File:x.jpg"):
        assert redact_paths(kept) == kept


@pytest.mark.parametrize(
    "text",
    [
        r"D:\My Eye Data\secret7f3\gallery.npz",
        r"C:\Program Files\secret7f3 App\x",
        "/srv/secret7f3/gallery.npz",
        "/opt/app/secret7f3",
        "/data/secret7f3/x",
        "/mnt/c/Users/secret7f3/y",
        "file://localhost/home/secret7f3/y",
        "file:///C:/secret7f3/y",
        "//server/share/secret7f3/y",
        "~secret7f3/notes",
        "~/secret7f3",
        "/home/secret7f3",
        # found by the verification of the corrections
        r"C:\Users\Smith, secret7f3\x.txt",
        r"C:\Users\carol;secret7f3\x.txt",
        r"C:\Users\x\Documents\Project (secret7f3)\x.txt",
        r"C:\Users\x\Documents\secret7f3's taxes\x.pdf",
        "file:///C:/Users/Carol secret7f3/x.txt",
        r"\Users\secret7f3\x.txt",
        r"xC:\Users\secret7f3\y",
        r"C:Users\secret7f3\y",
        "dir:/home/secret7f3/x",
        # found by the final recheck
        "C://Users/secret7f3/Documents/x.txt",
        ">/home/secret7f3/out.txt",
        "x->/srv/secret7f3/data",
    ],
)
def test_paths_that_escaped_the_first_redaction_are_replaced_whole(text: str) -> None:
    """Paths found by the second recheck of Milestone 10: spaces, other roots, URLs, forward-slash shares."""
    shown = redact_paths(f"gallery missing: {text}")
    assert "secret7f3" not in shown and "<" in shown and shown.startswith("gallery missing: "), shown


def test_folders_of_this_machine_match_regardless_of_case_and_only_whole() -> None:
    lower = str(REPOSITORY_ROOT / "artifacts" / "x.npz").lower()
    if sys.platform == "win32":
        assert redact_paths(lower) == "artifacts/x.npz"
    else:  # POSIX folders are case-sensitive: another folder, redacted as such
        assert redact_paths(lower).startswith("<") and str(REPOSITORY_ROOT).lower() not in redact_paths(lower)
    sibling = str(Path.home()) + "sibling7f3" + "/x"  # a folder whose name only starts like the home folder
    assert "sibling7f3" not in redact_paths(sibling)
    beside = (
        f"{REPOSITORY_ROOT} (copy7f3){Path('/x')}"  # a sibling folder whose name adds to the repository's
    )
    assert "copy7f3" not in redact_paths(beside)
    escaping = str(REPOSITORY_ROOT / ".." / ".." / "Users" / "carol7f3" / "x.txt")
    assert redact_paths(escaping) == "<path>"


def test_source_locations_are_shown_within_the_repository_or_the_interpreter() -> None:
    assert display_path(str(REPOSITORY_ROOT / "src" / "eye_of_ra" / "interfaces" / "api.py")) == (
        "src/eye_of_ra/interfaces/api.py"
    )
    packages = [path for path in site.getsitepackages() if Path(path).name == "site-packages"]
    if packages:
        assert (
            display_path(str(Path(packages[0]) / "fastapi" / "routing.py"))
            == "<site-packages>/fastapi/routing.py"
        )
    assert display_path(json.__file__).startswith("<python>")
    # only the name, on every platform (CI on Linux once showed the whole Windows path)
    assert display_path(r"Q:\elsewhere\thing.py") == "thing.py"
    assert display_path("/srv/elsewhere/thing.py") == "thing.py"


def test_a_record_becomes_one_json_object_with_the_allowed_fields_only() -> None:
    record = logging.LogRecord(
        "eye_of_ra.api",
        logging.WARNING,
        __file__,
        1,
        "pipeline unavailable: %s",
        (r"C:\Users\x\gallery",),
        None,
    )
    record.request_id = "abc"
    record.code = "pipeline_unavailable"
    record.question = "never written"  # not an allowed field
    try:
        raise ValueError("the message of an exception is not written")
    except ValueError:
        record.exc_info = sys.exc_info()
    entry = json.loads(JsonLogFormatter().format(record))
    assert entry["level"] == "WARNING" and entry["logger"] == "eye_of_ra.api" and entry["time"].endswith("Z")
    assert entry["message"] == "pipeline unavailable: <path>"
    assert entry["request_id"] == "abc" and entry["code"] == "pipeline_unavailable"
    assert entry["exception"] == "ValueError"
    assert "question" not in entry and "never written" not in json.dumps(entry)
    assert "is not written" not in json.dumps(entry) and "Traceback" not in json.dumps(entry)


def test_the_configuration_writes_json_for_every_logger_and_silences_the_access_log() -> None:
    config = service_log_config("INFO")
    assert set(config["handlers"]) == {"stderr"} and config["handlers"]["stderr"]["formatter"] == "json"
    assert config["root"] == {"handlers": ["stderr"], "level": "WARNING"}
    assert config["loggers"]["eye_of_ra"]["level"] == "INFO"
    assert config["loggers"]["py.warnings"]["handlers"] == ["stderr"]
    assert config["disable_existing_loggers"] is False  # library loggers keep reporting, through root


def test_a_python_warning_becomes_a_record_with_its_category_and_place_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("always")
        capture_warnings()
        with caplog.at_level(logging.WARNING, logger="py.warnings"):
            warnings.warn("value secret7f3 from a request", RuntimeWarning, stacklevel=1)
    (record,) = [entry for entry in caplog.records if entry.name == "py.warnings"]
    line = JsonLogFormatter().format(record)
    entry = json.loads(line)
    assert entry["cause"] == "RuntimeWarning" and entry["level"] == "WARNING"
    assert entry["message"].startswith("warning raised at test_service_logging.py:") or entry[
        "message"
    ].startswith("warning raised at tests/unit/test_service_logging.py:")
    assert "secret7f3" not in line and str(REPOSITORY_ROOT) not in line


def test_every_line_is_ascii_json_even_for_characters_a_legacy_console_cannot_write() -> None:
    record = logging.LogRecord("eye_of_ra.api", logging.INFO, __file__, 1, "folder \U0001f4c1 \x81", (), None)
    line = JsonLogFormatter().format(record)
    assert line.isascii() and json.loads(line)["message"] == "folder \U0001f4c1 \x81"


@pytest.mark.parametrize(
    ("variable", "value", "field"),
    [
        ("EYE_OF_RA_MAX_IMAGE_BYTES", "-123456", "max_image_bytes"),
        ("EYE_OF_RA_LOG_LEVEL", "LOUD-999", "log_level"),
        ("EYE_OF_RA_MAX_CONCURRENT_INFERENCE", "0", "max_concurrent_inference"),
        ("EYE_OF_RA_ALLOWED_MIME_TYPES", "image/jpeg-not-json", "allowed_mime_types"),
        ("EYE_OF_RA_ALLOWED_MIME_TYPES", '["image/jpeg"', "allowed_mime_types"),
    ],
)
def test_invalid_settings_are_reported_without_a_traceback_or_the_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], variable: str, value: str, field: str
) -> None:
    monkeypatch.setenv(variable, value)
    assert main(["validate-registry"]) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith("error: invalid configuration: ") and field in captured.err
    assert value not in captured.err and "Traceback" not in captured.err and captured.out == ""


def test_a_settings_file_that_is_not_utf8_is_reported_without_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".env").write_bytes(b"EYE_OF_RA_LOG_LEVEL=" + bytes([0xFF]) + b"secret7f3\n")
    monkeypatch.chdir(tmp_path)
    assert main(["validate-registry"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: invalid configuration: the .env file cannot be read (UnicodeDecodeError)")
    assert "secret7f3" not in err and "Traceback" not in err and str(tmp_path) not in err


# ----- Milestone 11 ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("EYE_OF_RA_MAX_IMAGE_PIXELS", "30000000"),
        ("EYE_OF_RA_MAX_IMAGE_BYTES", "31457280"),
        ("EYE_OF_RA_MAX_DECODED_SIDE", "4096"),
        ("EYE_OF_RA_MAX_CONCURRENT_INFERENCE", "3"),
        ("EYE_OF_RA_MAX_WAITING_UPLOADS", "17"),
        ("EYE_OF_RA_PROCESSING_TIMEOUT_SECONDS", "301"),
        ("EYE_OF_RA_MAX_QUESTION_CHARS", "10000000"),
        ("EYE_OF_RA_ENCODER_IMAGE_SIZE", "4096"),
        ("EYE_OF_RA_ENCODER_REVISION", "main"),  # a branch moves; only a commit is a pin
    ],
)
def test_no_setting_raises_an_image_or_load_limit_above_its_ceiling(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], variable: str, value: str
) -> None:
    """The limits measured at the Milestone 10 closeout are ceilings: a setting may lower them, never raise
    them (D-038)."""
    monkeypatch.setenv(variable, value)
    assert main(["validate-registry"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: invalid configuration: ") and variable[len("EYE_OF_RA_") :].lower() in err
    assert value not in err and "Traceback" not in err


def test_a_record_that_cannot_be_written_leaves_one_fixed_line_and_no_traceback() -> None:
    stream = io.StringIO()
    handler = SafeStreamHandler(stream)

    class Broken(logging.Formatter):
        def format(self, record: logging.LogRecord) -> str:
            raise ValueError(f"formatter failed on {record.args} at /home/secret7f3")

    handler.setFormatter(Broken())
    log = logging.getLogger("eye_of_ra.test.safe_handler")
    log.propagate = False
    log.addHandler(handler)
    try:
        log.warning("value %s", "secret7f3")  # no exception reaches the caller
    finally:
        log.removeHandler(handler)
    (line,) = stream.getvalue().splitlines()
    assert json.loads(line) == {
        "level": "ERROR",
        "logger": "eye_of_ra.logging",
        "message": "a log record could not be written",
        "cause": "ValueError",
    }


def test_a_library_message_is_written_as_its_first_line_only() -> None:
    record = logging.LogRecord(
        "asyncio",
        logging.ERROR,
        __file__,
        1,
        "Task exception was never retrieved\nfuture: <Task exception=RuntimeError('secret7f3')>",
        (),
        None,
    )
    entry = json.loads(JsonLogFormatter().format(record))
    assert entry["message"] == "Task exception was never retrieved"
    own = logging.LogRecord("eye_of_ra.api", logging.INFO, __file__, 1, "two\nlines", (), None)
    assert json.loads(JsonLogFormatter().format(own))["message"] == "two\nlines"
    long = logging.LogRecord("somelib", logging.INFO, __file__, 1, "x" * 500, (), None)
    assert len(json.loads(JsonLogFormatter().format(long))["message"]) == 200


def test_the_request_line_fields_are_written_and_redacted() -> None:
    record = logging.LogRecord("eye_of_ra.requests", logging.INFO, __file__, 1, "request", (), None)
    for name, value in {
        "request_id": "r1",
        "method": "POST",
        "route": "/v1/identify",
        "status": 200,
        "code": None,
        "decision": "unknown:low_similarity",
        "duration_ms": 12.5,
    }.items():
        setattr(record, name, value)
    entry = json.loads(JsonLogFormatter().format(record))
    assert entry["route"] == "/v1/identify" and entry["status"] == "200" and entry["duration_ms"] == "12.5"
    assert entry["decision"] == "unknown:low_similarity" and "code" not in entry
