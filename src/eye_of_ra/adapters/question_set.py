"""The retrieval evaluation question set on disk (``data/corpus/eval/questions-<version>.json``)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Final

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.retrieval_metrics import EvalQuestion

_REQUIRED_KEYS: Final = frozenset(
    {"question_id", "question", "landmark_id", "gold_chunk_ids", "category", "expected"}
)
_OPTIONAL_KEYS: Final = frozenset({"lang", "notes"})


class QuestionSetError(ValueError):
    """The question set file is missing, malformed or internally inconsistent."""


def load_question_set(path: Path) -> tuple[dict[str, Any], list[EvalQuestion]]:
    """(header without the questions, validated questions). Unknown keys, duplicate ids and inconsistent
    expectations are rejected."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise QuestionSetError(f"cannot read question set {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        raise QuestionSetError(f"question set {path} needs a 'questions' list")
    questions: list[EvalQuestion] = []
    seen: set[str] = set()
    for number, record in enumerate(data["questions"], start=1):
        if not isinstance(record, dict):
            raise QuestionSetError(f"{path}: question {number} must be an object")
        keys = set(record)
        if (missing := _REQUIRED_KEYS - keys) or (unknown := keys - _REQUIRED_KEYS - _OPTIONAL_KEYS):
            raise QuestionSetError(
                f"{path}: question {number}: missing {sorted(missing)}, unknown {sorted(unknown)}"
            )
        gold = record["gold_chunk_ids"]
        if not isinstance(gold, list) or not all(isinstance(item, str) for item in gold):
            raise QuestionSetError(f"{path}: question {number}: gold_chunk_ids must be a list of strings")
        try:
            question = EvalQuestion(
                question_id=str(record["question_id"]),
                question=str(record["question"]),
                landmark_id=None if record["landmark_id"] is None else str(record["landmark_id"]),
                gold_chunk_ids=tuple(gold),
                category=str(record["category"]),
                expected=str(record["expected"]),
                lang=str(record.get("lang", "en")),
                notes=str(record.get("notes", "")),
            )
        except DomainError as exc:
            raise QuestionSetError(f"{path}: {exc}") from exc
        if question.question_id in seen:
            raise QuestionSetError(f"{path}: duplicate question id {question.question_id}")
        seen.add(question.question_id)
        questions.append(question)
    header = {key: value for key, value in data.items() if key != "questions"}
    return header, questions


def question_set_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
