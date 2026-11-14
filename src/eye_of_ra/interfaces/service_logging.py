"""Logging of the service: one JSON object per line, for an operator, with nothing a client sent.

What may be logged is decided where a record is made: the application logs fixed messages with a small set of
fields (a request id, an error code, the kind or type of a cause, a status), never a file name, a question, a
header, a cookie, image content or the message of an exception. This module adds two safeguards to every line
it writes, including the lines of the web server and of libraries: absolute local paths are shortened to a
path inside the repository or replaced by a placeholder, and an exception attached to a record is reduced to
its type (no message, no traceback). Python warnings are written as their category and location.
"""

from __future__ import annotations

import json
import logging
import os
import re
import site
import sys
import sysconfig
import tempfile
import time
import warnings
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path, PureWindowsPath
from typing import Any, Final, TextIO

from eye_of_ra.config.settings import REPOSITORY_ROOT

FIELDS: Final = ("request_id", "method", "route", "status", "code", "decision", "duration_ms", "cause")
"""The only attributes of a record that are written beside its message."""
WARNINGS_LOGGER: Final = "py.warnings"
# A path in free text ends only at a character no file name can hold or at the end of the line; spaces,
# commas, parentheses and apostrophes occur in folder names, so more of a line is redacted rather than part
# of a path kept.
_REST: Final = r"""[^\n\r"<>|*?]*"""
# The tail kept after a folder of the repository or the interpreter: one word, as source paths are.
_WORD: Final = r"""[^\s,;'"()<>|*?]*"""
# A known folder counts only as a whole folder: followed by a separator or by the end of the path.
_WHOLE: Final = r"""(?=[\\/]|$|[\n\r"<>|*?])"""
# Not inside a word, a placeholder already written (``<python>/Lib``) or another path; for a network share
# not after a colon either (``https://host/...``).
_AFTER_PLACEHOLDER: Final = r"(?<!<home>)(?<!<temp>)(?<!<path>)(?<!<python>)(?<!<site-packages>)"
_START: Final = r"""(?<![\w./\\~-])""" + _AFTER_PLACEHOLDER
_START_SHARE: Final = r"""(?<![\w.:/\\~-])""" + _AFTER_PLACEHOLDER
_FILE_URL: Final = re.compile(r"\bfile:/+" + _REST, re.IGNORECASE)
_GENERIC_UNC: Final = re.compile(_START_SHARE + r"(?:\\\\|//)[^\s\\/]+[\\/]" + _REST)
_DRIVE_BACKSLASH: Final = re.compile(r"[A-Za-z]:\\" + _REST)  # also glued to a word: ``xC:\Users``
_DRIVE_SLASH: Final = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:/" + _REST)  # also ``C://Users``
_DRIVE_RELATIVE: Final = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[^\s\\/:\"<>|*?]+\\" + _REST)
_ROOTED_BACKSLASH: Final = re.compile(
    r"(?<![\w.:\\~-])" + _AFTER_PLACEHOLDER + r"\\[^\s\\/\"<>|*?]+\\" + _REST
)
_TILDE: Final = re.compile(r"(?<![\w~])~(?:[A-Za-z_][\w.-]*(?:[\\/]" + _REST + r")?|[\\/]" + _REST + ")")
_HOME_POSIX: Final = re.compile(_START + r"/(?:home|Users|root)(?![\w.-])" + _REST)
_TEMP_POSIX: Final = re.compile(_START + r"/(?:tmp|var/folders|private/var)(?![\w.-])" + _REST)
# Any other absolute path of two or more parts; the service's own routes are not paths of the machine.
_OTHER_POSIX: Final = re.compile(_START + r"/(?!v1/|static/)[^\s/,;'\"()<>|*?]+/" + _REST)
_DROPPED_TAIL: Final = frozenset({"<home>", "<temp>"})
"""Labels whose folder's contents are not shown: a user's files or names under them may be personal."""
_PLACEHOLDERS: Final = frozenset({"<path>", *_DROPPED_TAIL})
_ROOT_FLAGS: Final = re.IGNORECASE if os.name == "nt" else 0


@lru_cache(maxsize=1)
def _known_roots() -> tuple[tuple[str, str], ...]:
    """Absolute folders of this machine and what they are written as, longest first."""
    candidates: list[tuple[str, str]] = [(str(REPOSITORY_ROOT), "")]
    for path in {*site.getsitepackages(), site.getusersitepackages(), sysconfig.get_paths()["purelib"]}:
        if Path(path).name in {"site-packages", "dist-packages"}:  # Windows also lists the environment root
            candidates.append((path, "<site-packages>"))
    candidates += [
        (sysconfig.get_paths()["stdlib"], "<python>"),
        (sys.base_prefix, "<python>"),
        (sys.prefix, "<python>"),
        (tempfile.gettempdir(), "<temp>"),
        (str(Path.home()), "<home>"),
    ]
    roots: list[tuple[str, str]] = []
    for path, label in candidates:
        if not path:
            continue
        for variant in {os.path.normpath(path), Path(path).as_posix()}:
            roots.append((variant, label))
    return tuple(sorted(set(roots), key=lambda item: len(item[0]), reverse=True))


def redact_paths(text: str) -> str:
    """``text`` with every absolute local path shortened: inside the repository to the path within it, in the
    interpreter's folders to a labelled tail, in the home or temporary folder to ``<home>`` or ``<temp>``
    alone, anywhere else to ``<path>``. Windows folders are matched without regard to case."""
    for root, label in _known_roots():
        tail = _REST if label in _DROPPED_TAIL else r"([\\/]" + _WORD + ")?"
        pattern = re.escape(root) + _WHOLE + tail
        text = re.sub(pattern, _replacement(label), text, flags=_ROOT_FLAGS)
    text = _FILE_URL.sub("<path>", text)
    text = _GENERIC_UNC.sub("<path>", text)
    text = _DRIVE_BACKSLASH.sub("<path>", text)
    text = _DRIVE_SLASH.sub("<path>", text)
    text = _DRIVE_RELATIVE.sub("<path>", text)
    text = _ROOTED_BACKSLASH.sub("<path>", text)
    text = _TILDE.sub("<home>", text)
    text = _HOME_POSIX.sub("<home>", text)
    text = _TEMP_POSIX.sub("<temp>", text)
    return _OTHER_POSIX.sub("<path>", text)


def _replacement(label: str) -> Callable[[re.Match[str]], str]:
    def replace(match: re.Match[str]) -> str:
        return label if label in _DROPPED_TAIL else _relative(label, match.group(1))

    return replace


def _relative(label: str, rest: str | None) -> str:
    tail = (rest or "").replace("\\", "/").lstrip("/")
    if ".." in tail.split("/"):  # it leaves the folder: where it leads is not shown
        return "<path>"
    if label == "":
        return tail or "."
    return f"{label}/{tail}" if tail else label


def display_path(filename: str) -> str:
    """A source file as it may appear in a log line: within the repository or the interpreter, else its
    name."""
    shown = redact_paths(filename)
    # PureWindowsPath splits at both separators, so a Windows path seen on POSIX keeps only its name too.
    return PureWindowsPath(filename).name if shown in _PLACEHOLDERS else shown


class JsonLogFormatter(logging.Formatter):
    """One JSON object per record: time (UTC), level, logger, message and the allowed fields."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
            + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "message": redact_paths(_own_or_first_line(record)),
        }
        for name in FIELDS:
            value = getattr(record, name, None)
            if value is not None:
                entry[name] = redact_paths(str(value))
        if record.exc_info and record.exc_info[0] is not None:
            entry["exception"] = record.exc_info[0].__name__  # the type only: no message, no traceback
        # ASCII only: a console in a legacy code page would otherwise rewrite characters into invalid JSON.
        return json.dumps(entry, ensure_ascii=True)


def _log_warning(
    message: Warning | str,
    category: type[Warning],
    filename: str,
    lineno: int,
    file: TextIO | None = None,
    line: str | None = None,
) -> None:
    """A Python warning as a log record: its category and where it was raised. Not its text, which may quote
    values a request produced, and not the source line."""
    del message, file, line
    logging.getLogger(WARNINGS_LOGGER).warning(
        "warning raised at %s:%d", display_path(filename), lineno, extra={"cause": category.__name__}
    )


def capture_warnings() -> None:
    """Send Python warnings (numpy, torch, a library's deprecation) to the log as JSON lines instead of
    printing them as text with the absolute path and source line."""
    warnings.showwarning = _log_warning


_OWN_LOGGERS: Final = ("eye_of_ra", "uvicorn", WARNINGS_LOGGER)
_LIBRARY_MESSAGE_CHARS: Final = 200


def _own_or_first_line(record: logging.LogRecord) -> str:
    """The message of this package's loggers, of the web server and of captured warnings as written; of any
    other library only its first line, shortened: asyncio, for one, appends the repr of an exception (its
    message, which may quote a request) on the following lines."""
    message = record.getMessage()
    if record.name.startswith(_OWN_LOGGERS):
        return message
    first = message.splitlines()[0] if message else ""
    return first[:_LIBRARY_MESSAGE_CHARS]


class SafeStreamHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """A stream handler that, when a record cannot be formatted or written, writes one fixed line instead of
    the library's traceback (which would carry local paths and the record's arguments). The request goes on;
    the failure stays visible."""

    def handleError(self, record: logging.LogRecord) -> None:  # noqa: N802 - the logging API's name
        failure = sys.exc_info()[0]
        line = json.dumps(
            {
                "level": "ERROR",
                "logger": "eye_of_ra.logging",
                "message": "a log record could not be written",
                "cause": failure.__name__ if failure is not None else "unknown",
            }
        )
        try:
            self.stream.write(line + "\n")
            self.flush()
        except Exception:  # noqa: S110 - the stream itself is gone; nothing else can be done
            pass


def service_log_config(level: str) -> dict[str, Any]:
    """The logging configuration ``serve`` hands to the web server: every logger writes JSON lines to the
    standard error stream; the access log and the multipart parser's messages (which quote bytes of the
    request) are off; other libraries write warnings only."""
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"json": {"()": f"{__name__}.JsonLogFormatter"}},
        "handlers": {
            "stderr": {
                "class": f"{__name__}.SafeStreamHandler",
                "formatter": "json",
                "stream": "ext://sys.stderr",
            }
        },
        "loggers": {
            "eye_of_ra": {"handlers": ["stderr"], "level": level, "propagate": False},
            "uvicorn": {"handlers": ["stderr"], "level": level, "propagate": False},
            "uvicorn.error": {"level": level},
            "uvicorn.access": {"handlers": [], "level": "CRITICAL", "propagate": False},
            "python_multipart": {"handlers": [], "level": "CRITICAL", "propagate": False},
            WARNINGS_LOGGER: {"handlers": ["stderr"], "level": "WARNING", "propagate": False},
        },
        "root": {"handlers": ["stderr"], "level": "WARNING"},
    }
