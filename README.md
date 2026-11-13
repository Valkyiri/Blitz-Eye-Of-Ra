# Blitz: Eye of Ra

Egyptian tourism intelligence engine: identify the landmark in a tourist photograph, retrieve visual and textual evidence, and answer with citations or abstain. Independently developed; see [PROJECT_SPEC.md](PROJECT_SPEC.md) for scope, [ARCHITECTURE.md](ARCHITECTURE.md) for structure, [DECISIONS.md](DECISIONS.md) for the decision log and [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) for where the work stands.

**Current state:** Milestone 10 (versioned HTTP API, OpenAPI contract and demonstration page) is implemented and awaits the owner's review: `uv run eye-of-ra serve` runs a working demonstration on the four landmarks of dataset 0.2.0 (see [Demonstration](#demonstration); reports/milestone_10_api_demo.md; D-036). It is a research demonstration and changes no research status. Milestone 9 (research validation on the frozen test split) is complete as engineering work and **Gate 3 is not passed**: AC-4 is not met, AC-1 is met only for the recognizer, and AC-10, AC-11, AC-12 and AC-14 await human audits (reports/milestone_09_research_validation.md; D-034, D-035). Milestone 8 (grounded answers, claim verification and safe abstention) is reviewed and committed. Criteria that need human validation are DELEGATED / PENDING (D-032): the audit packages are prepared (image labels, an independent retrieval set, the answers in reports/milestone_08_answer_audit/), an independent developer will work through them after the last milestone, and nothing here claims research or release acceptance for those criteria; Milestone 7 is reviewed and committed. Answers quote verbatim, cited source statements chosen by rules, state uncertainty and abstain when the sources do not answer; no language model is used. Answer correctness has not been audited by a human (IMPLEMENTATION_STATUS.md). Four landmarks (Great Sphinx, Mortuary Temple of Hatshepsut, Great Temple of Abu Simbel, Citadel of Qaitbay) run through the whole pipeline: image → frozen DINOv2 embedding → gallery nearest neighbour with calibrated abstention (dataset 0.2.0, Milestone 5) → diverse, de-duplicated, provenance-checked reference photographs (Milestone 7) → text evidence from a 205-chunk corpus of revision-pinned Wikipedia, Wikivoyage and Wikidata text through a hybrid lexical retriever (Milestone 6) → deterministic grounded answer (verbatim source statements chosen by rules; the Milestone 4 template stays selectable) with `[V#]`/`[T#]` citations, a stated calibrated confidence, support scores and coverage flags, or abstention. **Gate B remains open** (gallery concentration in three identities; human label audit pending) and Gate 2's independent evaluation is pending; see IMPLEMENTATION_STATUS.md.

## Setup

Requirements: Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). Everything installs into a project-local `.venv` from the lock file (CPU PyTorch included; no GPU needed).

```bash
uv sync
```

Without uv (unpinned, for reference only): `python -m venv .venv`, activate it, then `pip install -e . --group dev`.

## Everyday commands

| Purpose | Command |
|---|---|
| Lint and format check | `uv run ruff check . && uv run ruff format --check .` |
| Type check | `uv run mypy` |
| Architecture boundaries | `uv run lint-imports` |
| Tests with coverage | `uv run pytest --cov --cov-report=term-missing` |
| Dependency vulnerability audit | `uv run pip-audit` |
| Validate the landmark registry | `uv run eye-of-ra validate-registry` |
| Validate a manifest | `uv run eye-of-ra validate-manifest data/manifests/slice-0.2.0/manifest.jsonl` |
| Validate the text corpus and the evaluation question set | `uv run eye-of-ra check-corpus --questions data/corpus/eval/questions-0.1.0.json` |
| Check the committed API contract against the application | `uv run eye-of-ra openapi --check` |

All five checks must pass before a milestone acceptance artifact is written; CI runs the same commands. The real-encoder smoke test and the real-pipeline regression test (`tests/integration/test_pipeline_real.py`, needs the built slice-0.2.0 gallery and calibration) run only with `EYE_OF_RA_RUN_MODEL_TESTS=1`.

## Slice workflow

Every command takes `--spec` (default `data/slice/slice-0.2.0.json`, the current dataset version; `EYE_OF_RA_SLICE_SPEC_PATH` sets it for `ask` and `serve`); paths derive from the slice id. Steps 1–3 talk to Wikimedia and are run only when a milestone authorizes collection; the rest work offline once the data exists. Images live in the git-ignored `data/store/`, build outputs in `artifacts/`.

| Step | Command | Output |
|---|---|---|
| 1. Collect candidates and admit downloads (`--append` tops up to the spec targets without re-fetching) | `uv run eye-of-ra collect-slice [--append]` | `data/manifests/<slice>/manifest.jsonl` + `MANIFEST_SHA256`, images in `data/store/` |
| 2. Render contact sheets of unreviewed records | `uv run eye-of-ra contact-sheets` | `artifacts/<slice>/contact_sheets/sheet_NN.jpg`, `sheet_index.json` |
| 3. Apply label review decisions (cumulative `review.json`) | `uv run eye-of-ra apply-review [--review file]` | reviewed manifest |
| 4. Deduplicate and assign source-grouped splits, then validate | `uv run eye-of-ra assign-splits` | manifest with splits, `split_report.json` |
| 4b. Repair URL fields of an existing manifest as RFC 3986 URIs (idempotent; nothing else changes), then validate | `uv run eye-of-ra normalize-urls` | manifest + `MANIFEST_SHA256` |
| 4c. Extend a frozen dataset version: pin every previously placed group, route new groups into the reserved `holdout` split, use the Gate B minimums | `uv run eye-of-ra assign-splits --spec data/slice/slice-0.2.0.json --gate-b --holdout --freeze-from data/manifests/slice-0.1.0/manifest.jsonl` | manifest with splits, `split_report.json` |
| 4d. Gate B readiness report (per-identity minimums, groups, concentration, sets, license census, leaks, human-audit status) | `uv run eye-of-ra gate-b` | `data/manifests/<slice>/gate_b_report.json` |
| 4e. Human label-audit package: blind contact sheets, answer template, instructions (status stays pending until a person answers) | `uv run eye-of-ra audit-package` then `uv run eye-of-ra audit-agreement --answers answers.json [--apply]` | `artifacts/<slice>/audit/`, `data/manifests/<slice>/audit/` |
| 5. Build the text corpus from the source catalogue (Wikipedia, Wikivoyage, Wikidata; licenses read from the wikis' rights declarations; scopes, de-duplication, conflict and alias extraction; exits 1 if a source is unavailable) | `uv run eye-of-ra build-corpus [--sources data/corpus/sources.json]` | `data/corpus/<slice>/chunks.jsonl`, `corpus.json`, `aliases.json` |
| 5b. Validate the corpus fail-closed, check a question set's gold passages, compare recorded revisions with the live wikis | `uv run eye-of-ra check-corpus [--questions file] [--freshness]` | report on stdout, `RESULT: OK` or `FAILED` |
| 5c. Evaluate retrieval variants on the question set (oracle, alias-detected and unfiltered landmark modes; `--predicted-split val` adds the recognizer's predicted ids) | `uv run eye-of-ra evaluate-retrieval [--retrievers ...] [--k 5] [--predicted-split val] [--out file]` | `artifacts/<slice>/retrieval_eval.json` (Recall@k, MRR, nDCG, contamination, abstentions, provenance validity, latency, paired comparison) |
| 5d. Evaluate visual evidence and fusion policies on the development splits (`val`, `calib`; the frozen test split and the holdout are refused) | `uv run eye-of-ra evaluate-fusion [--policies baseline,diverse] [--max-questions 3] [--latency-sample 16] [--out file]` | `artifacts/<slice>/fusion_eval.json` (visual Recall@k, evidence diversity, duplicate pairs, abstention preservation, text recall and contamination under the predicted identity, latency) |
| 5e. Evaluate answer policies on the answer set, an injection suite and the development images (`val`, `calib` only) | `uv run eye-of-ra evaluate-answers [--variants template,grounded,…] [--latency-sample 16] [--out file]` | `artifacts/<slice>/answer_eval.json` (six answer classes against the gold, coverage, unsupported answers, notices, claim-level verification results, citation precision, injections and a false-statement control, abstention preservation, latency) |
| 5g. Record or check exactly which source is on disk (tracked or not); a report made from an uncommitted tree names only its base commit | `uv run eye-of-ra source-snapshot [--out file] [--check file]` | SHA-256 fingerprint of the **code**: `src/`, `tests/`, `pyproject.toml`, `uv.lock` with per-file hashes (e.g. reports/milestone_08_source_snapshot_final.json) |
| 5h. Record or check the **data** an evaluation reads, separately from the code | `uv run eye-of-ra evaluation-inputs [--out file] [--check file] [--evaluation report.json]` | Per-file hashes and fingerprints of the repository inputs (registry, slice specifications, manifests and sidecars, corpus, source catalogue, evaluation sets) and of the machine-local build artifacts (gallery, calibration, embedding cache); models by identifier and recorded weights checksum (e.g. reports/milestone_08_evaluation_inputs.json) |
| 5f. Write the blind package for the human audit of the answers, and score returned annotations (fails on incomplete ones) | `uv run eye-of-ra answer-audit-package [--out dir] [--check]`, `uv run eye-of-ra answer-audit-bundle --out folder [--second-annotator]` (the files an annotator receives; never `key.json`), then `uv run eye-of-ra answer-audit-score --answers a.csv --claims c.csv [--second-answers … --second-claims …]` | `reports/milestone_08_answer_audit/` (instructions, review sheet, blind items, empty templates, second-annotator sample, key, status); `result.json` with claim support (AC-10) and agreement |
| 6. Embed the gallery split (downloads the pinned DINOv2 weights on first run) | `uv run eye-of-ra build-gallery` | `artifacts/<slice>/gallery/` (vectors, metadata, build record with weight SHA-256) |
| 6b. Cache embeddings of every admitted image for one encoder (research) | `uv run eye-of-ra embed-splits [--encoder NAME --image-size N]` | `artifacts/<slice>/embeddings/` |
| 6c. Compare recognizers and abstention rules on cached embeddings (val and calib only; the `--phase final` path that scored the test split in Milestone 5 is closed, D-033) | `uv run eye-of-ra benchmark --phase select` | `artifacts/<slice>/benchmark_select.json` |
| 7. Fit the abstention policy on the calib split (recognizer and score rule selectable; defaults reproduce the Milestone 4 baseline) | `uv run eye-of-ra calibrate [--recognizer NAME --rule RULE --frr-target 0.05]` | `artifacts/<slice>/calibration.json` (format version 2 with dataset and encoder identifiers) |
| 8. Evaluate a development split under the stored calibration (the frozen test split is scored only by the Gate 3 batch, D-033) | `uv run eye-of-ra evaluate-slice [--split val\|calib] [--out file]` | `artifacts/<slice>/slice_eval_<split>.json` (false rejection, near/far-OOD false accepts, accuracy, per-landmark errors, intervals) |
| 8b. Gate 3 research evaluation: rehearse the whole batch on development data, freeze it, run it once on the test split, render the report (protocol: [reports/milestone_09_test_access_protocol.md](reports/milestone_09_test_access_protocol.md)) | `uv run eye-of-ra gate3-evaluate --split val\|calib` (rehearsal), `uv run eye-of-ra gate3-preregister`, `uv run eye-of-ra gate3-evaluate --final` (one run; refused afterwards), `uv run eye-of-ra gate3-report --update\|--check\|--manifest file\|--check-manifest file` | `artifacts/<slice>/gate3/` (rehearsals, per-stage saves); `reports/milestone_09_preregistration.json`, `…_test_access_ledger.json`, `…_gate3_eval.json` (AC-1 to AC-14, ablations, error taxonomy, rows), `…_research_validation.md`, `…_reproducibility.json`; the figures `reports/milestone_09_plots/*.svg` are generated and git-ignored (D-008): run `uv run eye-of-ra gate3-report --update` once after cloning, before the test suite, which compares them with the result |
| 9. Ask about one image | `uv run eye-of-ra ask photo.jpg [--question "..."] [--json]` | decision, evidence ids, cited answer or abstention |
| 10. Serve the API and the demonstration page (loads the model first; stops with the reason if the slice is not built) | `uv run eye-of-ra serve [--host 127.0.0.1] [--port 8000]` | The page at `/`; the API under `/v1` (see [Demonstration](#demonstration)) |
| 11. Write or check the committed API contract | `uv run eye-of-ra openapi [--check] [--out file]` | `contracts/openapi-v1.json`, generated from the application; `--check` exits 1 when it is stale |

Uploaded images are decoded in memory, size- and pixel-bounded, never written to disk and never logged. Questions are normalised, stripped of control characters and bounded to 500 characters (HTTP 422 beyond). The text retriever is `EYE_OF_RA_TEXT_RETRIEVER` (default `hybrid`; `bm25` reproduces the Milestone 4 baseline) and the fusion policy is `EYE_OF_RA_FUSION_POLICY` (default `diverse`; `baseline` reproduces the Milestone 4 evidence order), both shown in `/v1/version`; the corpus rules are in [data/corpus/CORPUS_PROTOCOL.md](data/corpus/CORPUS_PROTOCOL.md). The answer policy is `EYE_OF_RA_ANSWER_POLICY` (default `grounded`: rule-selected verbatim source statements with typed claims, notices and claim verification; `template` reproduces the Milestone 4 to 7 answer, apart from the wording of the match-score sentence, changed at Milestone 10). `answer.text` is the cited sentences only, as since Milestone 4; notices are in `answer.notices` and `answer.text_with_notices`, and every claim carries its scope, source and six separate verification results, none of which establishes that a statement is true. Visitor information is quoted only with its source date and not beyond `EYE_OF_RA_VISITOR_INFO_MAX_AGE_DAYS` (default 1095).

## Demonstration

> This is a research demonstration. Recognition is limited to supported landmarks, and unknown-landmark detection remains under validation.

`uv run eye-of-ra serve` loads the encoder, the gallery index and the text corpus, then serves one page at `http://127.0.0.1:8000/` and the API it calls under `/v1`. Nothing in it is simulated: the page uploads the photograph to the API, the API runs the same pipeline the evaluations ran, and what is shown is what the service returned. If the slice is not built, `serve` prints the reason and the steps and exits; it never starts a service that cannot recognise anything.

**What it needs.** The built slice of the current dataset version: the manifest and the image store (workflow steps 1 to 4, run only when a milestone authorises collection), the text corpus (step 5), the gallery index (step 6), the calibration file (step 7) and the encoder weights in the local Hugging Face cache (`HF_HUB_OFFLINE=1` keeps the start offline once they are cached). Without the image files of the gallery the service still runs and lists evidence with links only.

**What the page does.**

1. *Your photograph*: drop or choose a JPEG, PNG or WebP file (20 MB and 24 megapixels at most, WebP 12); a preview is shown from the device, and other types are refused before anything is sent.
2. *Recognition result*: the name of one of the supported landmarks (English and Arabic, site and region) or **Unknown** with the reason. The similarity to the closest reference photograph is shown against the acceptance threshold; it is a score, not a probability. A weak match and the limited coverage are stated on the result.
3. *Ask Eye of Ra*: a question, or none for an overview. Each sentence of the answer carries its citations; a quoted statement shows the six rule checks made on it, the date of its source when the information is time-sensitive, and whether sources disagree. A question the sources do not answer is said to be unanswered; an unknown photograph gets no answer.
4. *Supporting evidence*: the reference photographs (reduced copies with attribution, license and the link to the source page) and the retrieved passages (attribution, license, link to the pinned revision), cited ones first under their citation label.
5. *About this demonstration*: the notice above, the supported landmarks, the recorded research statuses (Gate 3 NOT PASSED, AC-1 partly met, AC-4 not met, AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING, Gate B OPEN, Gate 2's independent evaluation OPEN) and the versions of the running service. No answer has been reviewed by a person and the page says so.

**API (v1).** The contract is [contracts/openapi-v1.json](contracts/openapi-v1.json) (version 1.0.0), generated from the application by `eye-of-ra openapi`, served at `/v1/openapi.json` and compared with the application by a test.

| Method and path | Purpose |
|---|---|
| `GET /v1/health` | Liveness |
| `GET /v1/version` | Model, index, dataset, policies and contract version |
| `GET /v1/limits` | Upload and question limits |
| `GET /v1/landmarks`, `GET /v1/landmarks/{id}` | The landmarks the running service can recognise (those with reference photographs in its gallery), with names, site, region and text sources |
| `POST /v1/identify` | Multipart `image` → decision (`identified` or `unknown`), hypotheses, visual evidence |
| `POST /v1/ask` | Multipart `image`, optional `question` → the same decision, text evidence and a grounded answer with citations, typed claims, notices and rule checks |
| `GET /v1/evidence/images/{image_id}` | A reduced copy (360 pixels at most) of a photograph of the gallery whose license and attribution passed validation; no other stored image is served |

The image type is decided from the bytes; the file name and the declared content type are ignored, and only the JPEG, PNG and WebP decoders are run on an upload. Uploads may have 24 megapixels (`EYE_OF_RA_MAX_IMAGE_PIXELS`), WebP half of that; a larger header is refused before decoding. A photograph whose longer side exceeds 3072 pixels (`EYE_OF_RA_MAX_DECODED_SIDE`) is reduced to fit before recognition, a smaller one is used as it is; either way the encoder then resizes the shorter side to 224 pixels and crops the centre to 224 × 224, which is all the model sees; every stored calibration and validation image is smaller, so evaluated results are unaffected (D-037). Only the orientation tag of an image's EXIF block is read; a PNG whose embedded text and colour profiles could expand to more than 8 MiB, and a PNG or JPEG whose header takes Pillow more than 65,536 steps to read, is refused. Two uploads are processed at a time (`EYE_OF_RA_MAX_CONCURRENT_INFERENCE`), the others wait. A JPEG with a Multi-Picture index, as many cameras and phones write, is a JPEG. HEIC is not accepted (D-036). A request carries one image and at most one question; a second part of either name is refused. Uploads are held in memory and never written to disk.

Nothing a client sends is logged: `serve` writes no access log and handles no WebSocket, the application logs only why a pipeline is unavailable and, for a fault of the service, the type of the exception, the request id and the innermost code locations, never its message, and the warnings of the image library and the multipart parser, which quote values from an upload, are not printed. Every log line of `serve` is one JSON object in ASCII (time, level, logger, message, and where they apply the request id, error code, cause and status); a Python warning appears as its category and location, an exception as its type only, and local paths are shortened to paths inside the repository or replaced by placeholders (`EYE_OF_RA_LOG_LEVEL`). The command's own messages to the operator before the server listens (a refused setting, a pipeline that cannot be loaded, the address, the warning for a non-local address) are plain sentences, with paths shortened the same way. An invalid setting stops any command with a sentence naming the setting, not its value.

Every error has one shape, `{"code", "detail", "request_id", "errors"}`, and the same id in the `X-Request-ID` header. A `detail` is a sentence for a person and never contains a path, a trace or the client's input.

| Status | Codes |
|---|---|
| 400 | `invalid_image` (not an image, damaged, empty), `malformed_request` (the body is not readable multipart form data) |
| 404 | `landmark_not_found`, `evidence_image_not_found`, `not_found` |
| 405 | `method_not_allowed` |
| 413 | `image_too_large`, `image_too_many_pixels`, `request_too_large` (the whole body is above `max_request_bytes`; on any address) |
| 415 | `unsupported_image_type` (a recognisable image of a type that is not accepted, HEIC included) |
| 422 | `invalid_request` (a missing or malformed field or id, listed in `errors`; a part sent twice), `invalid_question` (longer than the limit) |
| 500 | `internal_error` |
| 503 | `pipeline_unavailable` (the reason is in the server log only) |

**Changes for clients of the earlier v1 responses** (Milestone 4 to 9): success responses keep every field (new fields are optional: `thumbnail_url` on visual evidence, `contract` in versions). Error bodies keep `detail` as a sentence and gain `code`, `request_id` and `errors`; a validation error (422) used to carry the framework's list in `detail`. The 503 detail no longer names missing files, and no detail repeats the framework's wording. `/docs`, `/redoc` and `/openapi.json` are not served; the contract is at `/v1/openapi.json`. A trailing slash is not redirected (404). Bytes of an image type the service does not know by its signature (PPM, TGA and the like) are 400 `invalid_image`, where they were 415. A fault of the service during `/v1/ask` is 500, where a domain error used to be reported as 422.

**Not for an open network.** There is no authentication, no rate limiting and no origin or host policy; those, structured logs, metrics and the container are Milestone 11. `serve` listens on 127.0.0.1 by default and warns for any other address. Every response, the 500 included, is sent with a restrictive content security policy, `nosniff` and no framing; results and errors are `Cache-Control: no-store` (the page's two assets are revalidated on each load and a thumbnail may be kept by the browser for a day). `EYE_OF_RA_EVIDENCE_THUMBNAILS=false` stops the service from sending reduced copies of the reference photographs.

**Tests.** `tests/integration/test_api_service.py`, `test_api_hardening.py`, `test_openapi_contract.py`, `test_demo_ui.py` and `test_serve_command.py` run on a synthetic service. `test_demo_page_script.py` executes the page script itself under Node.js in a stand-in for the browser (`tests/js/page_harness.js`) and is skipped where Node.js is not installed. `tests/integration/test_demo_real.py` drives the real service through HTTP with calibration-split photographs and runs only with `EYE_OF_RA_RUN_MODEL_TESTS=1`; no test and no demonstration reads the frozen test split or the holdout.

## Repository layout

```
src/eye_of_ra/      installable package (domain, application, adapters, interfaces, config)
tests/              unit, integration and architecture tests; fixtures are synthetic and labelled
data/               registry, manifest schema, protocols, slice specs, manifests, text corpus with its source catalogue and question set (images only in the git-ignored store/)
artifacts/          git-ignored build outputs: gallery index, calibration, contact sheets, logs
reports/            milestone evidence (reviews, probes, gate reports, slice evaluation)
contracts/          the OpenAPI document of the v1 API, generated from the application
.github/workflows/  CI
```

## Data and secrets policy

Images, model weights, caches and `.env` files never enter git (see `.gitignore`); `data/store/` and `artifacts/` are the only in-repository binary locations and are ignored. Only manifests, schemas, corpus text, reports and code are committed. Collected images are re-encoded without EXIF; every admitted record carries its source URL, license, attribution text and obligations. Configuration comes from environment variables with safe defaults; `.env.example` lists them. No credentials are needed to run anything in this repository.
