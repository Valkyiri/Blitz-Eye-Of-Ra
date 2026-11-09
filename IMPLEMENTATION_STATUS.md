# Blitz: Eye of Ra — Implementation Status

**Updated:** 2026-11-09 · **Current milestone:** 4 (Thin end-to-end vertical slice) — implemented on real data; final review corrections applied (manifest URLs percent-encoded, `uri` format enforced on every platform; manifest written as LF bytes with a byte-exact checksum); all local checks green; **awaiting independent final review** · **Next:** 5 (not started; Gate B inside it)

## 1. Repository state (verified 2026-11-09)

- Working directory `E:\Blitz Eye Of Ra`; remote `origin` = `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git`.
- Branch `main` has three commits by the repository owner: `1379f30` (Milestone 1), `38b4e5c` (Milestone 2), `2241d1a` (Milestone 3).
- Uncommitted Milestone 4 work: 21 modified files (`pyproject.toml`, `uv.lock`, `.gitignore`, `.env.example`, `README.md`, `CLAUDE.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `data/DATASET_PROTOCOL.md`, `data/manifest.schema.json`, `src/eye_of_ra/__init__.py`, `adapters/manifest_io.py`, `adapters/schema_checker.py`, `config/settings.py`, `domain/evidence.py`, `domain/recognition.py`, `interfaces/cli.py`, `tests/integration/test_cli.py`, `tests/integration/test_schema_examples.py`, `tests/unit/test_settings.py`, this file) and 53 new files (26 package modules including `domain/urls.py` and `application/normalize_urls.py`, 15 test files, `data/slice/slice-0.1.0.json`, `data/manifests/slice-0.1.0/` (manifest, hash, review, split report), `data/corpus/slice-0.1.0/` (chunks, corpus record), `reports/milestone_04_slice_eval.json`, `reports/milestone_04_vertical_slice.md`). Nothing committed or pushed in this milestone.
- Git-ignored, machine-local: 601 collected images (275 MB) under `data/store/`, the gallery index, calibration file, contact sheets and logs under `artifacts/slice-0.1.0/`, and the DINOv2 weights in the Hugging Face cache.

## 2. Milestone tracker

Roadmap per D-014; deliverables and acceptance checks in PROJECT_SPEC.md §8. Evidence gates follow Milestones 3, 6, 9, 12; data gates A and B are in data/DATASET_PROTOCOL.md §6.

| # | Milestone | Status | Evidence |
|---|---|---|---|
| 1 | Architecture and specification | **Approved and committed** (`1379f30`) | PROJECT_SPEC.md, ARCHITECTURE.md, DECISIONS.md |
| 2 | Data feasibility and landmark taxonomy | **Approved and committed** (`38b4e5c`); A-4 deferred to Gate B by design | reports/milestone_02_review.md, reports/milestone_02_commons_probe.json, data/* |
| 3 | Engineering foundation (Gate 1) | **Approved and committed** (`2241d1a`); CI workflow present, first run still pending a push | reports/milestone_03_gate1.md |
| 4 | Thin end-to-end vertical slice (4 landmarks, real data) | Implemented; slice runs from documented commands on real images; M4 minimums met; Linux review finding (265 non-URI `source_url` values) corrected without recollection; local checks green; **passes locally, awaiting independent final review; Linux run outstanding** | reports/milestone_04_vertical_slice.md (§9 correction), reports/milestone_04_slice_eval.json, data/manifests/slice-0.1.0/, data/slice/slice-0.1.0.json |
| 5 | Visual recognition and unknown detection (Gate B inside) | Not started | — |
| 6 | Knowledge corpus and text retrieval (Gate 2) | Not started | — |
| 7 | Visual retrieval and multimodal evidence fusion | Not started | — |
| 8 | Grounded generation and citation verification | Not started | — |
| 9 | Research validation, ablations and benchmarking (Gate 3) | Not started | — |
| 10 | Versioned API and minimal demonstration UI | Not started (the slice API v1 is the seed) | — |
| 11 | Security, reliability, performance and observability hardening | Not started | — |
| 12 | Release, reproducibility and portability (Gate 4) | Not started | — |

## 3. Milestone 4 results (2026-11-09)

- Slice identities (D-022): `lm_great_sphinx`, `lm_hatshepsut_temple`, `lm_abu_simbel_great_temple`, `lm_qaitbay_citadel`. Spec `data/slice/slice-0.1.0.json` (seed 20261109); split version `splits-slice-0.1.0-seed20261109`.
- Real dataset collected from Wikimedia Commons under the protocol: 1091 manifest records (668 candidate-stage, 423 admitted), 601 downloaded files, 147 photographer groups. Admitted licenses: 291 reciprocal (CC BY-SA), 66 permissive (CC BY), 66 public domain (CC0, PDM). Every record validates (`RESULT: OK`); no group or session leaks; one near-duplicate excluded.
- Splits (gallery / val / calib / test / unassigned): Sphinx 31/6/5/10/10, Hatshepsut 24/5/5/22/4, Abu Simbel 22/9/6/11/35, Qaitbay 31/9/10/16/0; near-OOD 28 calib + 28 test (22 unassigned because their photographers were pinned to identity splits), far-OOD 30 + 29, ambiguous Giza 12 test. All M4 per-identity minimums (20/5/5/10, groups 4 total and 2 in test) and set minimums (near 50, far 50, ambiguous 10) are met by assigned images.
- Pipeline (D-023): DINOv2 ViT-S/14 (timm, CPU, weights pinned by SHA-256) → NumPy exact cosine gallery (108 vectors) → abstention policy from the calib split (min similarity 0.668, min margin 0.089) → visual evidence with Commons provenance → BM25 over 76 revision-pinned Wikipedia chunks → template answer with `[V#]`/`[T#]` citations and a citation verifier. CLI `ask` and API v1 (`/v1/health`, `/v1/version`, `/v1/identify`, `/v1/ask`) exercised on real test images.
- Baseline on the frozen test split (not a benchmark): 59 primary images → 48 correct, 1 wrong, 10 abstained (all Hatshepsut); recall@5 0.983; far-OOD false accepts 0/29; near-OOD false accepts 18/28; ambiguous site-or-abstain 12/12. Per-request latency through the API on CPU: 68–180 ms identify, 93 ms ask (after model load).
- Protocol change: §4 rules 1–2 now pin a photographer group to one split across identities, distractors and ambiguous images, and keep the best of 32 seeded shuffles against the §6 minimums (needed because several Commons uploaders photographed more than one slice landmark).
- Decisions: D-022 and D-023 added (Provisional); D-Q3, D-Q4, D-Q14, D-Q15 annotated; D-Q19 opened (human audit of the agent-performed label review). ARCHITECTURE.md §8 rows for API, ML runtime, encoder, index, sparse retrieval and generator marked with the slice picks.
- Final review correction (2026-11-09): the independent Linux review found 265 `source_url` values that are not RFC 3986 URIs (raw Unicode and quotation marks from Commons titles) and that the Windows environment had skipped the `uri` format check for lack of an RFC 3986 library. Fixed at the adapter boundary (`commons_file_page_url`, MediaWiki-style percent-encoding), the schema checker now fails closed when a format has no checker, `rfc3986-validator` is a runtime dependency, and `eye-of-ra normalize-urls` repaired the existing manifest in place: 282 `source_url` values rewritten (265 invalid plus 17 re-encoded to canonical form), no other field changed, no image redownloaded, labels, splits, hashes and metrics unchanged. Details in reports/milestone_04_vertical_slice.md §9.
- Final review correction, part 2 (2026-11-09): `MANIFEST_SHA256` was the hash of LF text while Windows text-mode writes produced a CRLF file. `write_manifest` now writes UTF-8 LF bytes and hashes exactly those bytes; a unit test checks the writer and an integration test checks the real file. The manifest was regenerated with 0 record changes (digest unchanged, file bytes now match). Details in reports/milestone_04_vertical_slice.md §10.

## 4. Verification log

Checked in Milestone 4 (final run after both review corrections, this session; full output in the gate report §6, §9 and §10):
- `uv run ruff check .` → all checks passed; `uv run ruff format --check .` → 91 files already formatted.
- `uv run mypy` (strict, src + tests) → no issues in 80 source files.
- `uv run lint-imports` → 4 contracts kept, 0 broken.
- `uv run pytest --cov --cov-report=term-missing` → 245 passed, 1 skipped (real-encoder test, gated by `EYE_OF_RA_RUN_MODEL_TESTS`); total coverage 89.73% (fail-under 80). The gated encoder test passed separately with the variable set (1 passed). `tests/integration/test_slice_data.py` → 6 passed, including the real-manifest validation the Linux review had seen fail and the byte-exact checksum check.
- `uv run pip-audit` → no known vulnerabilities.
- `uv run eye-of-ra validate-registry` → `RESULT: OK`; `uv run eye-of-ra validate-manifest data/manifests/slice-0.1.0/manifest.jsonl` → 1091 records, 1091 schema-valid with the `uri` format enforced, `RESULT: OK`.
- End-to-end: `collect-slice` (+3 `--append` top-ups), `contact-sheets`, `apply-review` (4 rounds), `assign-splits`, `build-corpus`, `build-gallery`, `calibrate`, `evaluate-slice`, `ask` on seven real images, API routes via an in-process client.

**Not** verified:
- CI has not run (nothing pushed since Milestone 3). The URL correction was reproduced and verified on Windows with the RFC 3986 checker installed; it has not been executed on Linux in this session.
- Labels were reviewed by the AI agent only (D-Q19); no human second labeller and no κ yet. Slice labels are provisional.
- `adapters/timm_encoder.py` and `adapters/contact_sheets.py` are outside the default test run (encoder covered only by the gated test; contact sheets by the real run); `commons_client.py` network paths and `cli_slice.py` command bodies are covered by fakes and the real runs, not by integration tests against Wikimedia.
- Confidence values are monotone rescalings, not calibrated probabilities; no bootstrap confidence intervals were computed (the test split is too small for them to be meaningful).
- Linux behaviour (CI target) untested locally; `serve` was started only as an in-process ASGI client, not as a long-running uvicorn process under load.

## 5. Blocked on

1. Independent review of Milestone 4 (this report and the gate artifacts) and the owner's commit; CI run after the push.
2. D-Q19: human audit of the slice labels before any slice image counts toward Gate B.
3. Milestone 5 go-ahead, including GPU access (D-Q2) if the encoder benchmark needs it, and the collection go-ahead for the full shortlist.

Deferred and not blocking: D-Q2 (before M5 benchmark), D-Q3 (before M8), D-Q7 (before M11), D-Q14 (M5 evidence), D-Q15 (before Flickr or release), D-Q16 (Gate B), D-Q18 (before M12). Resolved: D-Q5, D-Q8, D-Q10, D-Q11, D-Q12, D-Q17.

## 6. Milestone 5 entry conditions (not started)

- Milestone 4 approved and committed; CI green on the pushed branch.
- D-Q19 audit plan agreed (who labels, κ target per protocol §3.3).
- Then: extend collection to the shortlist under the protocol (bulk collection needs its own go-ahead, D-018), benchmark encoders and unknown-detection against the D-023 baseline, run Gate B.
