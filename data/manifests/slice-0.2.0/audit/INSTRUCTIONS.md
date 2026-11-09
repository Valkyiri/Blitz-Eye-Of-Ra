# Human label audit: slice-0.2.0 (dataset 0.2.0)

Status: **pending** until a real person completes `answers_template.json` and `eye-of-ra audit-agreement`
is run. All current labels were produced by one reviewer (an AI agent) on contact sheets; this audit is the
independent second labelling required by DATASET_PROTOCOL.md §3.3 (Cohen's kappa >= 0.80 on landmark_id,
>= 0.75 on label_status).

## What you get
- `artifacts/slice-0.2.0/audit/sheet_NN.jpg`: 145 numbered images, 12 per sheet, no labels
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
- `lm_great_sphinx`: Great Sphinx of Giza
- `lm_hatshepsut_temple`: Mortuary Temple of Hatshepsut
- `lm_abu_simbel_great_temple`: Great Temple of Abu Simbel
- `lm_qaitbay_citadel`: Citadel of Qaitbay

Label from the image alone. Do not look up file names or categories. Do not discuss images with the
first reviewer before you finish. Leave an entry blank only if the image is unreadable; blanks are reported,
not scored.

## Afterwards
Run `uv run eye-of-ra audit-agreement --spec data/slice/slice-0.2.0.json --answers <answers.json>`.
It writes `agreement.json` with percent agreement, kappa per field and the list of disagreements. With
`--apply`, disagreeing records are marked `review_status: disputed` in the manifest until the two
reviewers resolve them by discussion (the resolution is then recorded in `review.json` and re-applied with
`apply-review`). The Gate B report (`eye-of-ra gate-b`) reads `agreement.json` and shows the audit as
passed only when both kappa thresholds are met.
