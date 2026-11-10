"""Multimodal fusion rules (D-004, Milestone 7 brief §4): what the typed evidence pack may say given a
recognition decision, and how uncertainty is surfaced.

Rules, in words:
1. The recognition decision is final. Text or metadata never upgrade an ``Unknown`` to an identification
   and never change the identified landmark.
2. Evidence of either stream is restricted to the identified landmark. A text passage that names another
   registry landmark is annotated (``related_landmark_ids``) and is not quoted unless the question itself
   asked about that landmark.
3. Uncertainty is explicit: a low calibrated confidence, a single-photographer evidence set, fewer than two
   supporting photographs, weak textual support and conflicting numbers each raise a flag.
4. An ``Unknown`` decision whose competing hypotheses all share one physical site yields a *site hint*
   (the site and the candidate monuments) and nothing else: no evidence item is attached to a monument the
   recognizer could not separate (ambiguous Giza case, D-015).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from typing import Final

from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.corpus import SourceScope
from eye_of_ra.domain.evidence import SiteHint, TextEvidence
from eye_of_ra.domain.recognition import Identified, RecognitionDecision, Unknown, UnknownReason

LOW_CONFIDENCE: Final = 0.5
"""Calibrated confidence below which an identification is flagged as low-confidence. Confidence is a monotone
rescaling of the decision score above its threshold (D-006, D-025), not a probability."""
LOW_CONFIDENCE_IDENTIFICATION: Final = "low_confidence_identification"
PASSAGE_NAMES_OTHER_LANDMARK: Final = "passage_names_other_landmark"
"""A returned passage names a registry landmark other than the identified one (a related monument)."""
SITE_LEVEL_HINT: Final = "site_level_hint"
"""The recognizer abstained between monuments of one site; the pack carries the site, not a monument."""
_MIN_COMPETITORS: Final = 2


__all__ = [
    "LOW_CONFIDENCE",
    "LOW_CONFIDENCE_IDENTIFICATION",
    "PASSAGE_NAMES_OTHER_LANDMARK",
    "SITE_LEVEL_HINT",
    "SiteHint",
    "annotate_related_landmarks",
    "confidence_flags",
    "ensure_related_annotation",
    "hypotheses_by_site",
    "quotable",
    "site_hint_for",
]


def site_hint_for(decision: RecognitionDecision, min_margin: float) -> SiteHint | None:
    """A site hint only for an ``Unknown`` with reason ``LOW_MARGIN`` whose hypotheses within ``min_margin``
    of the best score all share one site (at least two of them). Low-similarity abstentions get no hint: the
    image may show nothing in the registry."""
    if not isinstance(decision, Unknown) or decision.reason is not UnknownReason.LOW_MARGIN:
        return None
    if not decision.hypotheses:
        return None
    best = decision.hypotheses[0].score
    competitors = tuple(h for h in decision.hypotheses if best - h.score < min_margin and h.site_id)
    if len(competitors) < _MIN_COMPETITORS:
        return None
    sites = {hypothesis.site_id for hypothesis in competitors}
    if len(sites) != 1:
        return None
    return SiteHint(sites.pop(), competitors, decision.reason)


def annotate_related_landmarks(
    passages: Sequence[TextEvidence], landmark_id: str, aliases: AliasTable | None
) -> tuple[TextEvidence, ...]:
    """Copy of ``passages`` with ``related_landmark_ids`` set when a passage is *about* another registry
    landmark: it names one and either comes from a site- or mention-scoped document or does not name the
    identified landmark itself. A landmark-scoped passage that names its own monument and mentions another in
    passing (Karnak in the festival procession, Khufu as builder of the Great Pyramid) stays quotable. Empty
    when no alias table is available."""
    if aliases is None:
        return tuple(passages)
    annotated: list[TextEvidence] = []
    for passage in passages:
        detected = aliases.detect(passage.text)
        others = detected - {landmark_id}
        about_other = bool(others) and (
            passage.scope != SourceScope.LANDMARK.value or landmark_id not in detected
        )
        annotated.append(
            dataclasses.replace(passage, related_landmark_ids=tuple(sorted(others)) if about_other else ())
        )
    return tuple(annotated)


def ensure_related_annotation(
    passages: Sequence[TextEvidence], landmark_id: str, aliases: AliasTable | None
) -> tuple[TextEvidence, ...]:
    """``passages`` with related-landmark annotation, computed here when the fusion policy did not (the
    ``baseline`` policy leaves passages unannotated), so answer rules never depend on the fusion policy."""
    if aliases is None or any(item.related_landmark_ids for item in passages):
        return tuple(passages)
    return annotate_related_landmarks(passages, landmark_id, aliases)


def quotable(passage: TextEvidence, asked_about: Sequence[str] = ()) -> bool:
    """A passage may be quoted for the identified landmark unless it names another landmark the question did
    not ask about."""
    return not (set(passage.related_landmark_ids) - set(asked_about))


def confidence_flags(decision: Identified, low_confidence: float = LOW_CONFIDENCE) -> frozenset[str]:
    return frozenset({LOW_CONFIDENCE_IDENTIFICATION}) if decision.confidence < low_confidence else frozenset()


def hypotheses_by_site(decision: RecognitionDecision, sites: Mapping[str, str]) -> dict[str, list[str]]:
    """Diagnostic grouping of hypotheses by physical site (used by evaluation and reports)."""
    grouped: dict[str, list[str]] = {}
    for hypothesis in decision.hypotheses:
        grouped.setdefault(sites.get(hypothesis.landmark_id, hypothesis.site_id), []).append(
            hypothesis.landmark_id
        )
    return grouped
