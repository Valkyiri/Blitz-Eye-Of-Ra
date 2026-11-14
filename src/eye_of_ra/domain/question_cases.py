"""Development cases for questions in four languages (tourism product T2): what a question should be read as.

A case names a question, the language of the page it is asked on, the landmark of the photograph and the
expected reading (status, and where it matters the question type, dimension, days and landmarks named). Groups
ask one question in English, French, Spanish and Arabic, so that the answers can be compared with English. The
cases are development fixtures written by the agent that built the interpreter: they test behaviour, they are
not an independent measure of how well real visitors' questions are understood.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from eye_of_ra.domain.locales import SOURCE_LOCALE, Locale
from eye_of_ra.domain.question_language import InterpretationStatus, QuestionInterpretation

SUPPORTED: Final = "supported"
"""Category of the grouped questions: one supported question type asked in every language."""


@dataclass(frozen=True, slots=True)
class Expectation:
    status: InterpretationStatus
    intent: str | None = None
    dimension: str | None = None
    weekdays: tuple[int, ...] | None = None
    mentioned: tuple[str, ...] | None = None
    """``None``: not checked (the field was not given)."""


@dataclass(frozen=True, slots=True)
class QuestionCase:
    case_id: str
    locale: Locale
    landmark_id: str
    category: str
    question: str | None
    expect: Expectation
    group_id: str | None = None

    @property
    def english(self) -> bool:
        return self.locale is SOURCE_LOCALE


def mismatches(case: QuestionCase, reading: QuestionInterpretation) -> tuple[str, ...]:
    """The fields of the reading that differ from the case's expectation (empty when it is as expected)."""
    expect = case.expect
    wrong: list[str] = []
    if reading.status is not expect.status:
        wrong.append("status")
    if expect.intent is not None and (reading.intent.value if reading.intent else None) != expect.intent:
        wrong.append("intent")
    if expect.dimension is not None and reading.dimension != expect.dimension:
        wrong.append("dimension")
    if expect.weekdays is not None and reading.weekdays != expect.weekdays:
        wrong.append("weekdays")
    if expect.mentioned is not None and reading.mentioned != expect.mentioned:
        wrong.append("mentioned")
    return tuple(wrong)
