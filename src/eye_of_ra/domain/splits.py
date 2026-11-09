"""Source-grouped split assignment (DATASET_PROTOCOL.md §4); the unit is the photographer group."""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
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
    keep_first: Collection[str] = (),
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
            candidate = _assign_once(
                order, fixed, groups, shares, min_groups or {}, minimum_images or {}, keep_first
            )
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
    minimum_images: Mapping[Split, int],
    keep_first: Collection[str] = (),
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
    _repair_minimum_images(assigned, groups, minimum_images, min_groups, locked)
    result: dict[str, Split] = {}
    for split, group_ids in assigned.items():
        for group_id in group_ids:
            for key in groups[group_id]:
                result[key] = split
    _apply_gallery_cap(result, groups, assigned.get(Split.GALLERY, []), keep_first)
    return result


def gallery_cap_sizes(sizes: Sequence[int], floors: Sequence[int] | None = None) -> tuple[list[int], int]:
    """Images each gallery group may keep so that no group supplies more than ``GALLERY_GROUP_CAP`` of the
    *final* gallery (§4 rule 4). The cap is ``int(share x final total)`` and the total shrinks as groups are
    trimmed, so the answer is the fixed point of that recurrence; measuring the share against the pre-trim
    total, as earlier versions did, left a dominant group at up to two thirds of the gallery. ``floors`` are
    images a group must keep (those a previous dataset version already placed, rule 7); a floor above the
    cap is a violation the caller must report. With fewer than three groups no trimming can satisfy the rule
    (two groups cannot both stay at or below 40 %), so nothing is trimmed and the caller reports the
    concentration instead of emptying the gallery. Returns the sizes to keep and the cap they were held to."""
    current = list(sizes)
    kept = list(floors) if floors is not None else [0] * len(current)
    if len(current) < 3:  # noqa: PLR2004 - three groups is the smallest set that can satisfy a 40 % cap
        return current, int(GALLERY_GROUP_CAP * sum(current))
    while True:
        cap = int(GALLERY_GROUP_CAP * sum(current))
        proposed = [max(floor, min(size, cap)) for size, floor in zip(current, kept, strict=True)]
        if proposed == current:
            return current, cap
        current = proposed


def _effective_count(split: Split, group_ids: Sequence[str], groups: Mapping[str, list[str]]) -> int:
    """Images a split will hold after the gallery cap (§4 rule 4) is applied."""
    sizes = [len(groups[group_id]) for group_id in group_ids]
    if split is not Split.GALLERY:
        return sum(sizes)
    return sum(gallery_cap_sizes(sizes)[0])


def _repair_minimum_images(
    assigned: dict[Split, list[str]],
    groups: Mapping[str, list[str]],
    minimum_images: Mapping[Split, int],
    min_groups: Mapping[Split, int],
    locked: set[str],
) -> None:
    """Move movable groups into splits that are below their image minimum, taking them from splits that
    stay above their own image and group minimums. A pinned (locked) group never moves; a gallery group
    counts after the 40% cap, so a dominant pinned photographer cannot satisfy the gallery minimum alone."""
    for _ in range(len(groups)):
        counts = {split: _effective_count(split, ids, groups) for split, ids in assigned.items()}
        short = [
            (split, minimum - counts[split])
            for split, minimum in minimum_images.items()
            if counts[split] < minimum
        ]
        if not short:
            return
        split, gap = max(short, key=lambda item: item[1])
        best: tuple[tuple[int, int], Split, str] | None = None
        for donor_split, ids in assigned.items():
            if donor_split is split or len(ids) <= max(1, min_groups.get(donor_split, 0)):
                continue
            for group_id in ids:
                if group_id in locked:
                    continue
                remaining = [other for other in ids if other != group_id]
                if _effective_count(donor_split, remaining, groups) < minimum_images.get(donor_split, 0):
                    continue
                size = len(groups[group_id])
                key = (
                    (0, size) if size >= gap else (1, -size)
                )  # smallest group that closes the gap, else largest
                if best is None or key < best[0]:
                    best = (key, donor_split, group_id)
        if best is None:
            return
        _, donor_split, group_id = best
        assigned[donor_split].remove(group_id)
        assigned.setdefault(split, []).append(group_id)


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
    result: dict[str, Split],
    groups: Mapping[str, list[str]],
    gallery_groups: Sequence[str],
    keep_first: Collection[str] = (),
) -> None:
    """Park the surplus of an over-large gallery group (§4 rule 4) so that no group exceeds the cap of the
    gallery that remains (``gallery_cap_sizes``). Images named in ``keep_first`` (those a previous dataset
    version already placed) are never parked (rule 7); when they alone exceed the cap, the cap is exceeded
    and the application layer reports the violation (``SplitReport.gallery_cap_violations``)."""
    kept = set(keep_first)
    ordered = list(gallery_groups)
    sizes = [len(groups[group_id]) for group_id in ordered]
    floors = [sum(1 for key in groups[group_id] if key in kept) for group_id in ordered]
    allowed, _cap = gallery_cap_sizes(sizes, floors)
    for group_id, keep in zip(ordered, allowed, strict=True):
        keys = sorted(groups[group_id], key=lambda key: (key not in kept, key))
        for key in keys[keep:]:
            result[key] = Split.UNASSIGNED


DISTRACTOR_SHARES: Final[Mapping[Split, float]] = {Split.CALIB: 0.5, Split.TEST: 0.5}


def assign_distractor_splits(
    items: Sequence[SplitItem],
    seed: int,
    pinned: Mapping[str, Split] | None = None,
    restarts: int = 1,
    shares: Mapping[Split, float] = DISTRACTOR_SHARES,
    keep_first: Collection[str] = (),
) -> dict[str, Split]:
    """Distractors go by group into calib and test (never gallery or val), or into the shares given (which
    may include holdout); a group pinned to gallery or val by an identity leaves its distractor images
    unassigned."""
    return assign_identity_splits(
        items, seed, shares=shares, pinned=pinned, restarts=restarts, keep_first=keep_first
    )
