# Dataset Protocol — Collection, Labelling, Splitting, Leakage Control, Evaluation

**Status:** Milestone 2 specification, provisional until Gate A review · **Updated:** 2026-11-09
**Governs:** [landmarks.json](landmarks.json) (registry), [manifest.schema.json](manifest.schema.json) (record format), [DATA_SOURCE_INVENTORY.md](DATA_SOURCE_INVENTORY.md) (sources). Implements PROJECT_SPEC.md §2.3 labelling rules, D-005, D-008, D-011, D-015, D-016. No data has been collected under this protocol yet.

## 1. Principles

1. Metadata first: every candidate image is listed, license-checked and grouped before any pixel is downloaded.
2. Source-disjoint by construction: the photographer or uploader is the unit of splitting; no group appears in two splits.
3. Nothing enters gallery or test without a human label.
4. Every number reported about the dataset is reproducible from the committed manifest and a recorded seed.
5. Simplest sufficient tooling (D-016): hashes and a perceptual hash first; embedding checks only at Milestone 5.

## 2. Collection procedure (metadata first)

| Step | Action | Output |
|---|---|---|
| C1 | For each shortlisted identity, enumerate the registry's Commons category plus an allowlist of subcategories chosen by hand (exclude artifact, manuscript, map, and "by year" batch categories unless they hold building photos). | Candidate records (`record_stage: candidate`, `candidate_id` from source and item id) with Commons page id, title, upload date, uploader, `extmetadata` (license, artist, credit, date) and the exact `license_raw` string. No pixels. |
| C2 | License classification through the table in §2.1 only, never by hand: `license_raw` → `license`, `license_class`. Admissible classes: `public_domain`, `permissive` (CC BY), `reciprocal` (CC BY-SA, with a license review reference). NC, ND, GFDL-only (D-018), other incompatible, and unreadable strings receive a non-admissible class and are recorded as `excluded` with `license_excluded` or `license_unverified`; the schema refuses such records at the admitted stage. | License census per identity (100% of candidates classified). |
| C3 | Group assignment: `source_group_id = "<source>:<normalized author>"`. Normalization: strip markup, lowercase, collapse whitespace, map "Images by X/…" batch categories to author X; fall back to uploader username when `Artist` is empty. `session_id = <source_group_id>:<capture or upload date>`. | Group and session ids for every candidate. |
| C4 | Download individually (serial, ≤ 1 request/s, descriptive User-Agent), originals or the largest rendition ≥ 1024 px on the long side; compute `sha256`, `phash`, dimensions, mime; strip GPS and personal EXIF; keep capture date. Only after this step may a record become `record_stage: admitted`, with `image_id` derived from the hash. | Files stored outside git under `<store>/<image_id[4:6]>/<image_id>.<ext>`; admitted records with `split: unassigned`. Files rejected in C5 stay candidate records with `label_status: excluded` and keep their hash fields for audit. |
| C5 | Labelling (§3) by a human; images failing quality rules become `excluded`. | Labelled manifest. |
| C6 | Deduplication and leakage checks (§5), then split assignment (§4). | Frozen manifest with `split_version`. |
| C7 | Dataset card and leak report written to `reports/`. | Gate B evidence. |

Milestone 4 applies C1–C7 to 3–5 identities on real images with the M4 minimums (§6); Milestone 5 applies them to the full shortlist. Flickr and GLDv2 items follow the same steps only after the separate review required by D-018 (D-Q15); self-collected images enter at C4 with `source: self_collected` and the photographer as the group. The sourcing policy (D-018) authorizes the channels and license classes, not collection itself: each collection run starts under its milestone's go-ahead, and no bulk collection is authorized before Milestone 4.

### 2.1 License classification table

`license_class` is assigned only by this table (implemented in `src/eye_of_ra/domain/licensing.py`, table version `2026-11-09.1`). Matching is exact after normalisation (whitespace collapsed, case-folded) against the documented terms below; nothing is inferred from substrings, so negated or qualified strings such as `Not public domain` or `CC BY 4.0 - restrictions apply` are `unknown`. A string is split into parts only on the documented separators `/`, `,`, `;`, `&`, `|` and the words `or` / `and`; every part must be a documented term or the whole string is `unknown`. If any part is an NC or ND term the whole string is `excluded_nc_nd`; otherwise the most permissive admissible part wins (public domain over CC BY over CC BY-SA, then the highest version), which is how dual-licensed files (e.g., `GFDL / CC BY-SA 3.0`) resolve. The full raw string is always kept in `license_raw`. The table is versioned with the protocol; additions require a review note.

| Documented `license_raw` term (exact, after normalisation) | `license` | `license_class` | `obligations` | Admissible |
|---|---|---|---|---|
| `Public domain`, `Public Domain Mark`, `Public Domain Mark 1.0`, `PDM-1.0`, `PDM-owner`, `PD-US`, `PD-old`, `PD-art`, `PD-self`, `PD-author`, `No known copyright restrictions` | `PDM-1.0` | `public_domain` | none | yes |
| `CC0`, `CC0 1.0`, `CC0-1.0`, `CC0 1.0 Universal` | `CC0-1.0` | `public_domain` | none | yes |
| `CC BY <v>` or `CC-BY-<v>`, v in 1.0 / 2.0 / 2.5 / 3.0 / 4.0, optional two-letter jurisdiction (`CC BY 2.0 fr`); no other words | `CC-BY-<v>` | `permissive` | attribution, link_license, indicate_changes (4.0) | yes |
| `CC BY-SA <v>` or `CC-BY-SA-<v>`, same versions and jurisdiction rule | `CC-BY-SA-<v>` | `reciprocal` | attribution, share_alike, link_license, indicate_changes (4.0) | yes, with `license_review_ref` (D-018, D-Q15) |
| `GFDL`, `GFDL 1.2`, `GFDL-1.2`, `GFDL 1.3`, `GFDL-1.3` with no admissible CC part | `GFDL-1.x` | `excluded_gfdl_only` | — | no (D-018, initial exclusion) |
| `CC BY-NC`, `CC BY-ND`, `CC BY-NC-SA`, `CC BY-NC-ND` with a version, alone or as any part of a multi-part string | — | `excluded_nc_nd` | — | no |
| Negated, qualified or contradictory strings (`Not public domain`, `Copyrighted, not public domain`, `Not CC0; all rights reserved`, `CC BY 4.0 - restrictions apply`, `Public domain; also CC BY-SA 3.0`) | — | `unknown` | — | no (`license_unverified`) |
| `Copyrighted free use`, `Attribution` (generic), `FAL`, other free licenses, versions outside the list | — | `unknown` until a reviewer adds a table row | — | no until mapped |
| empty, `UNREADABLE`, separators only, unparsable | — | `unknown` | — | no (`license_unverified`) |

## 3. Labelling guideline

### 3.1 Admission and exclusion

| Exclusion reason | Rule |
|---|---|
| `not_photograph` | Maps, plans, drawings, engravings, paintings, 3D renders, screenshots, collages. |
| `historic_pre_1950` | Photographs evidently taken before 1950 (sepia, archival captions, vanished features). Kept out because they do not represent the current monument or tourist conditions. |
| `artifact_closeup` | Museum objects, papyri, statues in galleries, reliefs cropped so that the monument context is absent. Exception: in-situ details listed per identity in the labelling guideline (e.g., Dendera ceiling, Abu Simbel colossi faces) are admitted as `view_type: detail`. |
| `derivative_work` | Heavy edits, HDR composites with visible artifacts, collages, text overlays. |
| `low_resolution` | Shorter side < 256 px. |
| `duplicate` | Exact or near-duplicate of an already admitted image (§5). |
| `prominent_faces` | An identifiable face occupies more than about 5% of the frame or is the evident subject. Incidental crowds are allowed and tagged `crowd`. |
| `license_unverified` / `license_excluded` | From C2. |
| `out_of_scope` | Wrong monument, wrong site, or content unrelated to the category. |

### 3.2 Labels

- **Primary identity** (D-015 rule 1): the monument that is the evident photographic subject (largest, centred, or in focus). Exactly one per image.
- **Ambiguous** (rule 2): no single evident subject within an in-set site. Label `ambiguous` with `site_id`. Examples: Giza skyline with two or more pyramids of similar prominence; both Abu Simbel facades; Sultan Hassan and Al-Rifa'i equally prominent (site `site_islamic_cairo`). Karnak wide views are not ambiguous: one identity covers the complex.
- **Distractor** (rule 3): landmark absent or unrecognizably small, or an out-of-set monument. `distractor_near` for monuments and lookalikes (inventory §4); `distractor_far` for unrelated scenes.
- **View type**: `exterior_wide` (whole monument with surroundings), `facade` (one face fills most of the frame), `interior`, `detail` (in-situ element with context), `aerial`, `night`, `unknown`.
- **Conditions**: `crowd`, `occlusion`, `partial`, `low_light`, `weather`, `selfie`, `scaffolding`, `watermark`, `vehicle`. Used for stratified error analysis only.
- **Label confidence**: `certain` or `probable`; `probable` images never enter the gallery.

### 3.3 Label quality

A second labeller independently labels a random 10% of admitted images per identity (minimum 10). Agreement on `landmark_id` must reach Cohen's κ ≥ 0.80 and on `label_status` ≥ 0.75; disagreements are resolved by discussion and recorded as `disputed` until resolved. Failing identities are relabelled before Gate B.

## 4. Splits

| Split | Purpose | Contains |
|---|---|---|
| `gallery` | Reference images for retrieval and prototypes; may be used to fit a linear probe | Admitted primary images with `certain` labels only; `probable` labels and candidate records are refused by the schema |
| `val` | Model and hyper-parameter selection | Primary images; a small ambiguous subset for policy tuning |
| `calib` | Threshold calibration for abstention (D-006) | Primary images plus half of the distractors |
| `test` | Frozen evaluation | Primary images, the ambiguous subset, the other half of the distractors |
| `holdout` | Frozen evaluation reserved for a later gate (added with dataset 0.2.0, Milestone 5): never used for selection, calibration or interim reporting, so one evaluation set stays genuinely untouched after a milestone has published test numbers | New photographer groups only (primary, distractor and ambiguous); roughly 10% of new identity groups, 15% of new distractor groups, 20% of new ambiguous groups |

Rules:

1. Unit of assignment is `source_group_id`. All images of a group go to one split, **across the whole dataset**: a photographer who shot several identities, distractors or ambiguous scenes keeps the split of the first identity that placed the group. Identities are placed most-constrained first (fewest distinct groups). Distractor or ambiguous images of a group already pinned to a split those labels may not use (gallery or val) stay `unassigned`. Sessions are checked afterwards (§5.3).
2. Per identity, groups are shuffled with a recorded seed and assigned greedily to reach image-share targets of gallery 50%, val 15%, calib 15%, test 20%. The shuffle is drawn 32 times from the seed and the assignment with the smallest shortfall against the §6 minimums (then the fewest `unassigned` images, then the closest shares) is kept, so the result stays deterministic for the seed. The seed, protocol version and resulting assignment form `split_version`.
3. Minimum distinct groups per identity: test ≥ 3, val ≥ 2, calib ≥ 2, total ≥ 8. If unreachable, the identity fails Gate B (§6).
4. No single group may supply more than 40% of an identity's gallery images, measured on the gallery that remains after the surplus is parked (not on the pre-parking pool); the surplus is set to `unassigned` (kept for later releases). The cap can be unsatisfiable (fewer than three gallery groups, or images frozen by a previous version above the cap, rule 7); the assignment then parks nothing further, records the violation in the split report (`gallery_cap_violations`), and Gate B fails on it (§6).
5. Distractors are split by group 50/50 between `calib` and `test`; never in gallery or val. Near- and far-OOD are tracked separately.
6. Ambiguous images go to `test` (and up to 20% to `val`), never to gallery or calib.
7. Splits are frozen per dataset version. A new version may add groups to existing splits but never moves a group between splits: when a new version is assigned, every group already placed by the previous version is pinned to its split and only new groups are shuffled (`assign-splits --freeze-from <previous manifest>`); images the previous version placed are never parked by the gallery cap (they come first), while images the previous version left `unassigned` are free to be placed by the new version. Adding the reserved `holdout` split counts as a minor version because no existing assignment changes.

## 5. Near-duplicate and leakage prevention

### 5.1 Exact duplicates
`sha256` collision → keep one record, mark others `excluded: duplicate`.

### 5.2 Near-duplicates
64-bit `phash`; Hamming distance ≤ 8 defines a cluster. A cluster must sit entirely within one split; if its members' groups fall into different splits, the cluster members outside the gallery-side majority are `excluded: duplicate`. Commons "other versions" (crops, retouched copies) are caught here. At Milestone 5, an embedding check flags cross-split pairs with cosine similarity ≥ 0.95 for manual review; confirmed near-duplicates are excluded and the leak report is regenerated.

### 5.3 Source and session leakage
Assertion before freezing: no `source_group_id` appears in more than one split; no `session_id` appears in more than one split. Both assertions and the number of groups per identity per split are written to the leak report. A failing assertion blocks the freeze.

### 5.4 Category cross-membership
A Commons file categorized under two shortlisted identities is reviewed by hand; it receives one primary label or `ambiguous`.

## 6. Minimums and gates

| Quantity | M4 slice check (real images, per slice identity) | Gate B minimum (per identity) | Target |
|---|---|---|---|
| Gallery images (`certain`) | 20 | 40 | 60 |
| Val images | 5 | 10 | 15 |
| Calib images | 5 | 10 | 15 |
| Test images | 10 | 20 | 30 |
| Distinct groups, total / test | 4 / 2 | 8 / 3 | 12 / 4 |
| Near-OOD images (whole set) | 50 | 200 | 300 |
| Far-OOD images (whole set) | 50 | 300 | 500 |
| Ambiguous subset (whole set) | 10 | 40 | 80 |

**Gate A (before Milestone 3 starts, data readiness):** registry approved (identities, groups, ids); schema approved; this protocol approved; sourcing policy approved (D-018, approved 2026-11-09); D-Q14–D-Q16 assigned owners and target dates. No data required.

**Milestone 4 check (real data required):** the vertical slice runs on a small real dataset collected under this protocol for 3–5 identities meeting the M4 column above. Placeholder, synthetic, or unlabelled images do not satisfy the Milestone 4 acceptance check, and Milestone 4 numbers are recorded as the baseline to beat, never reported as benchmark results.

**Gate B (the dataset gate, before any model benchmarking in Milestone 5):** 100% of manifest records validate against the schema and pass the registry-aware checks (§9); license census complete with zero non-admissible classes at the admitted stage and attribution text for every non-public-domain record; per-identity minimums met or the identity dropped, merged, or moved to reserve; leak report with both §5.3 assertions passing and the near-duplicate report attached; label-audit κ thresholds met; distractor and ambiguous minimums met; dataset card published. Identities that fail are not evaluated and not counted in headline metrics.

A-4 (roughly 60 gallery and 30 test images per identity) is a feasibility assumption. Milestone 2 verified only metadata availability and license classes; usable-image sufficiency is verified per identity at Gate B, and for the slice identities at the Milestone 4 check, never earlier.

## 7. Versioning and reproducibility

- `dataset_version` follows semantic versioning: patch = label fixes, minor = added images or groups within existing splits, major = any split policy change.
- Manifests live at `data/manifests/<version>/manifest.jsonl` with a `MANIFEST_SHA256` file; images live outside git and are addressed by `image_id`.
- Each release records: protocol version, split seed, collection timestamps, Commons page ids and revision ids used, and the exclusion counts by reason.
- Re-collection from the manifest alone must reproduce byte-identical files (verified by `sha256`) or record the loss.
- DVC or a tracking server is adopted only if the file-based process proves unmanageable (D-012, D-016).

## 8. Evaluation protocol

### 8.1 Metrics

| Area | Metric | Definition | Reported on |
|---|---|---|---|
| Recognition | Top-1, top-5 accuracy; macro-F1 | Monument level; site level only for `site_level_metrics: true` sites; never region level | test (primary) |
| Confusable groups | Per-group confusion matrix; per-group accuracy; pairwise error rates | Groups from the registry | test |
| Ambiguous subset | Site-or-abstain accuracy | Correct if the output is the right physical site or `unknown` | test (ambiguous) |
| Visual retrieval | Recall@k (k = 1, 5, 10), mAP@10 | Against ground-truth identity for all primary test images, independent of the recognizer's decision | test |
| Text retrieval (M6) | Recall@5 of gold passage | With oracle landmark id and with predicted id, both reported | QA set |
| Unknown handling | False-acceptance rate at in-distribution false-rejection ≤ 5%; false-rejection rate; AUROC; risk–coverage curve | Separately for near-OOD and far-OOD; thresholds fitted on calib, reported on test | calib → test |
| Calibration | Expected calibration error; reliability diagram | On primary test images | test |
| Coverage dimensions | All of the above stratified by `view_type` and `conditions` | Where strata have ≥ 20 images | test |

### 8.2 Source-disjoint evaluation
Every report re-runs the §5.3 assertions on the exact manifest version evaluated and prints the number of groups per split. A report without a passing assertion is invalid.

### 8.3 Confidence intervals
Cluster bootstrap over `source_group_id` (resample groups with replacement, 1,000 resamples, 95% percentile intervals). Image-level bootstrap is also reported for comparison but the cluster interval is the headline. Metrics on strata with fewer than 20 images are shown without intervals and marked as indicative.

### 8.4 Reproducible reporting
Each evaluation writes `reports/<milestone>_<name>/` containing `metrics.json`, `report.md`, the config hash, `dataset_version`, `split_version`, manifest SHA-256, git commit, seeds, and the environment lock file hash. A re-run from a clean clone must reproduce metrics within the bootstrap interval (AC-16 logic applied early).

### 8.5 Oracle modes
Retrieval stages accept gold landmark ids so retrieval quality is measured apart from recognition errors (FR-10). Reports always show oracle and predicted variants side by side.

## 9. Manifest validation

Validation has two layers; both must pass at C2 (candidates), at C6 (freeze) and at Gate B, and the validator's report is written to `reports/`.

1. **Schema layer** (`manifest.schema.json`, JSON Schema 2020-12): record structure; the candidate/admitted stage rules (no `image_id`, split, or landmark label before download; SHA-256, dimensions, MIME, normalized license and split version mandatory once admitted); non-admissible license classes confined to excluded candidates; `probable` labels and non-primary records refused from the gallery; attribution and share-alike obligations by license class; a license review reference for admitted reciprocal records. The schema documents four valid and eleven invalid synthetic examples; the validator must accept all of the former and reject all of the latter before it is trusted on real data.
2. **Registry-aware layer** (manifest validator, built in Milestone 3 under FR-9; listed in the schema's `x-registry-validation`): `landmark_id` exists in `landmarks.json` with a shortlisted status, reserve identities appear only as `distractor_category`; `site_id` and `region_id` equal the registry values for the landmark; `license_raw` reproduces `license` and `license_class` through the §2.1 table, so a hand-set class is detected; each admitted record has a matching candidate record; `image_id` and `candidate_id` reproduce from the hashes; no group or session straddles splits (§5.3); near-OOD categories belong to the registry's confusable groups or reserve identities.

Until the Milestone 3 validator exists, the schema layer is the only automated check and the registry-aware layer is a specification.
