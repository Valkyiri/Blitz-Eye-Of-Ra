"""Source-grouped split assignment (DATASET_PROTOCOL.md §4); the unit is the photographer group."""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.records import Split

DEFAULT_SHARES: Final[Mapping[Split, float]] = {
    Split.GALLERY: 0.50,
    Split.VAL: 0.15,
    Split.CALIB: 0.15,
    Split.TEST: 0.20,
}
GALLERY_GROUP_CAP: Final = 0.40
_SHARE_TOLERANCE: Final = 1e-9


@dataclass(frozen=True, slots=True)
class SplitItem:
    key: str
    group_id: str


def assign_identity_splits(
    items: Sequence[SplitItem],
    seed: int,
    shares: Mapping[Split, float] = DEFAULT_SHARES,
    min_groups: Mapping[Split, int] | None = None,
    pinned: Mapping[str, Split] | None = None,
    minimum_images: Mapping[Split, int] | None = None,
    restarts: int = 1,
) -> dict[str, Split]:
    """Greedy group assignment toward image-share targets, then minimum-group repair and the gallery cap.

    Deterministic for a given seed. Groups never straddle splits; surplus images of an over-large gallery
    group become ``unassigned``. ``pinned`` carries groups already placed for another identity (protocol
    §4 rule 1 holds across the whole dataset): they keep that split and are never moved by the repair step,
    and a group pinned to a split outside ``shares`` has its images here left ``unassigned``. With
    ``restarts`` > 1 the seeded shuffle is drawn that many times and the assignment with the smallest
    shortfall against ``minimum_images`` (then the fewest unassigned images, then the closest shares) wins.
    """
    if abs(sum(shares.values()) - 1.0) > _SHARE_TOLERANCE:
        raise DomainError("split shares must sum to 1")
    groups: dict[str, list[str]] = defaultdict(list)
    for item in items:
        groups[item.group_id].append(item.key)
    parked: dict[str, Split] = {}
    fixed: dict[Split, list[str]] = {split: [] for split in shares}
    free: list[str] = []
    for group_id in sorted(groups):
        pin = (pinned or {}).get(group_id)
        if pin is None:
            free.append(group_id)
        elif pin in shares:
            fixed[pin].append(group_id)
        else:
            for key in groups[group_id]:
                parked[key] = Split.UNASSIGNED
    rng = random.Random(seed)  # noqa: S311 - reproducible shuffling, not a security context
    best: tuple[tuple[int, int, float], dict[str, Split]] | None = None
    failure: DomainError | None = None
    for _ in range(max(1, restarts)):
        order = list(free)
        rng.shuffle(order)
        try:
            candidate = _assign_once(order, fixed, groups, shares, min_groups or {})
        except DomainError as error:
            failure = error
            continue
        candidate.update(parked)
        score = _score(candidate, shares, minimum_images or {})
        if best is None or score < best[0]:
            best = (score, candidate)
    if best is None:
        assert failure is not None  # noqa: S101 - the loop either produced a candidate or an error
        raise failure
    return best[1]


def _assign_once(
    order: Sequence[str],
    fixed: Mapping[Split, list[str]],
    groups: Mapping[str, list[str]],
    shares: Mapping[Split, float],
    min_groups: Mapping[Split, int],
) -> dict[str, Split]:
    assigned: dict[Split, list[str]] = {split: list(group_ids) for split, group_ids in fixed.items()}
    locked = {group_id for group_ids in fixed.values() for group_id in group_ids}
    counts = {
        split: sum(len(groups[group_id]) for group_id in group_ids) for split, group_ids in assigned.items()
    }
    total = sum(counts.values()) + sum(len(groups[group_id]) for group_id in order)
    for group_id in order:
        deficits = {split: shares[split] * total - counts[split] for split in shares}
        target = max(shares, key=lambda split: (deficits[split], shares[split]))
        assigned[target].append(group_id)
        counts[target] += len(groups[group_id])
    _repair_minimum_groups(assigned, groups, min_groups, locked)
    result: dict[str, Split] = {}
    for split, group_ids in assigned.items():
        for group_id in group_ids:
            for key in groups[group_id]:
                result[key] = split
    _apply_gallery_cap(result, groups, assigned.get(Split.GALLERY, []))
    return result


def _score(
    result: Mapping[str, Split], shares: Mapping[Split, float], minimum_images: Mapping[Split, int]
) -> tuple[int, int, float]:
    counts: dict[Split, int] = defaultdict(int)
    for split in result.values():
        counts[split] += 1
    placed = sum(count for split, count in counts.items() if split is not Split.UNASSIGNED)
    shortfall = sum(max(0, minimum - counts[split]) for split, minimum in minimum_images.items())
    deviation = sum(abs(counts[split] - share * placed) for split, share in shares.items())
    return shortfall, counts[Split.UNASSIGNED], deviation


def _repair_minimum_groups(
    assigned: dict[Split, list[str]],
    groups: Mapping[str, list[str]],
    min_groups: Mapping[Split, int],
    locked: set[str],
) -> None:
    """Move the smallest movable group from the best-stocked split until every minimum is met."""
    for split, minimum in min_groups.items():
        while len(assigned.get(split, [])) < minimum:
            donation = _donor(assigned, groups, min_groups, split, locked)
            if donation is None:
                raise DomainError(f"cannot reach {minimum} source groups for split {split.value}")
            donor_split, donor = donation
            assigned[donor_split].remove(donor)
            assigned.setdefault(split, []).append(donor)


def _donor(
    assigned: Mapping[Split, list[str]],
    groups: Mapping[str, list[str]],
    min_groups: Mapping[Split, int],
    target: Split,
    locked: set[str],
) -> tuple[Split, str] | None:
    candidates: list[tuple[int, str, Split]] = []
    for split, group_ids in assigned.items():
        if split is target:
            continue
        floor = max(1, min_groups.get(split, 0)) if split is Split.GALLERY else min_groups.get(split, 0)
        if len(group_ids) > floor and any(group_id not in locked for group_id in group_ids):
            candidates.append((len(group_ids), split.value, split))
    if not candidates:
        return None
    donor_split = max(candidates)[2]
    movable = [group_id for group_id in assigned[donor_split] if group_id not in locked]
    return donor_split, min(movable, key=lambda group_id: (len(groups[group_id]), group_id))


def _apply_gallery_cap(
    result: dict[str, Split], groups: Mapping[str, list[str]], gallery_groups: Sequence[str]
) -> None:
    gallery_total = sum(len(groups[group_id]) for group_id in gallery_groups)
    cap = int(GALLERY_GROUP_CAP * gallery_total)
    for group_id in gallery_groups:
        keys = sorted(groups[group_id])
        for key in keys[cap:] if len(keys) > cap else []:
            result[key] = Split.UNASSIGNED


def assign_distractor_splits(
    items: Sequence[SplitItem], seed: int, pinned: Mapping[str, Split] | None = None, restarts: int = 1
) -> dict[str, Split]:
    """Distractors go 50/50 by group into calib and test (never gallery or val); a group pinned to gallery
    or val by an identity leaves its distractor images unassigned."""
    return assign_identity_splits(
        items, seed, shares={Split.CALIB: 0.5, Split.TEST: 0.5}, pinned=pinned, restarts=restarts
    )
