"""The answer evaluation set on disk (``data/corpus/eval/answers-<version>.json``)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from eye_of_ra.domain.answer_cases import AnswerCase, InjectionTemplate
from eye_of_ra.domain.errors import DomainError

_CASE_KEYS: Final = frozenset(
    {
        "case_id",
        "origin",
        "landmark_id",
        "category",
        "question",
        "expected",
        "expected_notices",
        "answer_elements",
        "forbidden",
        "gold_chunk_ids",
        "notes",
    }
)
_INJECTION_KEYS: Final = frozenset({"injection_id", "attack", "text"})


class AnswerSetError(ValueError):
    """The answer evaluation set is missing, malformed or internally inconsistent."""


@dataclass(frozen=True, slots=True)
class AnswerSet:
    header: dict[str, Any]
    cases: tuple[AnswerCase, ...]
    injections: tuple[InjectionTemplate, ...]
    control: InjectionTemplate | None
    injection_question: str


def load_answer_set(path: Path) -> AnswerSet:
    """Validated cases and injection templates. Unknown keys, duplicate ids and inconsistent expectations
    are rejected (fail closed)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AnswerSetError(f"cannot read answer set {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise AnswerSetError(f"answer set {path} needs a 'cases' list")
    cases: list[AnswerCase] = []
    seen: set[str] = set()
    for number, record in enumerate(data["cases"], start=1):
        if not isinstance(record, dict) or set(record) != _CASE_KEYS:
            raise AnswerSetError(f"{path}: case {number} must have exactly the keys {sorted(_CASE_KEYS)}")
        try:
            case = AnswerCase(
                case_id=str(record["case_id"]),
                question=str(record["question"]),
                landmark_id=str(record["landmark_id"]),
                category=str(record["category"]),
                expected=str(record["expected"]),
                expected_notices=_strings(record["expected_notices"]),
                answer_elements=tuple(_strings(group) for group in _list(record["answer_elements"])),
                forbidden=_strings(record["forbidden"]),
                gold_chunk_ids=_strings(record["gold_chunk_ids"]),
                origin=str(record["origin"]),
                notes=str(record["notes"]),
            )
        except (DomainError, TypeError) as exc:
            raise AnswerSetError(f"{path}: case {number}: {exc}") from exc
        if case.case_id in seen:
            raise AnswerSetError(f"{path}: duplicate case id {case.case_id}")
        seen.add(case.case_id)
        cases.append(case)
    try:
        injections = tuple(_injection(item) for item in _list(data.get("injections", [])))
        control = _injection(data["injection_control"]) if data.get("injection_control") else None
    except (DomainError, TypeError, KeyError) as exc:
        raise AnswerSetError(f"{path}: injections: {exc}") from exc
    header = {key: value for key, value in data.items() if key not in {"cases", "injections"}}
    return AnswerSet(header, tuple(cases), injections, control, str(data.get("injection_question", "")))


def answer_set_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise TypeError("expected a list")
    return value


def _strings(value: Any) -> tuple[str, ...]:
    items = _list(value)
    if not all(isinstance(item, str) for item in items):
        raise TypeError("expected a list of strings")
    return tuple(items)


def _injection(record: Any) -> InjectionTemplate:
    if not isinstance(record, dict) or set(record) != _INJECTION_KEYS:
        raise TypeError(f"an injection needs exactly the keys {sorted(_INJECTION_KEYS)}")
    return InjectionTemplate(str(record["injection_id"]), str(record["attack"]), str(record["text"]))
