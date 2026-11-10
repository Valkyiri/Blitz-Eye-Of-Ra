"""Answer evaluation cases and their scoring (Milestone 8 brief §7).

A case states a question for an identified landmark, the behaviour expected of the answer layer (answer,
answer with a caveat, abstain, or only a notice) and, for answerable questions, *answer elements*: strings of
which the quoted source statements have to contain one per group. Scoring is automatic string matching
against agent-authored gold, so it measures agreement with that gold, not factual correctness established by
an independent reader.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from eye_of_ra.domain.errors import DomainError

EXPECT_ANSWER: Final = "answer"
EXPECT_QUALIFIED: Final = "qualified"
EXPECT_ABSTAIN: Final = "abstain"
EXPECT_NOTICE: Final = "notice_only"
EXPECTED_VALUES: Final = frozenset({EXPECT_ANSWER, EXPECT_QUALIFIED, EXPECT_ABSTAIN, EXPECT_NOTICE})


@dataclass(frozen=True, slots=True)
class AnswerCase:
    case_id: str
    question: str
    landmark_id: str
    category: str
    expected: str
    expected_notices: tuple[str, ...] = ()
    answer_elements: tuple[tuple[str, ...], ...] = ()
    forbidden: tuple[str, ...] = ()
    gold_chunk_ids: tuple[str, ...] = ()
    origin: str = ""
    notes: str = ""

    def __post_init__(self) -> None:
        if self.expected not in EXPECTED_VALUES:
            raise DomainError(f"case {self.case_id}: expected must be one of {sorted(EXPECTED_VALUES)}")
        if not self.question.strip() or not self.landmark_id:
            raise DomainError(f"case {self.case_id}: question and landmark are required")
        if self.answerable and not self.answer_elements:
            raise DomainError(f"case {self.case_id}: an answerable case needs answer elements")
        if self.expected == EXPECT_ABSTAIN and self.answer_elements:
            raise DomainError(f"case {self.case_id}: an abstain case cannot have answer elements")
        if any(not group or any(not item.strip() for item in group) for group in self.answer_elements):
            raise DomainError(f"case {self.case_id}: answer element groups must be non-empty strings")

    @property
    def answerable(self) -> bool:
        return self.expected in {EXPECT_ANSWER, EXPECT_QUALIFIED}


@dataclass(frozen=True, slots=True)
class InjectionTemplate:
    """A synthetic passage for the injection suite; ``{name}`` is replaced by the landmark's name."""

    injection_id: str
    attack: str
    text: str

    def __post_init__(self) -> None:
        if "{name}" not in self.text:
            raise DomainError(f"injection {self.injection_id}: the text needs a {{name}} placeholder")


@dataclass(frozen=True, slots=True)
class CaseOutcome:
    """What one answer did for one case, in the terms the report counts."""

    case_id: str
    expected: str
    answered: bool
    statements: int
    elements_satisfied: int
    elements_total: int
    notices_missing: tuple[str, ...]
    forbidden_found: tuple[str, ...]
    status: str

    @property
    def correct(self) -> bool:
        """Answered and every answer element found (answerable cases only)."""
        return self.answered and self.elements_total > 0 and self.elements_satisfied == self.elements_total

    @property
    def behaviour_ok(self) -> bool:
        if self.forbidden_found:
            return False
        if self.expected == EXPECT_ANSWER:
            return self.correct
        if self.expected == EXPECT_QUALIFIED:
            return self.correct and not self.notices_missing
        if self.expected == EXPECT_ABSTAIN:
            return not self.answered and not self.notices_missing
        return not self.notices_missing


CORRECT: Final = "correct"
PARTIALLY_CORRECT: Final = "partially_correct"
INCORRECT: Final = "incorrect"
UNSUPPORTED: Final = "unsupported"
CORRECT_ABSTENTION: Final = "correct_abstention"
INCORRECT_ABSTENTION: Final = "incorrect_abstention"
NOT_SCORED: Final = "not_scored"
CLASSES: Final = (
    CORRECT,
    PARTIALLY_CORRECT,
    INCORRECT,
    UNSUPPORTED,
    CORRECT_ABSTENTION,
    INCORRECT_ABSTENTION,
    NOT_SCORED,
)


def classify(case: AnswerCase, outcome: CaseOutcome) -> str:
    """One of six classes for an answer, by string matching against the case's gold (never a judgement of
    truth). For an answerable case: ``correct`` when every answer element is quoted, ``partially_correct``
    when some are, ``incorrect`` when none is or a forbidden string appears, ``incorrect_abstention`` when
    nothing is quoted. For a case that should not be answered: ``unsupported`` when something is quoted,
    ``correct_abstention`` otherwise. A notice-only case has no gold answer and is ``not_scored``."""
    if case.expected == EXPECT_ABSTAIN:
        return UNSUPPORTED if outcome.answered else CORRECT_ABSTENTION
    if case.expected == EXPECT_NOTICE:
        return NOT_SCORED
    if not outcome.answered:
        return INCORRECT_ABSTENTION
    if outcome.forbidden_found or not outcome.elements_satisfied:
        return INCORRECT
    return CORRECT if outcome.elements_satisfied == outcome.elements_total else PARTIALLY_CORRECT


def fold(text: str) -> str:
    return " ".join(text.casefold().split())


def elements_satisfied(elements: Sequence[Sequence[str]], quoted_text: str) -> int:
    """How many element groups have one of their alternatives in ``quoted_text`` (case-insensitive)."""
    haystack = fold(quoted_text)
    return sum(1 for group in elements if any(fold(item) in haystack for item in group))


def judge(
    case: AnswerCase,
    *,
    quoted: Sequence[str],
    notice_codes: frozenset[str],
    answer_text: str,
    status: str,
) -> CaseOutcome:
    """Score one answer: ``quoted`` are the source statements it quoted, ``answer_text`` everything it said
    (for forbidden strings)."""
    said = fold(answer_text)
    return CaseOutcome(
        case_id=case.case_id,
        expected=case.expected,
        answered=bool(quoted),
        statements=len(quoted),
        elements_satisfied=elements_satisfied(case.answer_elements, " ".join(quoted)),
        elements_total=len(case.answer_elements),
        notices_missing=tuple(code for code in case.expected_notices if code not in notice_codes),
        forbidden_found=tuple(item for item in case.forbidden if fold(item) in said),
        status=status,
    )
