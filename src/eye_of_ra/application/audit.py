"""Use case: the human label-audit package (DATASET_PROTOCOL.md §3.3, D-Q19).

A seeded stratified sample of admitted images (10% per identity and per distractor or ambiguous set, at least
10 each) is rendered as blind contact sheets; the labeller fills an answer template keyed by sheet number
only. The key that maps numbers to image ids and agent labels stays separate, and agreement is computed by
``audit-agreement`` once a real person has answered. Nothing here produces or implies a human label.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from typing import Any

from eye_of_ra.domain.agreement import AgreementReport
from eye_of_ra.domain.records import LabelStatus, RecordStage
from eye_of_ra.domain.slice import SliceSpec
from eye_of_ra.domain.taxonomy import LandmarkRegistry

SAMPLE_FRACTION = 0.10
SAMPLE_MINIMUM = 10


def audit_sample(
    records: Sequence[dict[str, Any]],
    seed: int,
    fraction: float = SAMPLE_FRACTION,
    minimum: int = SAMPLE_MINIMUM,
) -> list[dict[str, Any]]:
    """Stratified by identity (primary) and by label status (near, far, ambiguous); order shuffled with the
    seed so a labeller cannot infer the stratum from the sheet position."""
    rng = random.Random(seed)  # noqa: S311 - reproducible sampling, not a security context
    admitted = [r for r in records if r.get("record_stage") == RecordStage.ADMITTED.value]
    strata: dict[str, list[dict[str, Any]]] = {}
    for record in admitted:
        key = (
            record["landmark_id"]
            if record["label_status"] == LabelStatus.PRIMARY.value
            else record["label_status"]
        )
        strata.setdefault(str(key), []).append(record)
    chosen: list[dict[str, Any]] = []
    for stratum, members in sorted(strata.items()):
        ordered = sorted(members, key=lambda r: r["image_id"])
        size = min(len(ordered), max(minimum, math.ceil(fraction * len(ordered))))
        for record in rng.sample(ordered, size):
            chosen.append(
                {
                    "image_id": record["image_id"],
                    "stratum": stratum,
                    "landmark_id": record.get("landmark_id"),
                    "label_status": record["label_status"],
                    "view_type": record.get("view_type"),
                    "site_id": record.get("site_id"),
                }
            )
    rng.shuffle(chosen)
    for number, row in enumerate(chosen, start=1):
        row["number"] = number
    return chosen


def answer_template(sample: Sequence[dict[str, Any]]) -> dict[str, Any]:
    return {
        "labeler": "",
        "labeled_at": "",
        "instructions": "Fill label_status for every number; landmark_id only when label_status is primary.",
        "answers": {
            str(row["number"]): {
                "label_status": None,
                "landmark_id": None,
                "exclude_reason": None,
                "notes": "",
            }
            for row in sample
        },
    }


def answers_by_image_id(
    sample: Sequence[dict[str, Any]], answers: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Join the labeller's number-keyed answers with the key; blank answers are dropped."""
    by_number = {str(row["number"]): row["image_id"] for row in sample}
    joined: dict[str, dict[str, Any]] = {}
    for number, answer in dict(answers.get("answers", {})).items():
        image_id = by_number.get(str(number))
        if image_id is None or not answer or not answer.get("label_status"):
            continue
        landmark = (
            answer.get("landmark_id") if answer.get("label_status") == LabelStatus.PRIMARY.value else None
        )
        joined[image_id] = {"label_status": answer["label_status"], "landmark_id": landmark}
    return joined


def instructions_markdown(spec: SliceSpec, registry: LandmarkRegistry, sample_size: int) -> str:
    names = []
    for landmark_id in spec.landmark_ids:
        landmark = registry.landmark(landmark_id)
        names.append(f"- `{landmark_id}`: {landmark.name_en if landmark else landmark_id}")
    landmark_lines = "\n".join(names)
    return f"""# Human label audit: {spec.slice_id} (dataset {spec.dataset_version})

Status: **pending** until a real person completes `answers_template.json` and `eye-of-ra audit-agreement`
is run. All current labels were produced by one reviewer (an AI agent) on contact sheets; this audit is the
independent second labelling required by DATASET_PROTOCOL.md §3.3 (Cohen's kappa >= 0.80 on landmark_id,
>= 0.75 on label_status).

## What you get
- `artifacts/{spec.slice_id}/audit/sheet_NN.jpg`: {sample_size} numbered images, 12 per sheet, no labels
  shown.
- `answers_template.json`: one entry per number. Copy it to `answers.json`, fill `labeler` (a pseudonym) and
  `labeled_at` (YYYY-MM-DD), then every entry.
- Do not open `sample_key.json`; it holds the first reviewer's labels and is used only to compute agreement.

## How to label each image (DATASET_PROTOCOL.md §3.2, D-015)
Set `label_status` to exactly one of:
- `primary`: one monument from the list below is the evident photographic subject (largest, centred or
  in focus). Then set `landmark_id` to it. A pyramid behind the Sphinx does not change that the Sphinx is
  the subject.
- `ambiguous`: several in-set monuments share the frame with no single evident subject (for example a Giza
  skyline with two or more pyramids of similar prominence).
- `distractor_near`: a monument or lookalike that is not in the list (another temple, pyramid, fort, sphinx).
- `distractor_far`: no monument at all (food, animals, interiors, landscapes, vehicles).
If the image should not be in the dataset at all, keep the best-fitting `label_status` and put the reason in
`exclude_reason` using one of: `not_photograph`, `artifact_closeup`, `historic_pre_1950`, `derivative_work`,
`prominent_faces`, `out_of_scope`.

Identities in this slice:
{landmark_lines}

Label from the image alone. Do not look up file names or categories. Do not discuss images with the
first reviewer before you finish. Leave an entry blank only if the image is unreadable; blanks are reported,
not scored.

## Afterwards
Run `uv run eye-of-ra audit-agreement --spec data/slice/{spec.slice_id}.json --answers <answers.json>`.
It writes `agreement.json` with percent agreement, kappa per field and the list of disagreements. With
`--apply`, disagreeing records are marked `review_status: disputed` in the manifest until the two
reviewers resolve them by discussion (the resolution is then recorded in `review.json` and re-applied with
`apply-review`). The Gate B report (`eye-of-ra gate-b`) reads `agreement.json` and shows the audit as
passed only when both kappa thresholds are met.
"""


def apply_disputes(records: list[dict[str, Any]], report: AgreementReport) -> int:
    """Mark every disagreeing admitted record ``disputed`` (protocol §3.3); returns the count."""
    disputed_ids = {row["image_id"] for row in report.disagreements}
    count = 0
    for record in records:
        if (
            record.get("image_id") in disputed_ids
            and record.get("record_stage") == RecordStage.ADMITTED.value
        ):
            record["review_status"] = "disputed"
            count += 1
    return count
