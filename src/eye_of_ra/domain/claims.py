"""Heuristic claim extraction and conflict detection over corpus chunks.

Two kinds of checkable statements are extracted with regular expressions: physical measurements (height,
length, width in metres or feet, converted to metres) and construction dates (a year with an era marker in a
sentence that says built, constructed, completed, erected, commissioned, carved or founded). Chunks about the
same landmark whose values for one attribute disagree beyond a tolerance are reported as a ``Conflict``. The
detector is a reviewer's aid and a retrieval-time warning (``conflicting_evidence``), not a fact checker: it
flags disagreement between retrieved texts and never decides which text is right.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from eye_of_ra.domain.corpus import CorpusChunk

# A sentence ends at ., ! or ? followed by whitespace, except after the abbreviations c., ca., e.g. and i.e.
_SENTENCE_END: Final = re.compile(r"(?<=[.!?])(?<!\bc\.)(?<!\bca\.)(?<!\be\.g\.)(?<!\bi\.e\.)\s+")
_MEASURE: Final = re.compile(
    r"(?P<num>\d{1,4}(?:\.\d+)?)\s?(?P<unit>metres?|meters?|m|ft|feet|foot)(?![\w.])", re.IGNORECASE
)
_YEAR: Final = re.compile(r"(?<![\d.])(?P<num>\d{3,4})(?P<decade>s)?(?!\d)")
_ERA: Final = re.compile(r"\b(BCE?|AD|CE|AH)\b")
_ATTRIBUTE_WORDS: Final = {
    "height": ("high", "tall", "height", "rises", "rise"),
    "length": ("long", "length"),
    "width": ("wide", "width"),
}
_BUILT_WORDS: Final = ("built", "constructed", "completed", "erected", "commissioned", "carved", "founded")
_FEET_TO_METRES: Final = 0.3048
_CONTEXT_CHARS: Final = 60
_MAX_PLAUSIBLE_METRES: Final = 500.0
MEASURE_TOLERANCE: Final = 0.05
YEAR_TOLERANCE: Final = 100


@dataclass(frozen=True, slots=True)
class Claim:
    chunk_id: str
    landmark_id: str
    attribute: str
    value: float
    unit: str
    snippet: str


@dataclass(frozen=True, slots=True)
class Conflict:
    landmark_id: str
    attribute: str
    claims: tuple[Claim, ...]

    @property
    def spread(self) -> float:
        values = [claim.value for claim in self.claims]
        return max(values) - min(values)

    @property
    def chunk_ids(self) -> frozenset[str]:
        return frozenset(claim.chunk_id for claim in self.claims)


def extract_claims(chunk: CorpusChunk) -> list[Claim]:
    claims: list[Claim] = []
    for sentence in _SENTENCE_END.split(" ".join(chunk.text.split())):
        claims.extend(_measurements(chunk, sentence))
        claims.extend(_construction_years(chunk, sentence))
    return claims


def _measurements(chunk: CorpusChunk, sentence: str) -> list[Claim]:
    claims: list[Claim] = []
    lowered = sentence.lower()
    for match in _MEASURE.finditer(sentence):
        attribute = _nearest_attribute(lowered, match.start(), match.end())
        if attribute is None:
            continue
        value = float(match.group("num"))
        if match.group("unit").lower() in {"ft", "feet", "foot"}:
            value *= _FEET_TO_METRES
        if value <= 0 or value > _MAX_PLAUSIBLE_METRES:
            continue
        claims.append(Claim(chunk.chunk_id, chunk.landmark_id, attribute, round(value, 2), "m", sentence))
    return claims


def _nearest_attribute(lowered: str, start: int, end: int) -> str | None:
    """The attribute whose cue word lies closest to the measurement within ``_CONTEXT_CHARS``; ``73 m long,
    20 m high`` therefore yields a length and a height instead of two heights."""
    best: tuple[int, str] | None = None
    for name, words in _ATTRIBUTE_WORDS.items():
        for word in words:
            for found in re.finditer(r"(?<!\w)" + re.escape(word) + r"(?!\w)", lowered):
                distance = min(abs(found.start() - end), abs(start - found.end()))
                if distance <= _CONTEXT_CHARS and (best is None or distance < best[0]):
                    best = (distance, name)
    return best[1] if best else None


def _construction_years(chunk: CorpusChunk, sentence: str) -> list[Claim]:
    lowered = sentence.lower()
    if not any(_word_in(word, lowered) for word in _BUILT_WORDS):
        return []
    claims: list[Claim] = []
    for match in _YEAR.finditer(sentence):
        if match.group("decade"):
            continue  # "the 1960s" is a decade reference, not a construction year
        year = int(match.group("num"))
        era_match = _ERA.search(sentence, match.end())
        era = era_match.group(1).upper() if era_match else "CE"
        if era == "AH":
            continue  # Hijri years are not comparable with Gregorian ones
        value = float(-year if era.startswith("BC") else year)
        claims.append(Claim(chunk.chunk_id, chunk.landmark_id, "built", value, "year", sentence))
    return claims


def find_conflicts(
    claims: Iterable[Claim],
    *,
    measure_tolerance: float = MEASURE_TOLERANCE,
    year_tolerance: int = YEAR_TOLERANCE,
) -> list[Conflict]:
    """Claims about one landmark and attribute whose extreme values differ by more than the tolerance
    (relative for metres, absolute years for construction dates). One claim per chunk per attribute is kept
    (the first), so a chunk cannot conflict with itself."""
    grouped: dict[tuple[str, str], dict[str, Claim]] = defaultdict(dict)
    for claim in claims:
        grouped[(claim.landmark_id, claim.attribute)].setdefault(claim.chunk_id, claim)
    conflicts: list[Conflict] = []
    for (landmark_id, attribute), per_chunk in sorted(grouped.items()):
        values = sorted(per_chunk.values(), key=lambda claim: claim.value)
        if len(values) < 2:  # noqa: PLR2004 - a conflict needs two distinct sources
            continue
        low, high = values[0].value, values[-1].value
        if attribute == "built":
            disagree = high - low > year_tolerance
        else:
            disagree = high - low > measure_tolerance * max(abs(low), abs(high))
        if disagree:
            conflicts.append(Conflict(landmark_id, attribute, tuple(values)))
    return conflicts


def conflicts_among(conflicts: Iterable[Conflict], chunk_ids: Iterable[str]) -> list[Conflict]:
    """Conflicts among the retrieved chunks only: the recorded claims of ``chunk_ids`` re-checked against the
    tolerances, so two retrieved texts that agree within tolerance raise nothing."""
    wanted = set(chunk_ids)
    involved = [claim for conflict in conflicts for claim in conflict.claims if claim.chunk_id in wanted]
    return find_conflicts(involved)


def _word_in(word: str, text: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text) is not None
