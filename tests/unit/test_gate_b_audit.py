"""Gate B report and human-audit package on SYNTHETIC records."""

from __future__ import annotations

from typing import Any

from eye_of_ra.application.audit import (
    answer_template,
    answers_by_image_id,
    apply_disputes,
    audit_sample,
    instructions_markdown,
)
from eye_of_ra.application.gate_b import gate_b_report
from eye_of_ra.domain.agreement import agreement_report
from eye_of_ra.domain.slice import SliceLandmark, SliceSpec
from eye_of_ra.domain.taxonomy import LandmarkRegistry

SPEC = SliceSpec(
    slice_id="slice-test",
    dataset_version="0.9.0",
    seed=5,
    per_identity_target=10,
    landmarks=(SliceLandmark("lm_qaitbay_citadel", ("Category:Fort",), "Citadel of Qaitbay", "synthetic"),),
    distractors=(),
    ambiguous=(),
    title_exclusions=(),
    min_year=1950,
    min_side_px=512,
)


def _record(
    i: int, split: str, status: str, group: str, landmark: str | None = None, **extra: Any
) -> dict[str, Any]:
    return {
        "record_stage": "admitted",
        "image_id": f"img_{i:016x}",
        "split": split,
        "label_status": status,
        "landmark_id": landmark,
        "source_group_id": group,
        "license_class": "reciprocal",
        "attribution_text": "Someone, CC BY-SA 4.0",
        "labeler": "ai-agent:test",
        "view_type": "exterior_wide" if status in {"primary", "ambiguous"} else None,
        **extra,
    }


def _records(gallery_groups: int, gallery_per_group: int) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    n = 0
    for g in range(gallery_groups):
        for _ in range(gallery_per_group):
            n += 1
            records.append(_record(n, "gallery", "primary", f"g{g}", "lm_qaitbay_citadel"))
    for split, count in (("val", 10), ("calib", 10), ("test", 20), ("holdout", 4)):
        for k in range(count):
            n += 1
            records.append(_record(n, split, "primary", f"{split}-g{k % 4}", "lm_qaitbay_citadel"))
    for status, count in (("distractor_near", 12), ("distractor_far", 12), ("ambiguous", 6)):
        for k in range(count):
            n += 1
            records.append(_record(n, "test", status, f"{status}-g{k % 3}", distractor_category="Category:X"))
    return records


def test_gate_b_report_lists_every_gap_and_marks_the_human_audit_pending() -> None:
    records = _records(gallery_groups=2, gallery_per_group=15)
    report = gate_b_report(
        records,
        SPEC,
        validation_ok=True,
        issue_codes={},
        agreement=None,
        dataset_card_present=False,
        near_duplicates_excluded=0,
    )
    identity = report["identities"]["lm_qaitbay_citadel"]
    assert identity["images"] == {"gallery": 30, "val": 10, "calib": 10, "test": 20}
    assert identity["shortfalls"] == {"gallery": 10} and identity["holdout"] == 4
    assert identity["groups_test"] == 4 and identity["group_shortfalls"] == {"total": 0, "test": 0}
    assert identity["concentrated_gallery"] is True  # 15 of 30 from one group
    assert "lm_qaitbay_citadel: largest gallery group 15/30 = 50.0% exceeds the 40% cap" in report["gaps"]
    assert report["sets"]["distractor_near"]["shortfall"] == 188
    assert report["label_audit"]["status"] == "pending"
    assert any("gallery short by 10" in gap for gap in report["gaps"])
    assert "dataset card not published" in report["gaps"] and "human label audit pending" in report["gaps"]
    assert report["passes"] is False


def test_gate_b_fails_on_gallery_concentration_above_the_cap_and_accepts_exactly_40_percent() -> None:
    def report_for(top: int, others: int) -> dict[str, Any]:
        records = _records(gallery_groups=0, gallery_per_group=0)
        n = 5000
        for _ in range(top):
            n += 1
            records.append(_record(n, "gallery", "primary", "dominant", "lm_qaitbay_citadel"))
        for k in range(others):
            n += 1
            records.append(_record(n, "gallery", "primary", f"other{k % 6}", "lm_qaitbay_citadel"))
        return gate_b_report(
            records,
            SPEC,
            validation_ok=True,
            issue_codes={},
            agreement=None,
            dataset_card_present=True,
            near_duplicates_excluded=0,
        )

    exactly = report_for(top=16, others=24)  # 16/40 = 40.0 %
    assert exactly["identities"]["lm_qaitbay_citadel"]["concentrated_gallery"] is False
    assert not any("cap" in gap for gap in exactly["gaps"])
    above = report_for(top=17, others=24)  # 17/41 = 41.5 %
    assert above["identities"]["lm_qaitbay_citadel"]["concentrated_gallery"] is True
    assert "lm_qaitbay_citadel: largest gallery group 17/41 = 41.5% exceeds the 40% cap" in above["gaps"]
    assert above["passes"] is False


def test_gate_b_passes_only_when_every_requirement_is_met() -> None:
    records = _records(gallery_groups=5, gallery_per_group=8)
    big_sets = []
    n = 10_000
    for status, count in (("distractor_near", 200), ("distractor_far", 300), ("ambiguous", 40)):
        for k in range(count):
            n += 1
            big_sets.append(
                _record(
                    n,
                    "calib" if k % 2 else "test",
                    status,
                    f"{status}-G{k % 20}",
                    distractor_category="Category:Y",
                )
            )
    agreement = {
        "passes": True,
        "kappa": {"landmark_id": 0.9, "label_status": 0.85},
        "items": 40,
        "unanswered": [],
    }
    report = gate_b_report(
        records + big_sets,
        SPEC,
        validation_ok=True,
        issue_codes={"MAN-MIXED-VERSIONS": 1},
        agreement=agreement,
        dataset_card_present=True,
        near_duplicates_excluded=2,
    )
    assert report["gaps"] == [] and report["passes"] is True
    assert report["label_audit"]["status"] == "passed" and report["validation"]["leaks"] == {
        "MAN-GROUP-LEAK": 0,
        "MAN-SESSION-LEAK": 0,
    }
    failing = gate_b_report(
        records + big_sets,
        SPEC,
        validation_ok=False,
        issue_codes={"MAN-GROUP-LEAK": 1},
        agreement={"passes": False, "kappa": {}, "items": 40, "unanswered": []},
        dataset_card_present=True,
        near_duplicates_excluded=None,
    )
    assert {"manifest does not validate", "split leakage assertions fail", "human label audit failed"} <= set(
        failing["gaps"]
    )


def test_audit_sample_is_stratified_blind_and_deterministic(registry: LandmarkRegistry) -> None:
    records = _records(gallery_groups=3, gallery_per_group=10)
    sample = audit_sample(records, seed=7)
    again = audit_sample(records, seed=7)
    assert [row["image_id"] for row in sample] == [row["image_id"] for row in again]
    by_stratum: dict[str, int] = {}
    for row in sample:
        by_stratum[row["stratum"]] = by_stratum.get(row["stratum"], 0) + 1
    assert by_stratum["lm_qaitbay_citadel"] == 10  # max(10, ceil(0.1 * 74)) = 10
    assert by_stratum["distractor_near"] == 10 and by_stratum["ambiguous"] == 6  # capped at the stratum size
    assert [row["number"] for row in sample] == list(range(1, len(sample) + 1))
    template = answer_template(sample)
    assert set(template["answers"]) == {str(row["number"]) for row in sample}
    assert all(value["label_status"] is None for value in template["answers"].values())
    text = instructions_markdown(SPEC, registry, len(sample))
    assert "Citadel of Qaitbay" in text and "pending" in text and "sample_key.json" in text

    answers = {
        "labeler": "human-01",
        "answers": {
            "1": {"label_status": sample[0]["label_status"], "landmark_id": sample[0]["landmark_id"]},
            "2": {"label_status": "distractor_far", "landmark_id": None},
            "3": {"label_status": None},
        },
    }
    joined = answers_by_image_id(sample, answers)
    assert set(joined) == {sample[0]["image_id"], sample[1]["image_id"]}
    report = agreement_report(sample[:3], joined)
    assert report.items == 2 and report.unanswered == [sample[2]["image_id"]]
    changed = apply_disputes(records, report)
    disputed = [r for r in records if r.get("review_status") == "disputed"]
    assert changed == len(disputed) == len(report.disagreements)
