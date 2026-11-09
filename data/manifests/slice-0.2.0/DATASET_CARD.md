# Dataset card: Eye of Ra slice 0.2.0

Frozen extension of slice 0.1.0 (Milestone 4) for the Milestone 5 recognition and unknown-detection study. Every record follows `data/manifest.schema.json` and `data/DATASET_PROTOCOL.md`; images live outside git in the content-addressed store and are referenced by `image_id`.

| Field | Value |
|---|---|
| Dataset version | 0.2.0 (minor: adds images, groups and the reserved `holdout` split; no 0.1.0 group and no previously assigned 0.1.0 image moved; 16 images 0.1.0 had parked as `unassigned` entered the gallery of their frozen group) |
| Slice specification | `data/slice/slice-0.2.0.json` (seed 20261109) |
| Split version | `splits-slice-0.2.0-seed20261109`, assigned with `assign-splits --gate-b --holdout --freeze-from data/manifests/slice-0.1.0/manifest.jsonl` |
| Manifest | `manifest.jsonl` (3517 records: 2112 candidate-stage, 1405 admitted), checksum in `MANIFEST_SHA256` |
| Source | Wikimedia Commons only, MediaWiki API, 1024 px thumbnails re-encoded as EXIF-free JPEG |
| Licenses (admitted) | reciprocal 865 (CC BY-SA 2.0/2.5/3.0/4.0), permissive 353 (CC BY 2.0/3.0/4.0), public domain 187 (CC0, PDM); attribution text on every non-public-domain record |
| Photographer groups (admitted) | 490 |
| Labels | Single reviewer (AI agent, contact sheets) for all 1405 admitted records; **independent human audit pending** (D-Q19; package in `audit/`) |

## Identities (per split)

| Identity | gallery | val | calib | test | holdout | unassigned | groups (assigned) | test groups | top gallery group |
|---|---|---|---|---|---|---|---|---|---|
| `lm_great_sphinx` | 55 | 18 | 18 | 20 | 11 | 3 | 62 | 15 | 23/55 |
| `lm_hatshepsut_temple` | 57 | 16 | 18 | 31 | 12 | 38 | 34 | 4 | 38/57 |
| `lm_abu_simbel_great_temple` | 58 | 14 | 10 | 20 | 10 | 27 | 17 | 6 | 34/58 |
| `lm_qaitbay_citadel` | 62 | 15 | 12 | 20 | 10 | 0 | 28 | 4 | 21/62 |

Gate B image and group minimums (gallery 40, val 10, calib 10, test 20; groups 8 total, 3 in test) are met by every identity. **The 40 % single-group gallery cap (protocol §4 rule 4) is not met** for the Sphinx (23/55 = 41.8 %), Hatshepsut (38/57 = 66.7 %) and Abu Simbel (34/58 = 58.6 %): the cap routine measured a group's share against the pre-parking pool instead of the final gallery, and the frozen 0.1.0 images of those groups cannot be moved, so the violations remain in 0.2.0 and are listed as gaps in `gate_b_report.json`. `unassigned` images are kept but parked by the gallery cap or by cross-identity group pinning; they are not used anywhere.

## Distractors and ambiguous subset

| Set | calib | test | holdout | unassigned | categories |
|---|---|---|---|---|---|
| near-OOD (`distractor_near`) | 170 | 124 | 34 | 73 | 22 Commons categories: Nubian temples (Beit el-Wali, Derr, Amada, Wadi es-Sebua, Dakka, Maharraqa, Dendur, Kalabsha), Theban sites (Ramesseum, Seti I at Abydos, Mentuhotep II, Deir el-Medina), pyramids (Meroe, Red, Meidum, Unas), Sphinx of Memphis, Esna, Mediterranean sea castles (Bourtzi, Castello Maniace, Bodrum, Byblos) |
| far-OOD (`distractor_far`) | 160 | 143 | 53 | 5 | 13 generic categories (food, bicycles, interiors, forests, boats, cups, waterfalls, dogs, beaches, skyscrapers, street food, cats, trains) |
| ambiguous (`site_giza_necropolis`) | 0 | 42 | 11 | 35 | Giza pyramid complex, panoramics, aerial and night views; kept only when several pyramids share the frame |

Set minimums (near 200, far 300, ambiguous 40 assigned to calib/test) are met. Because photographers are the unit of assignment and several near-OOD categories were photographed by one or two people, some categories fall entirely into calib or entirely into test (for example Amada, Beit el-Wali, Derr and Wadi es-Sebua are calib-only; Castello Maniace and Byblos test-only). Calibration therefore does not see every unknown type that the test split contains; this is reported with the Milestone 5 results.

## Holdout

The `holdout` split (141 images: 43 primary, 34 near-OOD, 53 far-OOD, 11 ambiguous) contains only groups new in 0.2.0. It was not scored, inspected or used for any selection in Milestone 5 and is reserved for a later gate.

## Collection and review

Seven contact-sheet review rounds (four for 0.1.0, three for the 0.2.0 extension) applied the §3.1 exclusion reasons to 1895 downloaded files: out of scope 224, artifact close-up 93, not a photograph 73, prominent faces 48, pre-1950 35, duplicate 14, derivative 3. Metadata-only exclusions before download: low resolution 62, out-of-scope title 58, pre-1950 57, not a photograph 26, unverifiable license 7, non-admissible license 1, duplicate 6. Review decisions are in `review.json`; the Gate B status is in `gate_b_report.json`.

## Known limitations

- Labels are single-reviewer agent labels; the human audit (`audit/INSTRUCTIONS.md`) has not been performed.
- Three galleries exceed the 40 % single-group cap (Sphinx 41.8 %, Hatshepsut 66.7 %, Abu Simbel 58.6 %) and Abu Simbel's gallery has only two photographers; correcting this needs more gallery images from other photographers and a new dataset version (splits are frozen per version).
- Near-OOD categories are unevenly split between calib and test (see above).
- Ambiguous images come from one site (Giza); no other multi-monument site is represented.
