"""User questions as untrusted input, and lexical support of a passage for a question (FR-7, NFR-6).

A question is normalised (NFC), stripped of control and format characters, whitespace-collapsed and bounded
in length; an empty question means "overview". Support is the share of the question's content tokens that
the passage contains: it tells the answer layer how much of the question a retrieved text actually addresses,
so citation presence alone never counts as factual support (Milestone 6 brief §5).
"""

from __future__ import annotations

import unicodedata
from typing import Final

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.text_normalization import tokenize

MAX_QUESTION_CHARS: Final = 500
PARTIAL_SUPPORT: Final = 0.3
STRONG_SUPPORT: Final = 0.6
_KEEP_WHITESPACE: Final = frozenset({" ", "\n", "\t"})


def sanitize_question(question: str | None, max_chars: int = MAX_QUESTION_CHARS) -> str | None:
    """NFC-normalised, control-free, whitespace-collapsed question, or ``None`` when nothing is left.
    Raises ``DomainError`` for questions longer than ``max_chars`` so callers reject rather than truncate."""
    if question is None:
        return None
    normalized = unicodedata.normalize("NFC", question)
    visible = "".join(
        ch for ch in normalized if ch in _KEEP_WHITESPACE or not unicodedata.category(ch).startswith("C")
    )
    collapsed = " ".join(visible.split())
    if not collapsed:
        return None
    if len(collapsed) > max_chars:
        raise DomainError(f"question exceeds {max_chars} characters")
    return collapsed


def support_score(question: str, passage: str) -> float:
    """Fraction of the question's distinct content tokens found in the passage (0 when the question has no
    content tokens). Stemmed and normalised on both sides."""
    wanted = set(tokenize(question))
    if not wanted:
        return 0.0
    present = set(tokenize(passage))
    return len(wanted & present) / len(wanted)


def support_level(score: float | None) -> str:
    if score is None:
        return "unscored"
    if score >= STRONG_SUPPORT:
        return "strong"
    if score >= PARTIAL_SUPPORT:
        return "partial"
    return "weak"
