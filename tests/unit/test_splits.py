"""Source-grouped split assignment (DATASET_PROTOCOL.md §4)."""

from __future__ import annotations

from collections import Counter

import pytest

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.records import Split
from eye_of_ra.domain.splits import SplitItem, assign_distractor_splits, assign_identity_splits


def _items(groups: dict[str, int]) -> list[SplitItem]:
    return [SplitItem(f"{group}-{n}", group) for group, size in groups.items() for n in range(size)]


def test_groups_never_straddle_splits_and_assignment_is_deterministic() -> None:
    items = _items({f"g{i}": 4 for i in range(12)})
    first = assign_identity_splits(items, seed=7)
    second = assign_identity_splits(items, seed=7)
    assert first == second
    by_group: dict[str, set[Split]] = {}
    for item in items:
        by_group.setdefault(item.group_id, set()).add(first[item.key])
    assert all(len(splits) == 1 for splits in by_group.values())
    counts = Counter(first.values())
    assert set(counts) <= {Split.GALLERY, Split.VAL, Split.CALIB, Split.TEST}
    assert counts[Split.GALLERY] >= counts[Split.TEST] >= counts[Split.VAL]


def test_minimum_groups_are_repaired_from_the_gallery() -> None:
    items = _items({"big": 30, "a": 1, "b": 1, "c": 1, "d": 1, "e": 1})
    result = assign_identity_splits(items, seed=1, min_groups={Split.TEST: 2, Split.VAL: 1, Split.CALIB: 1})
    groups_in = {split: {item.group_id for item in items if result[item.key] == split} for split in Split}
    assert len(groups_in[Split.TEST]) >= 2
    assert len(groups_in[Split.VAL]) >= 1 and len(groups_in[Split.CALIB]) >= 1
    assert groups_in[Split.GALLERY]


def test_gallery_cap_parks_surplus_images_of_a_dominant_group() -> None:
    items = _items({"dominant": 40, "x": 2, "y": 2, "z": 2})
    result = assign_identity_splits(items, seed=3)
    dominant_splits = Counter(result[item.key] for item in items if item.group_id == "dominant")
    if Split.GALLERY in dominant_splits:
        gallery_total = sum(1 for key, split in result.items() if split == Split.GALLERY)
        assert (
            dominant_splits[Split.GALLERY]
            <= int(0.4 * (gallery_total + dominant_splits[Split.UNASSIGNED])) + 1
        )
        assert dominant_splits[Split.UNASSIGNED] > 0


def test_impossible_minimum_groups_raise() -> None:
    with pytest.raises(DomainError, match="cannot reach"):
        assign_identity_splits(_items({"only": 5}), seed=1, min_groups={Split.TEST: 2})


def test_shares_must_sum_to_one() -> None:
    with pytest.raises(DomainError, match="sum to 1"):
        assign_identity_splits(_items({"g": 2}), seed=1, shares={Split.GALLERY: 0.5, Split.TEST: 0.3})


def test_distractors_only_go_to_calib_and_test() -> None:
    result = assign_distractor_splits(_items({f"d{i}": 3 for i in range(8)}), seed=5)
    assert set(result.values()) <= {Split.CALIB, Split.TEST}
    assert Split.CALIB in result.values() and Split.TEST in result.values()


def test_pinned_groups_keep_their_split_and_repair_never_moves_them() -> None:
    items = _items({"big": 30, "a": 4, "b": 4, "c": 4, "d": 4, "e": 4})
    result = assign_identity_splits(
        items,
        seed=1,
        min_groups={Split.TEST: 2, Split.VAL: 1, Split.CALIB: 1},
        pinned={"big": Split.TEST, "a": Split.VAL},
    )
    assert {result[item.key] for item in items if item.group_id == "big"} == {Split.TEST}
    assert result["a-0"] is Split.VAL
    groups_in = {split: {item.group_id for item in items if result[item.key] == split} for split in Split}
    assert len(groups_in[Split.TEST]) >= 2 and groups_in[Split.CALIB] and groups_in[Split.GALLERY]


def test_group_pinned_outside_the_allowed_splits_is_left_unassigned() -> None:
    items = _items({f"d{i}": 3 for i in range(6)})
    result = assign_distractor_splits(items, seed=5, pinned={"d0": Split.GALLERY, "d1": Split.TEST})
    assert {result[item.key] for item in items if item.group_id == "d0"} == {Split.UNASSIGNED}
    assert {result[item.key] for item in items if item.group_id == "d1"} == {Split.TEST}
    assert {result[item.key] for item in items if item.group_id not in {"d0", "d1"}} <= {
        Split.CALIB,
        Split.TEST,
    }


def test_locked_groups_cannot_satisfy_an_impossible_repair() -> None:
    with pytest.raises(DomainError, match="cannot reach"):
        assign_identity_splits(
            _items({"only": 5, "other": 5}),
            seed=1,
            min_groups={Split.TEST: 2},
            pinned={"only": Split.GALLERY},
        )


def test_restarts_pick_the_shuffle_that_meets_the_image_minimums() -> None:
    # One dominant group: in the gallery it is capped to 40%, so the minimums are only met when a shuffle
    # sends it to test and fills the gallery from the small groups.
    items = _items({"dominant": 44, **{f"s{i}": 5 for i in range(9)}})
    minimums = {Split.GALLERY: 20, Split.VAL: 5, Split.CALIB: 5, Split.TEST: 10}
    result = assign_identity_splits(
        items,
        seed=20261109,
        min_groups={Split.TEST: 2, Split.VAL: 1, Split.CALIB: 1},
        minimum_images=minimums,
        restarts=32,
    )
    counts = Counter(result.values())
    assert all(counts[split] >= minimum for split, minimum in minimums.items()), counts
    repeat = assign_identity_splits(
        items,
        seed=20261109,
        min_groups={Split.TEST: 2, Split.VAL: 1, Split.CALIB: 1},
        minimum_images=minimums,
        restarts=32,
    )
    assert repeat == result
