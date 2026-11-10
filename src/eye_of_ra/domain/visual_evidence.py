"""Visual evidence selection (FR-3, AC-6, D-004): from the gallery hits of the identified landmark, choose a
small set of reference photographs that is diverse across photographers, free of near-duplicates and backed
by valid provenance.

Three things are kept apart (Milestone 7 brief §3): *gallery matches* are whatever the index returned and
drive recognition; *supporting visual evidence* is the subset selected here, with provenance, that a reader
can check; *recognition confidence* is the calibrated decision score and is never derived from the number
or similarity of the evidence images.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from eye_of_ra.domain.evidence import ImageEvidence
from eye_of_ra.domain.recognition import GalleryHit
from eye_of_ra.domain.records import ViewType

NEAR_DUPLICATE_SIMILARITY: Final = 0.97
"""Cosine similarity at or above which two gallery embeddings count as the same photograph (13 of 6625
same-landmark gallery pairs in dataset 0.2.0, 11 of them from one photographer)."""
NEAR_DUPLICATE_HAMMING: Final = 8
"""Perceptual-hash Hamming distance at or below which two images count as the same photograph; the same
rule `assign-splits` applies across splits (D-019)."""
DEFAULT_MAX_PER_GROUP: Final = 2
_HASH_BITS: Final = 64

STALE_GALLERY_REFERENCE: Final = "stale_gallery_reference"
"""The index returned an image id that the manifest no longer lists as a gallery record."""
INVALID_IMAGE_METADATA: Final = "invalid_image_metadata"
"""A matching gallery image was excluded because its provenance failed validation at load time."""
NEAR_DUPLICATES_SUPPRESSED: Final = "near_duplicates_suppressed"
VISUAL_EVIDENCE_SINGLE_GROUP: Final = "visual_evidence_single_group"
"""Every supporting photograph comes from one photographer (source group)."""
WEAK_VISUAL_EVIDENCE: Final = "weak_visual_evidence"
"""Fewer than two supporting photographs survived selection."""
GROUP_CAP_RELAXED: Final = "visual_evidence_group_cap_relaxed"
"""The per-photographer cap had to be relaxed to reach ``k`` images (few photographers in the gallery)."""


class FusionPolicy(StrEnum):
    BASELINE = "baseline"
    """Milestone 4 behaviour: the first ``k`` gallery hits of the identified landmark, in rank order."""
    DIVERSE = "diverse"
    """Milestone 7: validity checks, near-duplicate suppression, photographer diversity, related-landmark
    annotation of text passages, confidence and site-level flags."""


@dataclass(frozen=True, slots=True)
class GalleryProvenance:
    """What the manifest records about one gallery image: identity, view, source, license, attribution,
    photographer group and perceptual hash."""

    image_id: str
    landmark_id: str
    view_type: ViewType
    source_url: str
    license: str
    attribution_text: str | None
    source_group_id: str = ""
    phash: str | None = None


@dataclass(frozen=True, slots=True)
class SuppressedDuplicate:
    image_id: str
    duplicate_of: str
    reason: str
    """``cosine`` (embedding similarity at or above the threshold) or ``phash`` (hash distance at or
    below)."""


@dataclass(frozen=True, slots=True)
class VisualSelection:
    evidence: tuple[ImageEvidence, ...]
    suppressed: tuple[SuppressedDuplicate, ...] = ()
    stale_ids: tuple[str, ...] = ()
    invalid_ids: tuple[str, ...] = ()
    flags: frozenset[str] = field(default_factory=frozenset)

    @property
    def distinct_groups(self) -> int:
        return len({item.source_group_id for item in self.evidence})


def hamming_distance(hash_a: str, hash_b: str) -> int | None:
    """Bit distance between two hexadecimal perceptual hashes, or ``None`` when either is malformed."""
    try:
        a, b = int(hash_a, 16), int(hash_b, 16)
    except (TypeError, ValueError):
        return None
    return bin(a ^ b).count("1") if max(a, b) < (1 << _HASH_BITS) else None


def evidence_from(hit: GalleryHit, provenance: GalleryProvenance, rank: int) -> ImageEvidence:
    return ImageEvidence(
        image_id=hit.image_id,
        landmark_id=hit.landmark_id,
        similarity=max(-1.0, min(1.0, hit.similarity)),
        view_type=provenance.view_type,
        source_url=provenance.source_url,
        license=provenance.license,
        attribution_text=provenance.attribution_text,
        source_group_id=provenance.source_group_id,
        rank=rank,
    )


def select_visual_evidence(
    hits: Sequence[GalleryHit],
    landmark_id: str,
    provenance: Mapping[str, GalleryProvenance],
    k: int,
    *,
    policy: FusionPolicy = FusionPolicy.DIVERSE,
    vectors: Mapping[str, Sequence[float]] | None = None,
    excluded_ids: Mapping[str, str] | None = None,
    max_per_group: int = DEFAULT_MAX_PER_GROUP,
    near_duplicate_similarity: float = NEAR_DUPLICATE_SIMILARITY,
    near_duplicate_hamming: int = NEAR_DUPLICATE_HAMMING,
) -> VisualSelection:
    """Supporting photographs for ``landmark_id`` from ranked ``hits``.

    Both policies skip hits whose image is not in ``provenance`` (stale index) or in ``excluded_ids``
    (invalid metadata) and record them. ``DIVERSE`` additionally drops near-duplicates of an already chosen
    image (embedding cosine or perceptual hash), takes at most ``max_per_group`` images per photographer in a
    first pass, and relaxes that cap only when fewer than ``k`` images were found, flagging the relaxation.
    """
    candidates: list[tuple[GalleryHit, GalleryProvenance, int]] = []
    stale: list[str] = []
    invalid: list[str] = []
    rank = 0
    for hit in hits:
        if hit.landmark_id != landmark_id:
            continue
        rank += 1
        if excluded_ids and hit.image_id in excluded_ids:
            invalid.append(hit.image_id)
            continue
        record = provenance.get(hit.image_id)
        if record is None:
            stale.append(hit.image_id)
            continue
        candidates.append((hit, record, rank))
    flags: set[str] = set()
    if stale:
        flags.add(STALE_GALLERY_REFERENCE)
    if invalid:
        flags.add(INVALID_IMAGE_METADATA)
    if policy is FusionPolicy.BASELINE:
        first = candidates[:k]
        return VisualSelection(
            tuple(evidence_from(hit, record, rank) for hit, record, rank in first),
            (),
            tuple(stale),
            tuple(invalid),
            frozenset(flags),
        )

    kept: list[tuple[GalleryHit, GalleryProvenance, int]] = []
    suppressed: list[SuppressedDuplicate] = []
    for hit, record, rank in candidates:
        duplicate = _duplicate_of(
            hit, record, kept, vectors, near_duplicate_similarity, near_duplicate_hamming
        )
        if duplicate is None:
            kept.append((hit, record, rank))
        else:
            suppressed.append(SuppressedDuplicate(hit.image_id, *duplicate))
    chosen: list[tuple[GalleryHit, GalleryProvenance, int]] = []
    per_group: dict[str, int] = {}
    for item in kept:
        group = item[1].source_group_id
        if per_group.get(group, 0) < max_per_group and len(chosen) < k:
            chosen.append(item)
            per_group[group] = per_group.get(group, 0) + 1
    if len(chosen) < k:
        remaining = [item for item in kept if item not in chosen]
        if remaining:
            flags.add(GROUP_CAP_RELAXED)
        chosen.extend(remaining[: k - len(chosen)])
        chosen.sort(key=lambda item: item[2])
    evidence = tuple(evidence_from(hit, record, rank) for hit, record, rank in chosen)
    if suppressed:
        flags.add(NEAR_DUPLICATES_SUPPRESSED)
    if len(evidence) < 2:  # noqa: PLR2004 - two independent photographs is the minimum for corroboration
        flags.add(WEAK_VISUAL_EVIDENCE)
    if evidence and len({item.source_group_id for item in evidence}) == 1:
        flags.add(VISUAL_EVIDENCE_SINGLE_GROUP)
    return VisualSelection(evidence, tuple(suppressed), tuple(stale), tuple(invalid), frozenset(flags))


def _duplicate_of(
    hit: GalleryHit,
    record: GalleryProvenance,
    kept: Sequence[tuple[GalleryHit, GalleryProvenance, int]],
    vectors: Mapping[str, Sequence[float]] | None,
    similarity_threshold: float,
    hamming_threshold: int,
) -> tuple[str, str] | None:
    vector = vectors.get(hit.image_id) if vectors else None
    for other, other_record, _ in kept:
        if record.phash and other_record.phash:
            distance = hamming_distance(record.phash, other_record.phash)
            if distance is not None and distance <= hamming_threshold:
                return other.image_id, "phash"
        other_vector = vectors.get(other.image_id) if vectors else None
        if (
            vector is not None
            and other_vector is not None
            and _cosine(vector, other_vector) >= similarity_threshold
        ):
            return other.image_id, "cosine"
    return None


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm_left = sum(a * a for a in left) ** 0.5
    norm_right = sum(b * b for b in right) ** 0.5
    return dot / (norm_left * norm_right) if norm_left and norm_right else 0.0
