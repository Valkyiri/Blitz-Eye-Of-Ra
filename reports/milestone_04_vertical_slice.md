# Milestone 4 — Thin end-to-end vertical slice

Date: 2026-11-09 · Repository `E:\Blitz Eye Of Ra`, remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git`, branch `main` at `2241d1a` plus uncommitted Milestone 4 work. Nothing was committed or pushed. Machine: Windows 11, Python 3.13.9, uv 0.12.3, CPU only.

## 1. Landmarks selected and why

| Landmark | Region | Why |
|---|---|---|
| `lm_great_sphinx` | Giza | Tier A on Commons (33 authors in the M2 sample); unique silhouette; ancient (no freedom-of-panorama question); exercises the D-015 rule that the Sphinx is the subject even with a pyramid behind it; brings the Giza site in through the ambiguous `site_giza_necropolis` subset. |
| `lm_hatshepsut_temple` | Luxor west bank | Tier A (3057 raw files); distinctive terraces; ancient; a known author concentration made it an early test of group-disjoint splitting. |
| `lm_abu_simbel_great_temple` | Nubia | Tier A (1074 raw files); four seated colossi are unmistakable; adds a fourth region. |
| `lm_qaitbay_citadel` | Alexandria | Tier A (1077 raw files); pale fortress on the harbour mole; 15th-century, so no modern-architecture rights question (D-Q16); adds a non-pharaonic era. |

Four identities (within the 3–5 range) keep the data small while covering four regions, three eras and the Giza ambiguity case. No landmark had to be replaced. One came close: the first Abu Simbel collection stopped at the newest uploads, where a single uploader supplied 87 of the latest 100 files, leaving 55 kept images from three photographer groups (below the 4-group minimum). Listing deeper into the category (49 uploaders overall) fixed it without changing the identity; the resulting dominance of that uploader is recorded as a limitation in §7.

## 2. Files created or changed

Modified: `pyproject.toml` (version 0.4.0.dev0; torch, torchvision, timm, numpy, pillow, fastapi, uvicorn, python-multipart, httpx, rfc3986-validator; mypy overrides; ruff per-file rules), `uv.lock`, `.gitignore` (`artifacts/`, import-linter cache), `.env.example`, `README.md`, `CLAUDE.md`, `ARCHITECTURE.md` (§8 slice picks), `DECISIONS.md` (D-022, D-023, D-Q3/4/14/15 annotations, D-Q19), `IMPLEMENTATION_STATUS.md`, `data/DATASET_PROTOCOL.md` (§4 rules 1–2), `src/eye_of_ra/__init__.py`, `adapters/manifest_io.py` (record read/write), `adapters/schema_checker.py` (fails closed on unchecked formats, §9), `data/manifest.schema.json` (`source_url` description and invalid example, §9), `tests/integration/test_cli.py`, `tests/integration/test_schema_examples.py`, `config/settings.py` (slice paths, encoder, store and artifacts directories with the binary-location guard), `domain/evidence.py`, `domain/recognition.py` (gallery hits, abstention policy), `interfaces/cli.py` (handler dispatch, slice commands), `tests/unit/test_settings.py`.

New package modules (26): `domain/{answers,corpus,images,ports,slice,sources,splits,urls}.py`; `application/{assign_splits,build_corpus,build_gallery,calibrate,collect_slice,evaluate_slice,normalize_urls,pipeline,review}.py`; `adapters/{bm25,commons_client,contact_sheets,corpus,image_store,numpy_gallery,slice_loader,timm_encoder}.py`; `interfaces/{api,cli_slice,composition}.py`.

New tests (15): `tests/fakes.py`; `tests/unit/{test_abstention_policy,test_answers,test_collect_review_splits,test_commons_client,test_corpus_and_bm25,test_image_store,test_manifest_io,test_normalize_urls,test_pipeline_and_evaluation,test_splits,test_urls}.py`; `tests/integration/{test_api,test_slice_data,test_encoder_real}.py`.

New data and evidence: `data/slice/slice-0.1.0.json`; `data/manifests/slice-0.1.0/{manifest.jsonl,MANIFEST_SHA256,review.json,split_report.json}`; `data/corpus/slice-0.1.0/{chunks.jsonl,corpus.json}`; `reports/milestone_04_slice_eval.json`; this report. Git-ignored: `data/store/` (601 JPEGs, 275 MB), `artifacts/slice-0.1.0/` (gallery index, calibration, contact sheets, build and check logs, API run record).

## 3. Commands run (this session, in order; outputs abbreviated to the decisive line)

```
uv run eye-of-ra collect-slice                    # 400 listed → 360 admitted (first pass)
uv run eye-of-ra contact-sheets                   # 360 unreviewed records on 30 sheets
uv run eye-of-ra apply-review                     # round 1: kept 254; excluded 106; still unreviewed 0
uv run eye-of-ra collect-slice --append           # +131 landmark images, +10 ambiguous
uv run eye-of-ra contact-sheets                   # 141 unreviewed records on 12 sheets
uv run eye-of-ra apply-review                     # round 2: kept 107 (361 total); excluded 34
uv run eye-of-ra assign-splits                    # error: cannot reach 1 source groups for split val (Abu Simbel, 3 groups)
uv run eye-of-ra collect-slice --append           # Abu Simbel 85→135, near-OOD 15→20 each: listed 72; admitted 70
uv run eye-of-ra contact-sheets                   # 70 unreviewed records on 6 sheets
uv run eye-of-ra apply-review                     # round 3: kept 48 (409 total); excluded 22
uv run eye-of-ra assign-splits                    # MAN-GROUP-LEAK ×6, MAN-SESSION-LEAK ×1 → protocol §4 pinning implemented
uv run eye-of-ra assign-splits                    # validation OK; shortfalls on 3 identities → best-of-32 shuffles implemented
uv run eye-of-ra assign-splits                    # validation OK; shortfalls {}; near-OOD assigned 48 < 50
uv run eye-of-ra collect-slice --append           # Esna Temple 15, Red Pyramid 10, Meroe 25: listed 44; admitted 30
uv run eye-of-ra contact-sheets                   # 30 unreviewed records on 3 sheets
uv run eye-of-ra apply-review                     # round 4: kept 15 (424 total); excluded 15 (scanned plates)
uv run eye-of-ra assign-splits                    # shortfalls {}; near 28/28; 1 near-duplicate excluded; validation OK (1091 records)
uv run eye-of-ra build-corpus                     # 76 chunks from 4 revision-pinned Wikipedia articles
uv run eye-of-ra build-gallery                    # first run failed (518 px vs 224 px transform) → fixed; rerun: 108 vectors, dim 384
uv run eye-of-ra calibrate                        # min_similarity 0.6677, min_margin 0.0889 (5th percentile on calib)
uv run eye-of-ra evaluate-slice --out reports/milestone_04_slice_eval.json
uv run eye-of-ra ask data/store/9b/img_9b8416ed908b7a5c.jpg                       # Qaitbay test image → identified, 8 citations
uv run eye-of-ra ask data/store/02/img_02f314355c073d06.jpg --question "When was the temple relocated and why?"
uv run eye-of-ra ask data/store/a1/img_a17e405e685d9616.jpg                       # far-OOD (pizza) → abstained
uv run eye-of-ra ask data/store/4f/img_4f91b368ec4dd893.jpg                       # near-OOD (Meroe) → abstained
uv run eye-of-ra ask data/store/a8/img_a847ffa25ff984d6.jpg                       # ambiguous Giza aerial → abstained
uv run eye-of-ra ask data/store/b6/img_b6294c3ad3c974ec.jpg --question "Who built the Sphinx?" --json
python scratch/api_e2e.py                         # in-process ASGI client against create_app(): health, version, identify ×4, ask ×2, 2 error cases
EYE_OF_RA_RUN_MODEL_TESTS=1 pytest tests/integration/test_encoder_real.py        # 1 passed in 10.01s
uv run ruff format --check . ; uv run ruff check . ; uv run mypy ; uv run lint-imports ; uv run pip-audit
uv run pytest --cov --cov-report=term-missing
uv run eye-of-ra validate-registry ; uv run eye-of-ra validate-manifest data/manifests/slice-0.1.0/manifest.jsonl
# the five checks were re-run once more after the last test edit (API 415 case); §6 reports that final run
```

Three code changes were forced by the real data and are part of this milestone: (a) `apply-review` resolves decisions for records demoted in an earlier round through their retained SHA-256 instead of reporting them unknown; (b) split assignment pins a photographer group to one split across identities, distractors and ambiguous images and keeps the best of 32 seeded shuffles against the §6 minimums (DATASET_PROTOCOL.md §4 rules 1–2 updated); (c) the timm transform follows the configured 224 px input instead of the pretrained 518 px default. Each has a test.

## 4. Real data collected (high level)

Source: Wikimedia Commons only, via the MediaWiki API with a descriptive User-Agent and a 0.5 s delay; 1024 px thumbnails re-encoded as EXIF-free JPEG. Candidate → admitted workflow, license table `2026-11-09.1` (exact match, fail closed), 1950 cut-off, 512 px minimum, title exclusions, SHA-1 duplicate check, then contact-sheet review and group-disjoint splits.

Manifest: 1091 records — 668 candidate-stage (423 twins of admitted records, 178 downloaded then excluded at review, 67 excluded on metadata: low resolution 23, out-of-scope title 23, pre-1950 9, not a photograph 7, unverifiable license 4, non-admissible license 1) and 423 admitted from 147 photographer groups. Admitted license classes: reciprocal 291 (CC BY-SA 2.0/3.0/4.0), permissive 66 (CC BY 2.0/3.0/4.0), public domain 66 (CC0, PDM). Validator: `RESULT: OK`, zero group or session leaks, 1 near-duplicate excluded.

| Identity | Downloaded | Excluded at review | Kept | Gallery | Val | Calib | Test | Unassigned | Groups assigned / in test |
|---|---|---|---|---|---|---|---|---|---|
| `lm_great_sphinx` | 80 | 18 | 62 | 31 | 6 | 5 | 10 | 10 | 29 / 9 |
| `lm_hatshepsut_temple` | 100 | 40 | 60 | 24 | 5 | 5 | 22 | 4 | 15 / 2 |
| `lm_abu_simbel_great_temple` | 135 | 52 | 83 | 22 | 9 | 6 | 11 | 35 | 10 / 2 |
| `lm_qaitbay_citadel` | 90 | 24 | 66 | 31 | 9 | 10 | 16 | 0 | 18 / 2 |

M4 minimums per identity (gallery 20, val 5, calib 5, test 10, groups 4 total / 2 test): met for all four. Review exclusions by reason (landmarks): out of scope 74, artifact close-up 36, pre-1950 7, prominent faces 10, not a photograph 6, derivative 1. "Unassigned" are kept images parked by the 40% gallery cap or by group pinning; they stay in the manifest for later releases.

| Distractor set | Category | Downloaded | Kept | Calib | Test | Unassigned |
|---|---|---|---|---|---|---|
| near-OOD | Temple of Kalabsha | 20 | 15 | 13 | 2 | 0 |
| near-OOD | Ramesseum | 20 | 17 | 0 | 0 | 17 (photographer pinned to a gallery split) |
| near-OOD | Pyramids of Meroe | 25 | 24 | 3 | 21 | 0 |
| near-OOD | Temple of Seti I in Abydos | 20 | 13 | 6 | 2 | 5 |
| near-OOD | Esna Temple | 15 | 2 | 2 | 0 | 0 (13 scanned book plates excluded) |
| near-OOD | Red Pyramid | 10 | 7 | 4 | 3 | 0 |
| far-OOD | Pizzas, Bicycles, Living rooms, Forests, Sailboats, Coffee cups | 60 | 59 | 30 | 29 | 0 |
| ambiguous | Giza pyramid complex (`site_giza_necropolis`) | 26 | 15 | — | 12 | 3 |

Set minimums (near-OOD 50, far-OOD 50, ambiguous 10) are met by assigned images: near 56, far 59, ambiguous 12.

Labelling: all 423 admitted records were reviewed on 12-image contact sheets by the AI agent (`labeler = ai-agent:claude-fable-5.1 (contact-sheet review, 2026-11-09)`), with exclusion reasons from DATASET_PROTOCOL.md §3.1 and view types per §3.2; decisions are in `review.json`. No human second labeller has reviewed any label (D-Q19).

## 5. Models and libraries chosen and why

| Stage | Choice | Why |
|---|---|---|
| Image encoder | DINOv2 ViT-S/14, `timm/vit_small_patch14_dinov2.lvd142m` (Apache-2.0), frozen, 224 px, CPU PyTorch 2.15.0+cpu, timm 1.0.31; weights `model.safetensors` SHA-256 `04d27f3400d059fc0cfd7d17dd1909a75bf3ea8fb3eeb48b97cb99e57ee20081` recorded in `gallery_build.json` | The primary architecture option (D-003); smallest DINOv2 that runs comfortably on CPU; self-supervised features generalise to instance retrieval without fine-tuning; weights pinned by hash (NFR-6). |
| Gallery index | NumPy exact cosine search (numpy 2.5.4) | 108 vectors; exact search is the simplest correct baseline (D-016); approximate indexes wait for scale. |
| Abstention | Min similarity and min margin, 5th-percentile quantiles on the calib split (standard library) | D-006 baseline; no learned calibrator before M5. |
| Text evidence | English Wikipedia extracts (CC BY-SA 4.0, revision-pinned) chunked to ~900 chars; in-repository BM25 (k1 1.5, b 0.75) filtered by landmark | Deterministic, offline, no model download; the slice question set is too small to justify a dense retriever (deferred to M6, D-023). |
| Answer | Deterministic template with `[V#]`/`[T#]` citations; citation verifier | D-007 fallback is the baseline; hosted providers are not approved (D-Q3). |
| Decoding and store | Pillow (re-encode JPEG q92, EXIF stripped, size and pixel bounds), dHash near-duplicate check | Privacy defaults (D-009, NFR-5/6); protocol §5.2. |
| Interfaces | argparse CLI; FastAPI 0.162.2 + uvicorn + python-multipart for `/v1/*` | FastAPI was already the §8 candidate; the slice needed only four routes. |
| Collection | httpx client against the MediaWiki API; pydantic slice spec loader | Already in the dependency set; adapters stay outside the domain. |

## 6. Actual test and check results

Run at the end of the milestone work (all in this session, command output in `artifacts/slice-0.1.0/checks_log.txt`); the run after the review correction is in §9 and supersedes the counts below:

| Check | Result |
|---|---|
| `uv run ruff format --check .` | 86 files already formatted |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success: no issues found in 75 source files |
| `uv run lint-imports` | Contracts: 4 kept, 0 broken |
| `uv run pytest --cov --cov-report=term-missing` | 220 passed, 1 skipped (gated real-encoder test), 8.04 s; total coverage 89.08% (fail-under 80) |
| `EYE_OF_RA_RUN_MODEL_TESTS=1 pytest tests/integration/test_encoder_real.py` | 1 passed in 10.01 s |
| `uv run pip-audit` | No known vulnerabilities found |
| `uv run eye-of-ra validate-registry` | RESULT: OK |
| `uv run eye-of-ra validate-manifest data/manifests/slice-0.1.0/manifest.jsonl` | 1091 lines, 1091 schema-valid, RESULT: OK |

Coverage disclosure (statements): `adapters/timm_encoder.py` 0/48 in the default run (covered only by the gated test), `adapters/contact_sheets.py` 12/40 (27%), `application/build_corpus.py` 5/12, `interfaces/cli_slice.py` 68/182 (command bodies are exercised by the real runs above, not by pytest), `interfaces/composition.py` 40/57, `adapters/corpus.py` 29/43 (Wikipedia client), `adapters/manifest_io.py` 31/39. Domain, `api.py`, `splits.py`, `build_gallery.py` and `cli.py` are at 100%.

Baseline on the frozen test split (`reports/milestone_04_slice_eval.json`; the reference to beat, not a benchmark):

| Measure | Value |
|---|---|
| Primary test images | 59 (Sphinx 10, Hatshepsut 22, Abu Simbel 11, Qaitbay 16) |
| Identified correctly / wrong / abstained | 48 / 1 / 10 (accuracy on all 59: 0.814; error rate 0.017; abstention 0.169) |
| Recall@5 of the true identity | 0.983 (58/59) |
| Per identity correct/wrong/abstained | Sphinx 10/0/0; Abu Simbel 11/0/0; Qaitbay 16/0/0; Hatshepsut 11/1/10 (the one error predicted Qaitbay) |
| Far-OOD false accepts | 0/29 (0.0%) |
| Near-OOD false accepts | 18/28 (64.3%); on calib 7/28 (25.0%) |
| Ambiguous Giza images | 12/12 site-level-or-abstain (1.00) |
| Calibration (calib split) | 26 in-distribution, 1 false rejection (3.8%); thresholds min similarity 0.668, min margin 0.089 |

End-to-end runs: `ask` identified the Qaitbay and Abu Simbel test images with five visual citations and three text citations each (questions answered from the article chunks), and abstained with `low_similarity` on the far-OOD, near-OOD and ambiguous images. API in-process run (`artifacts/slice-0.1.0/api_e2e_result.json`): `/v1/health` ok; `/v1/version` reports package 0.4.0.dev0, model id, gallery size 108, license table `2026-11-09.1`; `/v1/identify` 200 on four images (identified Qaitbay 0.830 and Hatshepsut 0.908; unknown on pizza 0.089 and Meroe 0.562) with per-request `timings_ms.total` 68–180 ms; `/v1/ask` 200 with 4 sentences and 8 citations (93 ms), abstained on the far-OOD image; undecodable uploads return 400 (a decodable image of a disallowed type returns 415, covered by `tests/integration/test_api.py`). CLI wall-clock per `ask` call was about 10.6 s, dominated by process start and model load.

## 7. Known limitations

- **Single, non-human labeller.** Every label and exclusion was decided by the AI agent from contact sheets; protocol §3.3 (human second labeller, κ ≥ 0.80) is unmet. Slice labels are provisional until the D-Q19 audit; errors in them would move the baseline numbers.
- **Author concentration.** Abu Simbel's gallery is 22 images from one uploader (capped at 40%, 35 images parked); Hatshepsut's test split is 22 images from 2 groups, and its 10 abstentions are concentrated there (interiors, reliefs and Osiride-pillar details that the 224 px CLS embedding does not match to exterior-heavy gallery images). Group counts meet the M4 minimums but not the Gate B ones (8 total / 3 test).
- **Near-OOD false accepts are high** (64% on test vs 25% on calib): Meroe pyramids and Red Pyramid images are accepted as Sphinx or Giza-like scenes, and Theban temples as Hatshepsut. A 5th-percentile threshold on 26 calib images is coarse; this is the M5 unknown-detection problem, measured here, not solved.
- **Confidence is not calibrated** (monotone rescaling, D-006 baseline); no bootstrap intervals were computed because splits are too small for them to carry meaning.
- **Text evidence is lexical only**, English only, from four Wikipedia articles; passage quotes can end mid-sentence at chunk boundaries (seen in the Abu Simbel answer). The share-alike reading for derived artifacts (D-Q15) is still outstanding.
- **Parked data.** 49 kept landmark images, 22 near-OOD and 3 ambiguous images are `unassigned` because of the gallery cap and cross-identity group pinning; 13 of 15 Esna Temple files were scanned plates. Protocol §4 rule 2 now keeps the best of 32 shuffles, which trades share fidelity for minimum compliance.
- **Coverage gaps** named in §6; the encoder is tested only when `EYE_OF_RA_RUN_MODEL_TESTS=1`; no live test hits Wikimedia; `serve` was exercised through an in-process ASGI client, not as a running uvicorn process; CI has not run since Milestone 3.
- **Scope.** Four identities, CPU only, no GPU, no hosted model, no Arabic content, no UI; latency figures are single-machine wall clocks after warm-up.

## 8. Does Milestone 4 pass locally?

Yes, on local evidence, pending independent review; the review finding in §9 is corrected and the manifest validates under the enforced `uri` format. Against the PROJECT_SPEC.md §8 acceptance check and the milestone brief: a real dataset was collected and validated under the protocol with the M4 minimums met by assigned images (§4); the end-to-end flow runs from the documented commands on real images (§3); the system identifies or abstains with an explicit reason; visual and text evidence carry source URL, license and attribution; the answer is grounded with verified citations or abstains; far-OOD, near-OOD and ambiguous inputs are handled explicitly and measured; the five checks and both validators are green (§6); every component is the simplest adapter per stage (§5); all numbers above come from this session's runs. Items that are **not** satisfied by local evidence and must be weighed by the reviewer: human labelling (§3.3 of the protocol, D-Q19), CI execution, and the high near-OOD false-accept rate, which the baseline records rather than resolves. Milestone 5 has not been started.

## 9. Final review correction (2026-11-09): manifest URLs and cross-platform URI validation

**Finding (independent Linux review).** `tests/integration/test_slice_data.py::test_collected_slice_manifest_validates` failed: 265 of 1091 manifest records carried `source_url` values rejected by JSON Schema `format: uri` (Commons titles with Arabic, Cyrillic or accented characters, and unescaped quotation marks).

**Root cause, two parts.** (a) The Commons adapter built the page URL as the base plus the raw title with spaces replaced by underscores, with no percent-encoding. (b) jsonschema enforces `format: uri` only when an RFC 3986 library is importable; none was installed in the Windows development environment, so the check was silently skipped here and the manifest "validated", while the reviewer's Linux environment had the library and rejected the records. Reproduced locally after installing the library: 265 schema failures (826 of 1091 valid) before the repair, 0 after.

**Changes (code).**
- `domain/urls.py` (new, standard library): `quote_path` (RFC 3986 percent-encoding of raw text, `%` included) and `normalize_url` (repairs an existing absolute URL: keeps valid `%XX` escapes, encodes other disallowed characters as UTF-8, escapes a stray `%`, IDNA-encodes a non-ASCII host, leaves valid query strings untouched; idempotent).
- `domain/sources.py`: `commons_file_page_url(title)` builds the canonical page URL with MediaWiki's own encoding set (`&`, `+`, `'`, `=` escaped; `;:@$!*(),/` kept), so URLs match what Wikimedia emits and decode back to exactly the stored title; `adapters/commons_client.py` uses it. `source_item_id` remains the identity.
- `adapters/schema_checker.py`: fails closed; refuses to start when a `format` used by the schema has no registered checker (`SchemaLoadError`). `rfc3986-validator` 0.1.1 (MIT, pure Python, 6.8 kB sdist) added as a runtime dependency; `uv.lock` updated.
- `application/normalize_urls.py` + CLI `eye-of-ra normalize-urls`: rewrites only URL fields (Commons `source_url` rebuilt from the title; other sources and `author_url`/`license_url` via `normalize_url`), writes `MANIFEST_SHA256`, validates; idempotent.
- `interfaces/cli.py`: output streams tolerate console encodings (`errors="backslashreplace"`), after `validate-manifest` crashed on cp1252 while printing an Arabic URL.
- `data/manifest.schema.json`: `source_url` description; new documented invalid example (raw non-ASCII `source_url`).
- Tests: `tests/unit/test_urls.py` (Unicode titles in Arabic, Cyrillic and Latin-1, quotation marks, reserved characters, `?`/`#`/`%` in titles, already-encoded URLs not double-encoded, valid query strings untouched, idempotency, IDNA host, relative reference rejected; every result checked with the jsonschema `uri` checker), `tests/unit/test_normalize_urls.py` (repair touches only URL fields, idempotent, non-Commons source), `test_commons_client.py` (Unicode and quoted title → ASCII page URL), `test_collect_review_splits.py` (a Unicode-titled synthetic file flows through collection and the validator), `test_schema_examples.py` (non-ASCII `source_url` rejected, encoded form accepted; checker refuses to start without a `uri` checker), `test_cli.py` (`normalize-urls` end to end on a synthetic manifest; console-encoding tolerance). Synthetic fixtures now build page URLs through the same function.

**Manifest repair (no redownload, no label, split, hash or membership change).**

```
uv run eye-of-ra normalize-urls
{"records": 1091, "records_changed": 282, "fields_changed": {"source_url": 282},
 "manifest_sha256": "cf0cad0979205c781ffb3b09dc7197d7d011e743c04e1359cb9263244f5f926f"}
manifest validation: OK (1091 records)
```

Field-by-field comparison against the pre-repair copy (SHA-256 `98dcfddae4d878ddd4c6fefc2f283a852331a9a9f9622b8bd82ba2567eaeb543`): 282 records differ, all in `source_url` only; `candidate_id`, `source_item_id`, `image_id`, `sha256`, `phash`, labels, splits and record count are identical; every repaired URL decodes back to its stored title. Of the 282, 265 were the invalid URLs and 17 were valid URLs re-encoded to MediaWiki's canonical form (`'` → `%27` in 13, `&` → `%26` in 2, `+` → `%2B` in 2). 98 of the changed records are admitted. No build artifact embeds URLs (gallery index, calibration, split report and review file checked), so the gallery, thresholds and the evaluation JSON are untouched and the metrics in §6 are unchanged.

**Check results after the correction (this session; `artifacts/slice-0.1.0/checks_log.txt`).**

| Check | Result |
|---|---|
| `uv run ruff format --check .` | 90 files already formatted |
| `uv run ruff check .` | All checks passed |
| `uv run mypy` | Success: no issues found in 79 source files |
| `uv run lint-imports` | Contracts: 4 kept, 0 broken |
| `uv run pytest --cov --cov-report=term-missing` | 242 passed, 1 skipped (gated real-encoder test); total coverage 89.73%; new modules at 100% |
| `uv run pytest tests/integration/test_slice_data.py -v` | 5 passed (includes the previously failing real-manifest validation) |
| `uv run pip-audit` | No known vulnerabilities found (rfc3986-validator included) |
| `uv run eye-of-ra validate-registry` | RESULT: OK |
| `uv run eye-of-ra validate-manifest data/manifests/slice-0.1.0/manifest.jsonl` | 1091 lines, 1091 schema-valid, RESULT: OK |

**Cross-platform status, stated plainly.** Linux was not executed in this session (no Linux environment on this machine; CI has not run because nothing has been pushed). What is verified: the Windows environment now performs the same `uri` check the reviewer's environment did, reproduced the identical 265-record failure before the repair, and passes after it; the checker refuses to start wherever the format library is absent, so a silent platform difference of this kind cannot recur. The Linux run itself remains for the reviewer or the first CI run.

## 10. Final review correction, part 2 (2026-11-09): manifest checksum on Windows

**Finding.** `MANIFEST_SHA256` did not match the manifest file on Windows. `write_manifest` wrote the JSON Lines text through a text-mode write, which turns every `\n` into `\r\n` on Windows, while the digest was computed over the LF text: the file hashed to `d39a1604b50c8e789a7456f0b67793d27211578c5620c93f167696ba5195cb61` (1091 CRLF line endings) against the recorded `cf0cad0979205c781ffb3b09dc7197d7d011e743c04e1359cb9263244f5f926f`.

**Fix.** `adapters/manifest_io.py` now encodes the payload once as UTF-8 with LF line endings, writes those exact bytes with `write_bytes`, hashes those same bytes, and writes the checksum file as bytes too (LF, no platform translation). Regression tests: `tests/unit/test_manifest_io.py` (bytes written contain no `\r`, their SHA-256 equals the returned digest and the checksum file, UTF-8 kept, round trip, rewriting the same records is byte-identical) and `tests/integration/test_slice_data.py::test_collected_manifest_checksum_matches_the_file_bytes_on_this_platform` (the real manifest's bytes hash to its recorded checksum and contain no `\r`). The integration test failed before regeneration and passes after it.

**Regeneration without record changes.** `uv run eye-of-ra normalize-urls` rewrote the file in place: `records_changed: 0`, validation OK (1091 records). The manifest now has 0 CRLF and 1091 LF line endings (1,496,247 bytes); its byte hash equals `MANIFEST_SHA256`, which is unchanged at `cf0cad09…` because that value was always the hash of the LF content. A field-by-field diff against the pre-regeneration copy shows 0 changed records. No image was downloaded, no model rebuilt, metrics untouched.

**Checks after the fix** (`artifacts/slice-0.1.0/checks_log.txt`, `artifacts/slice-0.1.0/checksum_fix_log.txt`): `ruff format --check` 91 files already formatted; `ruff check` all checks passed; `mypy` no issues in 80 source files; `lint-imports` 4 kept, 0 broken; `pytest --cov` 245 passed, 1 skipped, coverage 89.73%; `pip-audit` no known vulnerabilities; `validate-registry` OK; `validate-manifest` 1091 records OK.

**Note.** The other generated text files (`review.json`, `split_report.json`, `data/corpus/slice-0.1.0/*`) also carry CRLF on this machine; they have no checksum file, `.gitattributes` normalizes them to LF on commit, and they were not changed here.

## 11. Erratum (2026-11-09, found in the Milestone 5 independent review)

The statement in §7 that Abu Simbel's gallery was "capped at 40%" is wrong. The cap routine measured a group's share against the pre-parking pool (the gallery plus the group's own parked surplus), so the 0.1.0 galleries as built were: Sphinx 16/31 = 51.6 %, Hatshepsut 11/24 = 45.8 %, Abu Simbel 22/22 = 100 % (a single photographer), Qaitbay 12/31 = 38.7 %. Protocol §4 rule 4 was not met for three identities in dataset 0.1.0. The numbers and splits in this report are unchanged (splits are frozen per version); the corrected cap, the dry run and the consequences are in reports/milestone_05_recognition_ood.md §9 and DECISIONS.md D-026.
