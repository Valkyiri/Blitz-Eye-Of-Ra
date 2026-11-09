# Milestone 5 — Visual recognition and unknown detection (Gate B inside)

Date: 2026-11-09 · Repository `E:\Blitz Eye Of Ra`, remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git`, branch `main` at `163eff8` (Milestone 4, committed and pushed by the owner; CI reported green in the Milestone 5 brief) plus uncommitted Milestone 5 work. Nothing was committed or pushed. Machine: Windows 11 Pro, CPU only (PyTorch 2.15.0 CPU, 14 threads), Python 3.13.9, uv 0.12.3, timm 1.0.31. Every number below comes from a command run in this session; the commands are listed in §3 and the raw outputs are in the git-ignored `artifacts/slice-0.2.0/` JSON and log files named in each section.

**Summary.** Dataset 0.2.0 extends the Milestone 4 slice to 1405 admitted Wikimedia Commons images as a frozen extension (no 0.1.0 group and no previously assigned 0.1.0 image moved; 16 images 0.1.0 had parked as `unassigned` entered the gallery) with a reserved `holdout` split, and meets the per-identity image and group minimums, the distractor-set minimums and the license census. Gate B is **not met** on four gaps: three galleries exceed the 40 % single-group cap (Sphinx 41.8 %, Hatshepsut 66.7 %, Abu Simbel 58.6 %; found by the independent review, §9) and the human label audit (D-Q19) has no answers — a 145-image blind package is built and waiting. Eighty recognizer × encoder × abstention-score candidates were fitted on the gallery and compared on the val and calib splits under a selection rule fixed in code beforehand. The rule chose DINOv2 ViT-S/14 at 448 px with nearest-neighbour search and a combined similarity-plus-margin score (calib near-OOD false acceptance 0.082 vs 0.171 for the baseline). On the frozen test split, whose metrics were computed once for four pre-declared candidates (the selection code had also scored test images in memory without reporting or using them, §9), that choice did **not** lower near-OOD false accepts (34/124 vs 31/124), halved known rejections (9/91 vs 16/91) only by moving the operating point, had lower near-OOD AUROC (0.870 vs 0.912) and costs four times the encoder latency. The Milestone 4 recognizer and rule are therefore **retained** (D-016) and recalibrated on the 0.2.0 calib split; the calibration file now carries recognizer, rule, thresholds, encoder and dataset identifiers that `/v1/version` reports. All five quality checks, both manifest validations, the gated real-model tests and an end-to-end API run are green.

## 1. Gate B status, gaps and audit readiness

`uv run eye-of-ra gate-b --spec data/slice/slice-0.2.0.json` → `GATE B: NOT MET (4 gaps)` after the review correction (§9; the report first produced in this milestone said one gap because the concentration check never reached `gaps`); report in `data/manifests/slice-0.2.0/gate_b_report.json`. Requirements are DATASET_PROTOCOL.md §6; counts are assigned images (gallery, val, calib, test), never holdout or unassigned.

| Requirement (§6) | Minimum | Dataset 0.2.0 | Met |
|---|---|---|---|
| Gallery / val / calib / test per identity | 40 / 10 / 10 / 20 | Sphinx 55/18/18/20 · Hatshepsut 57/16/18/31 · Abu Simbel 58/14/10/20 · Qaitbay 62/15/12/20 | yes (4/4) |
| Photographer groups per identity, total / in test | 8 / 3 | Sphinx 62/15 · Hatshepsut 34/4 · Abu Simbel 17/6 · Qaitbay 28/4 | yes |
| Largest gallery group share (rule 4) | ≤ 40 % of the gallery | Sphinx 23/55 = 41.8 % · Hatshepsut 38/57 = 66.7 % · Abu Simbel 34/58 = 58.6 % · Qaitbay 21/62 = 33.9 % | **no** (3 of 4; the cap routine measured the share against the pre-parking pool, §9) |
| Near-OOD assigned (calib + test) | 200 | 294 (170 calib, 124 test) over 22 Commons categories | yes |
| Far-OOD assigned | 300 | 303 (160 calib, 143 test) over 13 categories | yes |
| Ambiguous assigned | 40 | 42 (test) from `site_giza_necropolis` | yes |
| License census | admissible classes only, attribution on every non-PD record | 865 reciprocal, 353 permissive, 187 public domain; 0 non-admissible; 0 missing attribution | yes |
| Manifest validates; no group or session leak | — | `RESULT: OK`, 3517 records; MAN-GROUP-LEAK / MAN-SESSION-LEAK none | yes |
| Dataset card | present | `data/manifests/slice-0.2.0/DATASET_CARD.md` | yes |
| Human label audit (§3.3) | second labeller, κ ≥ 0.80 (landmark) / ≥ 0.75 (label status) | **pending** — no human has labelled anything | **no** |

**Gap analysis.** Two kinds of gap remain. (1) Three galleries exceed the single-group cap: the cap routine computed `int(0.4 × pre-parking pool)`, so a dominant photographer kept 40 % of a pool inflated by its own surplus and ended at up to two thirds of the gallery that remained; in 0.2.0 the frozen 0.1.0 images of those photographers (rule 7) and the small number of other photographers make the cap unsatisfiable without new gallery images and a new dataset version, so the galleries are left as built and the violations are reported (§9). (2) The audit gap is procedural, not quantitative: every one of the 1405 admitted records was labelled by one reviewer, the AI agent, on 12-image contact sheets (`review.json`: `labeler = "ai-agent:claude-fable-5.1 (contact-sheet review, 2026-11-09)"`, 1895 decisions: 1419 keep, 476 exclude). Agent labels can never satisfy §3.3, and the Gate B report hard-codes that: the label-audit block reads an agreement file when one exists and otherwise reports `pending`. Two secondary limitations are recorded in the dataset card and matter for §4–§6: near-OOD categories are unevenly split between calib and test because the photographer group is the unit of assignment (Amada, Beit el-Wali, Derr and Wadi es-Sebua are calib-only; Castello Maniace and Byblos Castle test-only), and the ambiguous subset comes from one site (Giza).

**Audit package (ready to run, not run).** `uv run eye-of-ra audit-package --spec data/slice/slice-0.2.0.json` produced a stratified, seeded 10 % sample with at least 10 images per identity and label status: 145 images on 13 blind contact sheets (`artifacts/slice-0.2.0/audit/sheet_NN.jpg`, numbered, no labels shown), `data/manifests/slice-0.2.0/audit/sample_key.json` (first-reviewer labels, to be kept closed), `answers_template.json` (one entry per number: `label_status`, `landmark_id`, optional note; `labeler` pseudonym and date) and `INSTRUCTIONS.md` (the §3.2 / D-015 labelling rules in plain language, including the Sphinx-with-pyramid and Giza-skyline cases). `uv run eye-of-ra audit-agreement --spec ... --answers answers.json` computes Cohen's κ and percent agreement on `landmark_id` and `label_status`, applies the 0.80 / 0.75 thresholds, lists every disagreement with the image number, and reports unanswered entries; with `--apply` every disagreeing admitted record is marked `review_status: disputed` for third-party resolution (§3.3) and nothing else is changed. The κ code is covered by unit tests on synthetic answers only. A 70-image package for dataset 0.1.0 (`data/manifests/slice-0.1.0/audit/`) exists as well. **No human labels exist and none are claimed**; until a person answers, every result in this report is exploratory with respect to Gate B and no slice label counts toward it.

## 2. Dataset versions, composition and leakage safeguards

**Versions.** Slice 0.1.0 (Milestone 4: 1091 records, 423 admitted, 147 groups) is frozen. Dataset 0.2.0 (`data/slice/slice-0.2.0.json`, seed 20261109; split version `splits-slice-0.2.0-seed20261109`) is a minor extension: 3517 records (2112 candidate-stage, 1405 admitted), 490 photographer groups, `MANIFEST_SHA256 = cffe0e4cc6b466fa90ba7746748fdfa4f1cc90e1f63db33fe4272bb6e8673410`. Records keep the `dataset_version` of their first admission, so the manifest holds both versions and the validator emits the expected `MAN-MIXED-VERSIONS` warning. The 0.2.0 text corpus (`data/corpus/slice-0.2.0/`, 76 chunks from four revision-pinned articles) is the 0.1.0 corpus copied forward, not re-fetched.

**Why the direction was already set.** The Milestone 4 test numbers (59 knowns → 48 correct, 1 wrong, 10 abstained; near-OOD false accepts 18/28; far 0/29) were published before this milestone and shaped it: the new near-OOD sources target exactly the confusions seen there (pyramids for the Sphinx, Nubian temples for Abu Simbel, Theban temples for Hatshepsut, Mediterranean sea castles for Qaitbay), and the candidate score rules were chosen because the Milestone 4 abstentions were all margin failures on Hatshepsut. An exploratory selection run on dataset 0.1.0 (`artifacts/slice-0.1.0/benchmark_select.json`) also favoured the combined score before any 0.2.0 run (calib near-OOD FAR 0.179 vs 0.250). That is why 0.2.0 reserves a `holdout` split no procedure has touched, and why the frozen test split was scored once.

**Composition** (admitted images; from `manifest.jsonl`):

| Identity | gallery | val | calib | test | holdout | unassigned | groups (assigned) | test groups |
|---|---|---|---|---|---|---|---|---|
| `lm_great_sphinx` | 55 | 18 | 18 | 20 | 11 | 3 | 62 | 15 |
| `lm_hatshepsut_temple` | 57 | 16 | 18 | 31 | 12 | 38 | 34 | 4 |
| `lm_abu_simbel_great_temple` | 58 | 14 | 10 | 20 | 10 | 27 | 17 | 6 |
| `lm_qaitbay_citadel` | 62 | 15 | 12 | 20 | 10 | 0 | 28 | 4 |

| Set | calib | test | holdout | unassigned | categories |
|---|---|---|---|---|---|
| near-OOD | 170 | 124 | 34 | 73 | 22: Nubian temples (Beit el-Wali, Derr, Amada, Wadi es-Sebua, Dakka, Maharraqa, Dendur, Kalabsha), Theban sites (Ramesseum, Seti I at Abydos, Mentuhotep II, Deir el-Medina), pyramids (Meroe, Red, Meidum, Unas), Sphinx of Memphis, Esna, sea castles (Bourtzi, Castello Maniace, Bodrum, Byblos) |
| far-OOD | 160 | 143 | 53 | 5 | 13 generic (food, bicycles, interiors, forests, boats, cups, waterfalls, dogs, beaches, skyscrapers, street food, cats, trains) |
| ambiguous (Giza) | 0 | 42 | 11 | 35 | panoramas, aerial and night views with several pyramids |

`unassigned` images are parked by the 40 % gallery cap or by cross-identity group pinning and are used nowhere. `holdout` (141 images: 43 primary, 34 near-OOD, 53 far-OOD, 11 ambiguous) holds only groups new in 0.2.0.

**Leakage safeguards, each checked.** (1) The photographer group is the unit of assignment across identities, distractors and ambiguous images (protocol §4 rules 1–2; `MAN-GROUP-LEAK` and `MAN-SESSION-LEAK` validators pass on the real manifest). (2) Frozen extension: `assign-splits --gate-b --holdout --freeze-from data/manifests/slice-0.1.0/manifest.jsonl` pins every 0.1.0 group and never parks an image 0.1.0 had placed; the 49 images 0.1.0 had parked as `unassigned` were free to be placed, and 16 of them (7 Sphinx, 9 Abu Simbel, all from the two dominant photographers) entered the gallery of their frozen group; `tests/integration/test_slice_data.py::test_dataset_020_extends_010_without_moving_any_group_or_assigned_image` checks both facts on the real files. (3) Near-duplicates (dHash ≤ 8) are excluded, gallery copy first, then the older version. (4) The benchmark fits recognizers on gallery images with `label_confidence = certain` only; holdout and unassigned images are never scored by any path. (5) Thresholds come from calib known images alone (`fit_policy`) and selection reads val and calib metrics only. In the published runs `fit_and_score` also computed test scores in memory during the selection phase (never aggregated, reported or used, §9); after the review correction the selection phase scores val and calib only, and test scores exist solely in `benchmark --phase final`, which was run once with the four candidates named on the command line beforehand. (6) Every benchmark, calibration and evaluation artifact records the dataset version, split version and manifest SHA-256 it was produced from.

## 3. Reproducible setup

Environment: `uv sync` (lock file; CPU PyTorch). All commands take `--spec data/slice/slice-0.2.0.json` (now the default). Because `eye-of-ra.exe` was locked by another process on this machine, the commands were run as `.venv\Scripts\python.exe -c "from eye_of_ra.interfaces.cli import main; raise SystemExit(main())" <command>`; `uv run eye-of-ra <command>` is equivalent. Decisive output lines are in brackets.

```
eye-of-ra collect-slice [--append]            # four runs (artifacts/slice-0.2.0/collect_log*.txt); Commons only; store 1895 files, 822 MB
eye-of-ra contact-sheets                      # three rounds of unreviewed records
eye-of-ra apply-review                        # rounds 5-7 (cumulative review.json: 1895 decisions, agent-labelled)
eye-of-ra assign-splits --gate-b --holdout --freeze-from data/manifests/slice-0.1.0/manifest.jsonl   # shortfalls {}; validation OK
eye-of-ra validate-manifest data/manifests/slice-0.2.0/manifest.jsonl   # 3517 records, RESULT: OK (+ MAN-MIXED-VERSIONS warning)
eye-of-ra gate-b                              # GATE B: NOT MET (1 gaps): human label audit pending
eye-of-ra audit-package                       # 145 images on 13 sheets; sample_key, answers_template, INSTRUCTIONS
eye-of-ra embed-splits --encoder vit_small_patch14_dinov2.lvd142m --image-size 224          # 1405 embeddings, 0.054 s/img (batch, CPU)
eye-of-ra embed-splits --encoder vit_small_patch14_reg4_dinov2.lvd142m --image-size 224     # 0.054 s/img
eye-of-ra embed-splits --encoder vit_base_patch14_dinov2.lvd142m --image-size 224           # 0.142 s/img
eye-of-ra embed-splits --encoder vit_base_patch16_siglip_224.webli --image-size 224         # 0.118 s/img
eye-of-ra embed-splits --encoder vit_small_patch14_dinov2.lvd142m --image-size 448          # 0.321 s/img
eye-of-ra benchmark --phase select --out artifacts/slice-0.2.0/benchmark_select.json        # 80 candidates; selected: S/14@448 | nearest_neighbour | combined
eye-of-ra benchmark --phase final --final-candidates "<4 candidates, §4>" --out artifacts/slice-0.2.0/benchmark_final.json
eye-of-ra build-gallery                       # 232 vectors, dim 384, weights sha256 04d27f34...
eye-of-ra calibrate                           # nearest_neighbour / similarity_and_margin: threshold 0.6860, min_margin 0.1112
eye-of-ra evaluate-slice --out reports/milestone_05_slice_eval.json     # 91 knowns: 16 rejected; near 31/124; far 0/143; ambiguous 42/42
python <scratch>/api_e2e.py                   # in-process ASGI client (EYE_OF_RA_SLICE_SPEC_PATH=data/slice/slice-0.2.0.json)
python <scratch>/latency.py                   # single-image encoder latency → artifacts/slice-0.2.0/encoder_latency.json
python <scratch>/posthoc_analysis.py          # §5 matched operating points and Milestone 4 thresholds on the 0.2.0 test split
EYE_OF_RA_RUN_MODEL_TESTS=1 pytest tests/integration/test_pipeline_real.py tests/integration/test_encoder_real.py   # 3 passed
ruff format --check . ; ruff check . ; mypy ; lint-imports ; pip-audit ; pytest --cov --cov-report=term-missing
eye-of-ra validate-registry ; eye-of-ra validate-manifest data/manifests/slice-0.1.0/manifest.jsonl
```

Before any 0.2.0 run the new benchmark code was pointed at dataset 0.1.0 with the Milestone 4 candidate and reproduced the published numbers exactly (`artifacts/slice-0.1.0/benchmark_final_baseline.json`: 59 knowns → 10 rejected, accepted accuracy 0.980 (48 correct, 1 wrong), near-OOD 18/28, far-OOD 0/29, ambiguous 12/12). The production path (`evaluate-slice`) reproduces the 0.2.0 benchmark numbers for the retained policy to the last digit (§7).

One irregularity is disclosed: the final incremental `embed-splits` for the 448 px encoder ran twice at the same time (a delayed background job and a foreground rerun) and both wrote the same cache files. The caches were verified afterwards: each of the five holds exactly the 1405 admitted image ids, finite unit-norm vectors, and the benchmark's `encoders` block reports 1405 images with embeddings and 0 without for every encoder. Both runs embedded the same 67 new images with the same deterministic CPU model.

**Files changed (32) and added (33).** Modified: `CLAUDE.md`, `README.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `IMPLEMENTATION_STATUS.md`, `.env.example`, `pyproject.toml`, `data/DATASET_PROTOCOL.md`, `data/landmarks.json`, `data/manifest.schema.json`, `src/eye_of_ra/adapters/numpy_gallery.py`, `application/{assign_splits,calibrate,collect_slice,evaluate_slice,pipeline}.py`, `config/settings.py`, `domain/{ports,records,splits}.py`, `interfaces/{api,cli,cli_slice,composition}.py`, `tests/integration/{test_cli,test_registry_file,test_slice_data}.py`, `tests/unit/{test_collect_review_splits,test_pipeline_and_evaluation,test_settings,test_splits}.py`. New: `src/eye_of_ra/domain/{agreement,embeddings,metrics,scoring}.py`, `adapters/{embeddings_io,recognizers}.py`, `application/{audit,benchmark,embed,gate_b}.py`, `interfaces/cli_research.py`; `tests/integration/test_pipeline_real.py`, `tests/unit/{test_gate_b_audit,test_metrics_scoring,test_recognizers_benchmark}.py`; `data/slice/slice-0.2.0.json`, `data/manifests/slice-0.2.0/{manifest.jsonl,MANIFEST_SHA256,review.json,split_report.json,gate_b_report.json,DATASET_CARD.md,audit/*}`, `data/manifests/slice-0.1.0/{gate_b_report.json,audit/*}`, `data/corpus/slice-0.2.0/*`, `reports/milestone_05_slice_eval.json`, this report. Git-ignored outputs under `artifacts/slice-0.2.0/` (embeddings, gallery, calibration, benchmark_select/final, encoder_latency, api_e2e_result, logs, contact and audit sheets). A stray untracked file with a non-printable name at the repository root predates this milestone and was left alone.

## 4. Baseline versus candidates

**Candidates.** Encoders (all frozen, timm, CPU, L2-normalised CLS features): DINOv2 ViT-S/14 at 224 px (the Milestone 4 encoder) and at 448 px, ViT-S/14 with registers, ViT-B/14, and SigLIP ViT-B/16 (webli) as an image–text contrastive alternative. Recognizers (`adapters/recognizers.py`, one `Recognizer` port): nearest neighbour per identity (baseline), class prototype (mean embedding), top-3 mean of per-identity neighbours, and a multinomial linear probe trained on the frozen gallery features (L2 1e-3, 300 epochs; a stand-in for the fine-tuned classifier of D-003, which was not trained because no GPU is available, D-Q2). Abstention scores (`domain/scoring.py`): `max_score` (top identity score), `margin` (top-1 minus top-2), `combined` (their sum), and `similarity_and_margin` (the Milestone 4 two-threshold rule). Every threshold is the 5 % quantile of calib known scores (known false-rejection target 0.05); the two-threshold rule takes the quantile of each component.

**Selection rule (fixed in `select_candidate` before the 0.2.0 runs).** Among candidates whose val macro-F1 is within 0.02 of the best, choose the lowest calib near-OOD false-acceptance rate; ties go to lower far-OOD FAR, higher val macro-F1, lower recognizer scoring latency, and the baseline. Val holds 63 known images (macro-F1 1.000 for 68 of the 80 candidates; SigLIP and some prototype variants fall to 0.953–0.985); calib holds 58 known, 170 near-OOD and 160 far-OOD images.

**Selection phase** (`benchmark_select.json`; the 13 lowest calib near-OOD FARs, all with val macro-F1 1.000 and calib far-OOD FAR 0.000 unless noted):

| Encoder | Recognizer | Score | calib FRR | calib near-OOD FAR | calib near AUROC |
|---|---|---|---|---|---|
| S/14 @ 448 | nearest_neighbour | combined | 0.034 | **0.082** (14/170) — selected | 0.967 |
| S/14-reg4 @ 224 | top3_mean | similarity_and_margin | 0.052 | 0.082 (14/170) — tie | 0.938 |
| S/14 @ 448 | nearest_neighbour | similarity_and_margin | 0.052 | 0.094 | 0.970 |
| S/14-reg4 @ 224 | nearest_neighbour | similarity_and_margin | 0.069 | 0.106 | 0.954 |
| S/14-reg4 @ 224 | nearest_neighbour | combined | 0.034 | 0.112 | 0.960 |
| S/14 @ 448 | top3_mean | similarity_and_margin | 0.069 | 0.118 | 0.950 |
| B/14 @ 224 | nearest_neighbour | combined | 0.034 | 0.129 | 0.958 |
| S/14-reg4 @ 224 | top3_mean | margin | 0.034 | 0.129 (far FAR 0.056) | 0.937 |
| B/14 @ 224 | nearest_neighbour | similarity_and_margin | 0.069 | 0.135 | 0.951 |
| B/14 @ 224 | top3_mean | similarity_and_margin | 0.069 | 0.135 | 0.940 |
| S/14 @ 224 | top3_mean | similarity_and_margin | 0.052 | 0.147 | 0.937 |
| **S/14 @ 224** | **nearest_neighbour** | **similarity_and_margin** (baseline) | 0.069 | 0.171 (29/170) | 0.954 |
| S/14 @ 224 | nearest_neighbour | combined | 0.034 | 0.176 | 0.962 |

Families that lost on calib: every prototype recognizer (near-OOD FAR ≥ 0.78; a class mean scores unknown monuments almost as high as members); every linear probe (near-OOD FAR ≥ 0.45 and far-OOD FAR 0.29–0.79: softmax probabilities on frozen features are confidently wrong on images unlike any class); SigLIP (val macro-F1 ≤ 0.985 for 1-NN and prototype, best near-OOD FAR 0.241); and `margin` alone (admits far-OOD images whose top two identities are both far away, far FAR up to 0.79). `max_score` alone had near-OOD FAR 0.218–0.718.

**The tie.** The two leaders both accepted 14 of 170 calib near-OOD images with far-OOD FAR 0.000 and val macro-F1 1.000, so the rule fell through to latency. The code compares recognizer scoring time per image (0.057 ms vs 0.072 ms), which decided for the 448 px candidate; the docstring had called this "encoder latency", which it is not — with end-to-end encoder time (49 ms vs 200 ms per image, below) the registers candidate would have won. The code is the rule as run; the docstring was corrected to say what the code does, and both tied candidates were carried into the final phase. The rule-only ablation (224 px, combined) was added as the fourth candidate so that the resolution and the score change can be read apart. All four were named before the test split was scored.

**Final phase** (`benchmark_final.json`; frozen test split: 91 known images in 29 groups, 124 near-OOD, 143 far-OOD, 42 ambiguous; 95 % group-bootstrap intervals over photographer groups, 500 resamples, seed 20261109):

| Candidate | known FRR | accuracy, all known | near-OOD FAR | far-OOD FAR | near AUROC | far AUROC | macro-F1 (abstention counted) | ambiguous site-or-abstain |
|---|---|---|---|---|---|---|---|---|
| **Baseline** S/14@224 · 1-NN · similarity_and_margin (thr 0.686, margin 0.111) | 16/91 = **0.176** [0.000, 0.341] | 0.824 [0.657, 1.000] | 31/124 = **0.250** [0.113, 0.381] | 0/143 | **0.912** | 1.000 | 0.913 | 42/42 |
| Selected S/14@448 · 1-NN · combined (thr 0.921) | 9/91 = 0.099 [0.000, 0.200] | 0.901 [0.800, 1.000] | 34/124 = 0.274 [0.157, 0.365] | 0/143 | 0.870 | 0.999 | 0.955 | 42/42 |
| Tie S/14-reg4@224 · top3_mean · similarity_and_margin (thr 0.639, margin 0.111) | 17/91 = 0.187 [0.032, 0.274] | 0.813 [0.722, 0.954] | 29/124 = 0.234 [0.141, 0.326] | 0/143 | 0.871 | 1.000 | 0.907 | 42/42 |
| Ablation S/14@224 · 1-NN · combined (thr 0.852) | 10/91 = 0.110 [0.000, 0.222] | 0.890 [0.778, 1.000] | 46/124 = 0.371 [0.250, 0.478] | 0/143 | 0.871 | 0.999 | 0.950 | 42/42 |

Accuracy among accepted known images is 1.000 for every candidate (no known test image was accepted as the wrong landmark). Recognition without abstention (top-1 over the gallery) is 100 % on val for all four and 100 % on test knowns for all four, so every error in this milestone is an abstention or a false acceptance, never a confusion between the four identities.

**CPU latency** (`encoder_latency.json`, single image per request after warm-up, 20 requests over four real images; `benchmark_*.json` timing; `api_e2e_result.json`):

| Stage | S/14 @ 224 (baseline) | S/14 @ 448 (selected) | S/14-reg4 @ 224 |
|---|---|---|---|
| Encoder, single image, p50 / p95 | 49.3 / 58.6 ms | 200.1 / 214.2 ms | 50.6 / 59.5 ms |
| Encoder, batched over the store (embed-splits) | 0.054 s/img | 0.321 s/img | 0.054 s/img |
| Recognizer scoring per image (232-vector gallery) | 0.05 ms (1-NN) | 0.06 ms | 0.07 ms (top-3 mean) |
| API `/v1/identify` wall time, in-process client | 70–124 ms (4 requests) | not deployed | not deployed |

The 448 px variant stays inside the provisional NFR-2 budget (recognition p95 ≤ 1 s) but spends four times the encoder time of the baseline.

## 5. Known versus unknown trade-offs

**Headline.** On calib the selected candidate halved near-OOD false accepts at equal known FRR; on the frozen test it did not (34 vs 31 of 124; the intervals overlap almost entirely), while its known FRR fell from 0.176 to 0.099. Three analyses explain why the known-side gain is not an improvement of the detector.

**Matched operating points** (`posthoc_analysis.py`, test split, post hoc and for understanding only — nothing deployed was tuned on these numbers). For each candidate the unknown score was thresholded directly on the test split so that exactly 31 near-OOD images are accepted (the baseline's count), or so that exactly 9 known images are rejected (the selected candidate's count):

| Candidate (score used) | FRR at 31 near-OOD accepts | near-OOD accepts at FRR 9/91 |
|---|---|---|
| Baseline S/14@224 (max similarity) | 9/91 | 33/124 |
| Selected S/14@448 (combined) | 9/91 | 32/124 |
| Tie reg4 top-3 (max similarity) | 9/91 | 55/124 |
| Ablation S/14@224 (combined) | 9/91 | 50/124 |

At 31 near-OOD accepts every candidate rejects exactly 9 known images. The selected candidate's lower FRR is therefore an operating-point effect: the two-threshold baseline rule compounds two independent 5 % quantiles (calib FRR 0.069, test 0.176), whereas a single combined threshold at the 5 % quantile lands near the FRR target (calib 0.034, test 0.099). Where the operating points coincide, the 448 px features separate knowns from near-OOD images no better than the 224 px baseline (32 vs 33 accepts at FRR 9/91), and the two 224 px alternatives are clearly worse.

**Threshold-free separation.** Near-OOD AUROC (unknown score of known vs near-OOD test images) is 0.912 for the baseline rule and 0.870–0.871 for the three single-score candidates; far-OOD AUROC is ≥ 0.999 for all. The pooled risk–coverage curves (91 known + 267 unknown test images; risk = share of accepted images that are unknown or wrong) are indistinguishable: at coverage 0.707 the risk is 0.644 (baseline), 0.648 (selected), 0.652 (tie) and 0.644 (ablation); at full coverage 0.749–0.754. Intervals were computed for the four headline rates only, not for the curves.

**Milestone 4 thresholds on the new data.** With the 0.2.0 gallery (232 vectors) and the Milestone 4 thresholds (similarity 0.668, margin 0.089, fitted on 26 known 0.1.0 calib images), the 0.2.0 test split gives FRR 10/91 and near-OOD accepts 35/124. The 0.2.0 recalibration (58 known calib images) moved the operating point to FRR 16/91 and 31/124: stricter on both sides, as more calib photographers pushed the 5 % quantiles up. This is the only production change of the milestone (§7).

**Why calib did not transfer.** Calib and test hold different near-OOD categories (§1). On calib, the selected candidate's 14 false accepts are dominated by the Red Pyramid (7 of 8) with the Temple of Amada next (2 of 25); on test, the sea castles that calib never saw (Castello Maniace 7/20, Byblos 3/14, Bourtzi 1/14 for the selected candidate) and the Pyramids of Meroe (12/29, only 3 calib images) appear. D-006 already states that no threshold guarantee covers distractor types absent from calibration; D-Q20 proposes category-stratified distractor assignment for the next dataset version.

**Confidence.** Reported confidences are monotone rescalings of the unknown score between the threshold and the score ceiling, not probabilities. Reliability on accepted test knowns: expected calibration error 0.41 (baseline; all accepted images are correct, so every bin has accuracy 1.0 while confidences spread 0.05–0.9, i.e. systematically under-confident) and 0.76 for the combined-score candidates (confidences compressed toward 0). Nothing in the service presents them as probabilities.

## 6. Per-landmark failures and uncertainty

**Per landmark on the frozen test split** (precision is 1.000 for every landmark and candidate; recall counts abstentions as misses):

| Landmark | n | Baseline correct / abstained → recall, F1 | Selected correct / abstained → recall, F1 | Tie (reg4 top-3) | Ablation (224 combined) |
|---|---|---|---|---|---|
| `lm_great_sphinx` | 20 | 19 / 1 → 0.950, 0.974 | 20 / 0 → 1.000, 1.000 | 19 / 1 | 20 / 0 |
| `lm_hatshepsut_temple` | 31 | 19 / 12 → 0.613, 0.760 | 24 / 7 → 0.774, 0.873 | 19 / 12 | 23 / 8 |
| `lm_abu_simbel_great_temple` | 20 | 17 / 3 → 0.850, 0.919 | 18 / 2 → 0.900, 0.947 | 19 / 1 | 18 / 2 |
| `lm_qaitbay_citadel` | 20 | 20 / 0 → 1.000, 1.000 | 20 / 0 → 1.000, 1.000 | 17 / 3 | 20 / 0 |
| macro-F1 | | 0.913 | 0.955 | 0.907 | 0.950 |

Confusion matrices are diagonal for all four candidates (0 wrong acceptances among 91 knowns); the Milestone 4 slice had one wrong acceptance in 59.

**Hatshepsut is one photographer.** The baseline's 16 rejections are 1 Sphinx image, 3 Abu Simbel images and 12 Hatshepsut images; all 12 come from one group (`wikimedia_commons:holger uwe schmitt`, 21 of the 31 Hatshepsut test images), whose images score top similarity 0.33–0.90 with margins 0.01–0.17 — mostly below the 0.111 margin threshold. The other 10 Hatshepsut test images, from three groups, are all accepted. Because the group is also the largest Hatshepsut contributor overall (38 of 57 gallery images, capped at build time), this is a photographer-style shift inside one identity, and it is why the Hatshepsut interval is so wide (4 test groups).

**Near-OOD false accepts by category** (test; count / n → accepted as):

| Category | Baseline | Selected (448 combined) |
|---|---|---|
| Red Pyramid | 8/9 → Sphinx | 8/9 → Sphinx |
| Pyramids of Meroe | 15/29 → Sphinx 14, Hatshepsut 1 | 12/29 → Sphinx |
| Castello Maniace | 5/20 → Qaitbay | 7/20 → Qaitbay |
| Byblos Castle | 0/14 | 3/14 → Qaitbay |
| Bourtzi | 0/14 | 1/14 → Qaitbay |
| Sphinx of Memphis | 1/4 → Hatshepsut | 2/4 → Hatshepsut |
| Temple of Kalabsha | 2/12 → Hatshepsut | 1/12 → Hatshepsut |
| Bodrum 1, Meidum 4, Mentuhotep II 7, Unas 1, Dendur 7, Seti I 2 | 0 | 0 |

Pyramids accepted as the Sphinx are the dominant failure for every candidate (D-Q14): Sphinx gallery images carry Khafre's pyramid behind the statue, so a lone pyramid is a close neighbour. Sea castles accepted as Qaitbay are the second failure and were invisible to calibration (D-Q20). Nubian and Theban temples are handled well (Dendur 0/7, Mentuhotep II 0/7, Kalabsha ≤ 2/12), as are the generic far-OOD categories (0/143 everywhere).

**Uncertainty.** With 91 known test images in 29 photographer groups, the 95 % group-bootstrap interval on FRR spans about 0.3 and the near-OOD FAR interval about 0.2–0.25 (table in §4); differences of three images between candidates are far inside these intervals. Categories with n ≤ 4 (Bodrum, Unas, Seti I, Sphinx of Memphis) carry no statistical weight on their own. The holdout split (43 known, 34 near-OOD, 53 far-OOD, 11 ambiguous) is unscored and gives a one-time clean check for whichever policy is proposed next.

## 7. Selected implementation: baseline retained, recalibrated on dataset 0.2.0

**Decision (D-025).** The pre-registered selection did not confirm on the frozen test for the primary objective, and the matched-operating-point analysis shows no separation gain, so the Milestone 4 recognizer (DINOv2 ViT-S/14 at 224 px, exact cosine nearest neighbour, two-threshold similarity-and-margin rule) stays in production (D-016). ViT-S/14 at 448 px with the combined score is recorded as the leading candidate for the next selection round, to be re-run once calib covers the test's near-OOD categories (D-Q20); it was not adopted.

**What changed in production.**
- Thresholds: recalibrated on the 0.2.0 calib split — similarity ≥ 0.686 and margin ≥ 0.111 (`artifacts/slice-0.2.0/calibration.json`; Milestone 4: 0.668 / 0.089). Effect on the 0.2.0 test split: FRR 16/91 instead of 10/91, near-OOD accepts 31/124 instead of 35/124.
- Gallery: 232 vectors from the 0.2.0 gallery split (Milestone 4: 108), same encoder, same pinned weights (`model.safetensors` sha256 `04d27f34…`).
- Calibration file format 2: `recognizer`, `rule`, `threshold`, `min_margin`, `score_floor`, `frr_target`, `encoder` (`timm:vit_small_patch14_dinov2.lvd142m@224`), `gallery_size`, `dataset` (`slice_id`, `dataset_version`, `split_version`, `manifest_sha256`), `calibrated_at`, calib metrics. Legacy (format 1) files still load. `build_pipeline` refuses a calibration whose encoder differs from the settings' encoder and image size.
- `/v1/version` now returns `recognizer`, `rule`, `threshold`, `min_margin`, `dataset_version`, `split_version`, `manifest_sha256`, `calibrated_at` beside the existing fields (verified: `nearest_neighbour`, `similarity_and_margin`, 0.686…, 0.111…, `0.2.0`, `splits-slice-0.2.0-seed20261109`, `cffe0e4c…`, `2026-11-09T17:36:58`). `evaluate-slice` output carries the same block.
- Default slice specification `data/slice/slice-0.2.0.json` (settings, `.env.example`, README); `EYE_OF_RA_SLICE_SPEC_PATH` overrides it. CLI command names and flags and the `/v1` routes and response shapes are unchanged (new fields are optional additions).
- `calibrate --recognizer NAME --rule RULE --frr-target X` can fit any benchmarked policy; the defaults reproduce the retained one.

**Verification of the production path.** `evaluate-slice --spec data/slice/slice-0.2.0.json` (gallery index + stored calibration, the same objects `ask` and `serve` use) gives exactly the benchmark's numbers for the retained policy: 16/91 rejected, accepted accuracy 1.000, near-OOD 31/124 with AUROC 0.912, far-OOD 0/143, ambiguous 42/42, per-category and per-landmark blocks identical (`reports/milestone_05_slice_eval.json`). The in-process API run identified a Qaitbay and a Hatshepsut test image correctly, abstained on a pizza and a Pyramids-of-Meroe image with `low_similarity`, answered the Qaitbay question with 4 cited sentences and 8 citations, abstained on the far-OOD `ask`, and returned 400 for a text file and for corrupt JPEG bytes. `tests/integration/test_pipeline_real.py` (gated) pins the policy metadata and the decisions of nine frozen-test images (one confidently accepted image per identity; Mentuhotep II, Dendur, Bourtzi and a forest rejected; the ambiguous Giza aerial handled as site-or-abstain).

## 8. Quality-check results and limitations

Run after the last code change (`artifacts/slice-0.2.0/checks_log.txt`):

| Check | Result |
|---|---|
| `ruff format --check .` | 109 files already formatted |
| `ruff check .` | All checks passed |
| `mypy` (strict, src + tests) | Success: no issues found in 95 source files |
| `lint-imports` | exit 0 (4 contracts kept, 0 broken) |
| `pytest --cov --cov-report=term-missing` | 278 passed, 3 skipped (gated real-model tests); total coverage 87.90 % (fail-under 80) |
| `pip-audit` | No known vulnerabilities found |
| `EYE_OF_RA_RUN_MODEL_TESTS=1 pytest tests/integration/test_pipeline_real.py tests/integration/test_encoder_real.py` | 3 passed in 5.51 s |
| `eye-of-ra validate-registry` | `RESULT: OK` — 10 regions, 29 sites, 37 landmarks (28 targets, 9 reserve), 8 confusable groups |
| `eye-of-ra validate-manifest data/manifests/slice-0.1.0/manifest.jsonl` | 1091 lines, 1091 schema-valid, `RESULT: OK` |
| `eye-of-ra validate-manifest data/manifests/slice-0.2.0/manifest.jsonl` | 3517 lines, 3517 schema-valid, `RESULT: OK`, warning `MAN-MIXED-VERSIONS` (expected for an extension) |
| `eye-of-ra gate-b --spec data/slice/slice-0.2.0.json` | `GATE B: NOT MET (1 gaps)`: human label audit pending |
| End-to-end | `embed-splits` ×5, `benchmark` select + final, `build-gallery`, `calibrate`, `evaluate-slice`, `audit-package`, in-process API client — all as described in §3–§7 |

Coverage notes: `adapters/timm_encoder.py` and `adapters/contact_sheets.py` are exercised only by the gated tests and the real runs; `cli_research.py` command bodies by the real runs (its parsing and helpers by unit tests). Everything else is above the threshold with synthetic fixtures that say so.

**Limitations and open items.**
1. Gate B is not met on four gaps: three galleries exceed the 40 % single-group cap (unresolvable inside dataset 0.2.0 without new photographers, §9) and no human has labelled any image; κ exists only on synthetic test fixtures. The audit package is the next action and needs a person.
2. Near-OOD threshold selection on calib did not transfer to test because the two splits hold different near-OOD categories; the next dataset version should stratify distractor groups by category (D-Q20). Until then, near-OOD rates for sea castles are test-only evidence.
3. The frozen test split is small and clustered (29 known groups; Hatshepsut 4), so intervals are wide and three-image differences are noise. The holdout split has never been scored.
4. The Milestone 4 numbers influenced the near-OOD sources and the candidate set (§2); the 0.1.0 exploratory selection is disclosed. The selection rule's tie-break used scoring latency, not encoder latency, as its docstring claimed; the discrepancy is disclosed above and the docstring corrected.
5. D-003's fine-tuned classifier was not trained (CPU only); the linear probe on frozen features stood in and lost on unknown handling. Conformal risk control (D-006 option) was not implemented. No local-feature re-ranking was tried.
6. Confidence values are not probabilities (ECE 0.41). Pyramids-as-Sphinx (D-Q14) and sea-castles-as-Qaitbay are structural failures that no threshold fixes; they need gallery or identity-set changes.
7. CI has not run on these changes (nothing pushed); Linux untested in this session. `serve` ran as an in-process ASGI client only.
8. Dataset 0.2.0 labels are agent-only (three further contact-sheet rounds); three galleries are dominated by one photographer above the cap (Hatshepsut 66.7 %, Abu Simbel 58.6 %, Sphinx 41.8 %) and Abu Simbel's gallery has only two photographers; the ambiguous subset is Giza-only; the 0.2.0 corpus is the 0.1.0 corpus copied forward; D-Q16 (freedom of panorama) was not advanced because no modern building is a slice identity.
9. Two `embed-splits` processes overlapped on one cache (§3); the caches were verified complete and consistent afterwards.
10. A stray untracked file with a non-printable name sits at the repository root; it predates this milestone and should be removed before committing.

**Acceptance criteria (PROJECT_SPEC.md §4, provisional targets; retained policy, frozen 0.2.0 test split unless stated).**

| Criterion | Target | Measured | Status |
|---|---|---|---|
| AC-1 top-1 accuracy, monument level | ≥ 0.90 | recognition top-1 (before abstention): val 63/63 = 1.000, test 91/91 = 1.000; with abstentions counted as errors: 0.824 [0.657, 1.000] | met for recognition; 0.824 once abstention is charged |
| AC-2 site-level accuracy (sites with ≥ 2 identities) | ≥ 0.95 | no slice site holds two identities | not applicable in this slice |
| AC-3 macro-F1, monument level | ≥ 0.88 | 0.913 (abstention counted as a miss); val 1.000 | met |
| AC-4 FAR at known FRR ≤ 0.05, per set | near ≤ 0.15; far ≤ 0.05 | thresholds fitted at the 5 % calib quantiles give calib FRR 0.069 and test FRR 0.176; near-OOD FAR 0.171 (calib) / 0.250 [0.113, 0.381] (test); far-OOD 0.000 / 0.000 | **near-OOD not met**; far-OOD met |
| AC-5 OOD AUROC per set; risk–coverage and reliability published | near ≥ 0.90; far ≥ 0.97 | near 0.912 (test) / 0.954 (calib); far 1.000 / 1.000; risk–coverage points and reliability bins published as JSON (no plots) | met (AUROC); published as tables |

**Does Milestone 5 pass?** Against PROJECT_SPEC.md §8 the acceptance check reads "Gate B passed (…, label audit) before any benchmark is run; AC-1..5 on validation; chosen encoder and abstention policy recorded in DECISIONS". Gate B is **not passed** (three galleries above the 40 % cap and the human label audit pending), so that check is **not satisfied** and this report does not claim it; the benchmark ran as exploratory work on the authority of the Milestone 5 brief, which said not to stop because Gate B was incomplete. AC-4 for near-OOD is not met by any candidate. The encoder and abstention policy are recorded (D-025). Everything else the brief asked for is delivered and green: dataset 0.2.0 meets the Gate B image, group, set and license minimums (not the gallery cap, §9) with a frozen extension and a reserved holdout, the audit package is ready, the benchmark compared the Milestone 4 baseline against a justified set of alternatives under a pre-registered rule with group-aware, leakage-safe evaluation, and the result — retain the baseline, recalibrate on more data, record the runner-up — is implemented with full configuration metadata and unchanged CLI and API contracts. Gate B itself cannot close until a person completes the label audit; that is the one acceptance item outside this repository's control, and it is reported as open rather than claimed.

## 9. Independent review corrections (2026-11-09)

The independent review of the Milestone 5 package found two defects. Both are corrected in code and tests. No image was recollected, no model re-run, no benchmark JSON overwritten, and no split changed; the published numbers in §4–§7 stand as historical exploratory evidence.

### 9.1 Finding 1 — the 40 % gallery cap was not enforced and Gate B did not fail on it

**Root cause.** `domain/splits.py::_apply_gallery_cap` computed `cap = int(0.40 × gallery_total)` with `gallery_total` the pre-parking pool (every gallery group at full size, including the surplus about to be parked), then kept `cap` images of each group. A dominant group therefore kept 40 % of a total inflated by its own surplus: with others `O` and dominant `D`, it kept `0.4 (D + O)` images of a final gallery of `0.4 D + 1.4 O`, which tends to 100 % as `D` grows. `_effective_count`, which the image-minimum repair uses to judge a capped gallery, had the same formula, so the repair also believed a dominant photographer could fill a gallery. Independently, `application/gate_b.py` computed `concentrated_gallery` per identity but never appended a gap for it, so the report's `passes` and its "1 gap" conclusion ignored the violation.

**Why the frozen prior-version groups made it worse.** Rule 7 keeps the images a previous version placed ahead of new ones under the cap. Under the pre-parking formula every new image of the dominant photographer enlarged the pool and with it that photographer's own cap, so in the 0.2.0 extension the dominant groups grew instead of being held (Hatshepsut 11 → 38, Abu Simbel 22 → 34, Sphinx 16 → 23 gallery images), and 16 images that 0.1.0 had parked as `unassigned` re-entered the gallery (7 Sphinx, 9 Abu Simbel). Dataset 0.1.0 already violated the cap: Sphinx 16/31 = 51.6 %, Hatshepsut 11/24 = 45.8 %, Abu Simbel 22/22 = 100 % (one photographer), Qaitbay 12/31 = 38.7 %; the Milestone 4 report's statement that Abu Simbel's gallery was "capped at 40 %" was wrong and carries an erratum now.

| Identity | 0.2.0 gallery as built | Correct cap, dry run on 0.2.0 (`cap_analysis.py`, read-only) | Fixable inside 0.2.0? |
|---|---|---|---|
| `lm_great_sphinx` | 23/55 = 41.8 % (16 frozen from 0.1.0) | 21/53 = 39.6 %: park 2 non-frozen images; gallery 53 ≥ 40 | no — any split change is a new dataset version (rule 7) |
| `lm_hatshepsut_temple` | 38/57 = 66.7 % (11 frozen; 7 gallery groups) | 12/31 = 38.7 %, but gallery 31 < 40: needs ≥ 5 more gallery images from other photographers (24 others → 40 with 16 from the top group) | no — new images and a new version |
| `lm_abu_simbel_great_temple` | 34/58 = 58.6 % (22 frozen; 2 gallery groups) | frozen 22 exceed the cap of 14 → 22/36 = 61.1 %: needs ≥ 9 more gallery images from other photographers (33 others → 55 with the 22 frozen) | no — new images and a new version |
| `lm_qaitbay_citadel` | 21/62 = 33.9 % | unchanged | compliant |

**Correction.** `gallery_cap_sizes(sizes, floors)` returns the fixed point of `cap = int(0.40 × final total)` over the trimmed sizes (for Hatshepsut's pool 76/10/9 it gives 12/10/9, where the old rule gave 38); images a previous version placed are floors that are never parked; a floor above the cap, or a gallery with fewer than three groups (no trimming can satisfy 40 %), is left as is and recorded in `SplitReport.gallery_cap_violations` (`assign_splits`), so a frozen extension can never silently produce a compliant-looking gallery. `_apply_gallery_cap` and `_effective_count` use the same function. `gate_b_report` adds `<identity>: largest gallery group a/b = p% exceeds the 40% cap` to `gaps` for every identity above the cap, so `passes` is false whenever a gallery is concentrated. Regression tests: `test_gallery_cap_keeps_every_group_at_or_below_40_percent_of_the_final_gallery`, `test_gallery_cap_sizes_is_the_fixed_point_against_the_final_total`, `test_frozen_gallery_images_are_never_parked_even_when_they_alone_exceed_the_cap` (unit, splits); `test_frozen_dominant_gallery_group_is_kept_and_reported_as_a_cap_violation` (unit, assign_splits); `test_gate_b_fails_on_gallery_concentration_above_the_cap_and_accepts_exactly_40_percent` plus a gap assertion in the existing Gate B test (unit, gate_b); `test_dataset_020_gate_b_gaps_are_three_concentrated_galleries_and_the_human_audit` on the real manifest (integration). Protocol §4 rules 4 and 7 now state the measure and the freeze precisely.

**Data left unchanged, violations reported.** Per the review, the 0.2.0 galleries were not re-assigned: the Sphinx correction alone would change splits (a new dataset version under rule 7), and Hatshepsut and Abu Simbel cannot meet both the cap and the gallery minimum of 40 without new gallery images from other photographers. `gate-b` now reports for 0.2.0: `GATE B: NOT MET (4 gaps)` — the three concentration gaps above and `human label audit pending`; for 0.1.0 it reports 25 gaps including the three concentration gaps. `data/manifests/slice-0.2.0/split_report.json` predates the fix and has no `gallery_cap_violations` field; the next assignment run will write it.

**Effect on the Milestone 5 results.** None of the numbers change (the splits that produced them are unchanged), but the galleries behind them were more concentrated than this report claimed: the Hatshepsut and Abu Simbel galleries are two thirds and three fifths one photographer each, and Abu Simbel's has two photographers in total. The known-side results for those identities carry that caveat; the Hatshepsut test rejections (§6) come from a different photographer than the gallery's dominant one.

### 9.2 Finding 2 — test images were scored during the selection phase

**Fact.** `application/benchmark.py::fit_and_score` scored every val, calib and test image for every candidate in both phases. The selection JSON held no test metrics and `select_candidate` reads only val and calib numbers, so no test score or label entered the selection or the thresholds — but the test split was examined by the selection code, and "touched once" (§2, §5, summary) overstated the isolation. The wording is corrected above; the published `benchmark_select.json` and `benchmark_final.json` are kept unchanged as historical exploratory evidence (they have no `scored_splits` key, which marks them as pre-correction runs).

**Correction.** `fit_and_score(records, embeddings, recognizer, splits=SELECTION_SPLITS)` scores only the requested splits; `SELECTION_SPLITS = (val, calib)`; requesting holdout, unassigned or gallery raises `ValueError` in every path. `run_benchmark` passes `(val, calib)` in the selection phase and `(val, calib, test)` only in the final phase, and records `scored_splits` in its output. `calibrate_policy` scores calib only; `evaluate_policy` and the legacy `evaluate_slice` score the one split they are asked for and refuse `holdout`. Tests: `test_selection_never_scores_test_or_holdout_images_and_only_the_final_phase_scores_test` uses a recognizer spy that records every vector it scores and proves the selection path scores exactly the val and calib vectors and never a test, holdout or gallery vector, that the final phase scores test but never holdout, and that forbidden splits raise; `test_evaluate_policy_refuses_the_reserved_holdout_split` covers the evaluation path; the existing `fit_policy` test now asserts that the default scoring covers val and calib only.

### 9.3 Documentation precision

Dataset 0.2.0 does not literally leave every 0.1.0 image in place: every 0.1.0 image that held a split keeps it (no group moved), while 16 of the 49 images 0.1.0 had parked as `unassigned` were placed in the gallery of their frozen group (the integration test now checks the count). The dataset card, DECISIONS.md (D-024 and D-025 corrected, D-026 added), IMPLEMENTATION_STATUS.md, README.md, protocol §4 and this report were corrected accordingly, and the Milestone 4 report received an erratum on its cap statement.

### 9.4 Verification after the corrections

`ruff format --check .` → 110 files already formatted; `ruff check .` → all checks passed; `mypy` → no issues in 95 source files; `lint-imports` → exit 0; `pip-audit` → no known vulnerabilities; `pytest --cov --cov-report=term-missing` → 284 passed, 3 skipped (gated), total coverage 88.00 %; `validate-registry` → `RESULT: OK`; `validate-manifest` 0.1.0 → `RESULT: OK`; 0.2.0 → `RESULT: OK` with the expected `MAN-MIXED-VERSIONS` warning; `gate-b` 0.2.0 → 4 gaps, 0.1.0 → 25 gaps. The gated real-model tests were re-run and passed (no encoder, gallery, calibration or composition code changed).

### 9.5 Exact unresolved Gate B conditions for dataset 0.2.0

1. `lm_great_sphinx: largest gallery group 23/55 = 41.8% exceeds the 40% cap` — resolvable by parking two non-frozen images in a new dataset version.
2. `lm_hatshepsut_temple: largest gallery group 38/57 = 66.7% exceeds the 40% cap` — needs at least five more gallery images from photographers other than the dominant one, then a new dataset version.
3. `lm_abu_simbel_great_temple: largest gallery group 34/58 = 58.6% exceeds the 40% cap` — the 22 frozen 0.1.0 images of the dominant photographer alone exceed the cap; needs at least nine more gallery images from other photographers, then a new dataset version.
4. `human label audit pending` — a person must complete `data/manifests/slice-0.2.0/audit/answers_template.json` and `audit-agreement` must report κ ≥ 0.80 (landmark) and ≥ 0.75 (label status).
