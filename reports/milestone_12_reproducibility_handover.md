# Milestone 12 — Reproducibility, deployment preparation, research integrity and engineering handover

**Date:** 2026-11-14 · **State:** implemented, tested and independently reviewed on the working tree over `d8804ea`; **not committed, no release tag** (the owner authorises the Git closeout). Engineering under D-035 and the owner's Milestone 12 brief; it claims no research, release or production acceptance.

**Research statuses, unchanged:** Gate 3 NOT PASSED · AC-1 partly met · AC-4 not met · AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING · Gate B OPEN · Gate 2's independent evaluation OPEN · human audits PENDING. **Engineering statuses:** AC-15 PENDING (D-Q35) · AC-16 NOT MET (D-Q31) · AC-18 NOT MET · NFR-3 NOT MET · container BLOCKED / NOT VERIFIED · upstream model provenance NOT VERIFIED (D-Q36) · Gate 4 NOT PASSED. No threshold, criterion, model, dataset, preregistration, ledger, calibration protocol, accepted report or audit package was changed. The frozen test split and the reserved holdout were not read, regenerated or evaluated. Nothing was downloaded apart from the repository itself, cloned from GitHub. Nothing was deployed.

## 1. Preflight

| Item | Found |
|---|---|
| Repository | The development checkout on Windows 11; remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git`, branch `main` |
| HEAD | `d8804eadd35a75b763d7f61a03686ae2f729661a` locally, on `origin/main` and on GitHub (`git ls-remote`); working tree clean apart from the stray file |
| Milestone 11 CI | Run #14 (https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/43587305873), verified in the signed-in job log on 2026-11-14: success in 2m 52s, all 16 steps successful, 932 passed, 11 skipped, coverage 90.01 % |
| Stray root file | `tone 4 end-to-end vertical slice` and a private-use character, 4,916 bytes, untracked; not staged, modified or deleted |
| Interruption | A power and network interruption stopped the machine after the final checks. On recovery: HEAD, `origin/main` and GitHub still `d8804ea`; nothing staged; all 21 Milestone 12 files present; no file truncated or holding NUL bytes; `source-snapshot --check` and `release-manifest --check` SAME against the records written before the interruption; the environment, the weights (MATCH), the evaluation inputs (SAME) and the 683 development images (verified) intact; no server was running. One demonstration server was started again on 127.0.0.1:8000 and checked; every check of §13 was run again after the recovery |
| Documents read | PROJECT_SPEC.md (§4 NFR-8, NFR-10; §5 AC-16 to AC-18; §6 R-11; §8 row 12, Gate 4, D-032 sequencing), ARCHITECTURE.md (§9 portability plan), DECISIONS.md (D-033 to D-038, D-Q7, D-Q31, D-Q34 to D-Q36), IMPLEMENTATION_STATUS.md, CLAUDE.md, reports/milestone_11_security_reliability.md, the audit packages' instructions |

## 2. The requirements of Milestone 12

**Authoritative** (PROJECT_SPEC.md §8, row 12): deliverables *model and data cards; deployment guide; handover notes; fresh-environment reproduction; release tag*. Acceptance check: *AC-16 reproduction log; tagged release*. Gate: **Gate 4**, a formal review at which the accumulated artifacts are independently approved. AC-16: *reproduction of the Milestone 9 report from a clean clone, every metric within ±1 point*. Related: NFR-8 (every reported number re-derivable by one documented command), NFR-10 (containerized), R-11 (portability dry-run in Milestone 12), IMPLEMENTATION_STATUS.md §8 (verify the three validation packages against the release commit and hand them over).

**The owner's brief** added: preflight; strict research integrity (no test split, no holdout, synthetic, calibration and validation data only); the most complete clean-clone procedure possible, with automated and manually provisioned steps kept apart; a machine-readable manifest; the D-Q36 procedure without network access; a container only if safe; a security and operational-readiness matrix; a runbook; a handover package; a research register; a decision register; every check; an independent review; separate acceptance assessments; no commit, push, tag, deployment or download.

**Reconciled.** The two conflict on AC-16. The Milestone 9 report's metrics were computed on the frozen test split, which D-033 allows to be read once; a second read is D-Q31, open, and the brief forbids it. AC-16 is therefore **not met** and not redefined. This milestone produces the strongest reproduction the rules allow (§4), and leaves D-Q31 to the owner. The release tag is a Git operation the owner has not authorised. The model and data cards are sections 3 and 4 of HANDOVER.md, and the deployment guide is RUNBOOK.md: a guide for one machine, because no deployment target exists (D-Q7).

## 3. What was built

| Area | Change | Files |
|---|---|---|
| Release manifest | `eye-of-ra release-manifest --out FILE \| --check FILE`. Every value is read from the file that holds it and labelled `repository`, `machine`, `declared` or `unverified`. `--check` fails on repository values only | `adapters/release_manifest.py`, `interfaces/cli_release.py` (new); reports/milestone_12_release_manifest.json |
| Model provenance | `eye-of-ra model-provenance`, offline: local bytes and cache metadata. `--online`: one metadata request (D-Q36), refused while `HF_HUB_OFFLINE` is set; not run | `adapters/model_provenance.py` (new), `interfaces/cli_release.py` |
| Line endings | `source-snapshot --check` and `evaluation-inputs --check` name a text file that differs from the record only by CRLF against LF and answer `SAME CONTENT`; a binary file never qualifies; every other difference fails as before | `adapters/source_snapshot.py`, `adapters/evaluation_inputs.py`, `interfaces/cli_provenance.py` |
| Container | A reproduction environment for the checks and tests: base images by digest only, lock file unchanged, non-root, no port, offline model cache | `Dockerfile`, `.dockerignore` (new) |
| Documents | Operator guide; handover with model and data cards; this report; decisions, status, architecture and README updated | `RUNBOOK.md`, `HANDOVER.md` (new), DECISIONS.md (D-039, D-Q37), IMPLEMENTATION_STATUS.md, ARCHITECTURE.md, README.md |
| Tests | Line endings, model provenance offline and online (with a fake Hub), release manifest, declared statuses, container definition | `tests/unit/test_release_handover.py`, `tests/unit/test_container_definition.py` (new) |
| Working tree | `src/eye_of_ra/application/review.py` rewritten from the index (LF instead of CRLF; git content unchanged) | — |

## 4. Clean-clone reproduction

**Method.** `git clone https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git` (commit `d8804ea`) into a temporary folder outside the repository, then `uv sync --locked` with `UV_OFFLINE=1`: uv took every package from its local cache, without the network. Each phase ran with `HF_HUB_OFFLINE=1`.

**Phase A: nothing but the repository** (fully automated).

| Check | Result in the clone |
|---|---|
| `uv sync --locked` (offline) | installed in 12 s: Python 3.13.9, torch 2.15.0+cpu, timm 1.0.31, FastAPI 0.162.2, Pillow 13.0.0 (the versions of the development environment) |
| `uv lock --check`, ruff, format, mypy, import contracts | pass |
| `validate-registry`, `validate-manifest` (0.2.0 and 0.1.0), `check-corpus` | RESULT: OK each |
| `gate3-report --update`, `--check`, `--check-manifest` | figures written; CURRENT; CURRENT (10 files): the Milestone 9 test-split report is what its committed result and inputs generate, verified without reading the test split |
| `openapi --check` | CURRENT (9 paths) |
| `pytest --cov` | 932 passed, 11 skipped (the gated model tests), coverage 90.03 %, 142 s |
| `pip-audit` | no known vulnerabilities |
| `answer-audit-package --check` | stops: missing slice artifacts (needs phase B) |
| `evaluation-inputs --check` | DIFFERENT: the seven build artifacts missing, model identifiers absent; one repository file "changed" (below) |
| `source-snapshot --check reports/milestone_11_source_snapshot.json` | DIFFERENT in one file (below) |

**Finding: line endings.** The Milestone 11 source snapshot records `src/eye_of_ra/application/review.py` and the Milestone 9 evaluation-input record records `data/slice/slice-0.1.0.json` with hashes that a clean checkout does not produce. In both cases the clone's file, rewritten with CRLF line endings, hashes exactly to the recorded value (`442282f5…` and `45e93dfd…`). Git stores LF (`.gitattributes: * text=auto eol=lf`), and eight working-tree files on the development machine held CRLF, among them these two. The content is the same; the fingerprints were taken from the CRLF working tree. No record was changed. The checks now name such a difference and answer `SAME CONTENT` (D-039 item 3). `review.py` was rewritten from the index in the development tree. The six other CRLF files (Milestone 2 and 4 reports and slice-0.1.0 data) were left as they are, so the historical records still match the development tree byte for byte.

**Phase B: with operator-provided assets.**

| Step | Result |
|---|---|
| Images | 683 images of the permitted splits only (gallery 232, calib 388, val 63) copied from the development store; all 683 match the SHA-256 of their manifest record. The clone's store holds no test or holdout image |
| Weights | read from the local Hugging Face cache, pinned commit `4610ca14…` |
| `build-gallery` (into a separate folder) | 232 vectors in 25 s; `gallery_vectors.npy`, `gallery_meta.json` and `gallery_build.json` **byte-identical** to the Milestone 9 record |
| `calibrate --recognizer nearest_neighbour --rule similarity_and_margin --frr-target 0.05` | 34 s; every field equal to the recorded calibration except `calibrated_at` and `timing`; threshold 0.6860378980636597 and minimum margin 0.11121273040771484 equal the preregistration exactly |
| Recorded artifacts copied (gallery, calibration, embedding cache) | `evaluation-inputs --check`: only `data/slice/slice-0.1.0.json` differs (line endings, above) |
| `answer-audit-package --check` | CURRENT (`6f3f3976bda8`): the clone's real pipeline regenerates the 147 audit answers unchanged |
| Gated real-model tests (`EYE_OF_RA_RUN_MODEL_TESTS=1`) | 38 passed in 134 s (calibration and validation data only) |
| `gate3-evaluate --split val` (a rehearsal; never `--final`) in the clone and in the development checkout at the same time | 421 s and 416 s. **18,296 values compared, 18,294 identical, no numeric difference** (AC-16's tolerance is ±1 point). The two differences are fingerprints of the run itself: the source snapshot (the clone runs `d8804ea`, the development tree the Milestone 12 work) and the evaluation inputs (the line endings of one file). Acceptance tables identical |

the embedding cache was copied, not rebuilt: `eye-of-ra embed-splits` encodes every split, the frozen test split and the holdout included.

**Phase C: the final Milestone 12 tree in the clone.** The Milestone 12 working tree was copied into the same clone: tracked changes and new files, all LF, the stray file excluded. The commands were run again after the review's fixes, on the final tree:

| Check | Result |
|---|---|
| `uv sync --locked` (offline) | reinstalled the project only |
| ruff, format, mypy (192 files), import contracts, `openapi --check` (9 paths) | pass |
| `source-snapshot --check reports/milestone_12_source_snapshot.json` | **SAME**, byte for byte: the Milestone 12 fingerprint (`3d4f35ca…`) is the fingerprint of a clean checkout |
| `evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` | **SAME CONTENT**: only `data/slice/slice-0.1.0.json` differs, by its line endings |
| `release-manifest --check reports/milestone_12_release_manifest.json`, with the assets | **SAME** |
| the same, with empty artifact, image and model-cache folders | **SAME** on every repository value; machine-local differences reported, not failed |
| `model-provenance` | local bytes MATCH; upstream NOT VERIFIED |
| `answer-audit-package --check` | CURRENT |
| `pytest --cov` | **955 passed, 12 skipped, coverage 90.11 %**: the same figures as the development tree. The 12 skipped are the 11 gated model tests and the symbolic-link test, which this Windows account cannot run |

Two defects were found and fixed along the way:
- A first version of the manifest hashed the development tree's CRLF bytes of three slice-0.1.0 files and failed here. It now hashes text as git stores it (`file_hashes` in the manifest).
- `uv sync` **fails while `serve` runs**, because Windows locks `eye-of-ra.exe`, and succeeds once the service is stopped. RUNBOOK.md §2 says so.

**Not reproduced.** The Milestone 9 report's metrics (test split; AC-16, D-Q31). Linux and the container (§6). The Wikimedia collection (`collect-slice`; a download).

## 5. Dependency and model provenance

**Dependencies.** `uv.lock` (sha256 in the manifest) pins 108 packages; `uv lock --check` passes; `uv sync --locked` installs them offline from uv's cache. The key versions are in the manifest's `dependencies.versions` (torch 2.15.0, torchvision, timm 1.0.31, huggingface-hub, safetensors, numpy, Pillow 13.0.0, FastAPI 0.162.2, Starlette, uvicorn 0.54.0, pydantic). On Windows torch resolves to the CPU build. **On Linux the lock file installs PyTorch from PyPI with its CUDA packages** (`linux_gpu_packages` in the manifest counts them): functional on a CPU but several GB. A CPU-only Linux environment needs the PyTorch CPU index, a dependency change that is an owner decision (D-Q37). pip-audit finds no known vulnerability.

**Model.** `timm/vit_small_patch14_dinov2.lvd142m`, file `model.safetensors`, pinned commit `4610ca143709d58a633b6397a74412c2c3842454`. Results of `eye-of-ra model-provenance` on this machine:

| Check | Status | Detail |
|---|---|---|
| A local file filed under the pinned commit | PRESENT | 88,240,510 bytes in `snapshots/4610ca14…/` (where it came from is D-Q36) |
| Local SHA-256 against the recorded checksum | MATCH | `04d27f3400d059fc0cfd7d17dd1909a75bf3ea8fb3eeb48b97cb99e57ee20081` = reports/milestone_09_evaluation_inputs.json and `gallery_build.json` |
| `refs/main` written by the Hub client at download | MATCH | names the pinned commit (2026-11-09) |
| Blob ETag kept by the Hub client | NOT AVAILABLE | Windows without symbolic links: the file is copied into the snapshot, no blob named by the served ETag |
| Upstream LFS SHA-256 and size at the pinned commit | **NOT VERIFIED** | not requested (D-Q36) |

**The verification procedure (D-Q36), designed and not executed.** Expected artifact: `model.safetensors` of `timm/vit_small_patch14_dinov2.lvd142m` at commit `4610ca143709d58a633b6397a74412c2c3842454`. Metadata needed: the Hub's LFS record of that file at that commit (`lfs.oid` = SHA-256, `size`). Procedure, once the owner authorises one network request:

1. On a machine with the pinned weights in its cache, unset `HF_HUB_OFFLINE` and run `eye-of-ra model-provenance --online`. It calls `HfApi().get_paths_info(repo, ["model.safetensors"], revision=<commit>)`, a metadata request that downloads no weights.
2. Verified only if the Hub's LFS SHA-256 equals `04d27f34…`, its size equals 88,240,510 bytes, and the commit is the pinned one. The command then prints `upstream VERIFIED` and exits 0; on any difference it prints `MISMATCH` and exits 1.
3. Record the output in a new report file, and resolve D-Q36 in DECISIONS.md with the date. A mismatch is not repaired by changing the revision or the checksum: it is a research incident (RUNBOOK.md §12).

Offline, a machine with symbolic links (Linux) keeps one more piece of evidence: the blob the snapshot links to is named by the ETag the Hub served, the LFS SHA-256. `model-provenance` reads it. It is evidence of what the Hub served at download time, not a verification now.

## 6. Container and build feasibility

| Question | Status |
|---|---|
| Dockerfile or build specification authored | **Yes**: `Dockerfile`, `.dockerignore`, a reproduction environment (checks and tests) |
| Static checks performed | **Yes**: `tests/unit/test_container_definition.py`. Base images only as build arguments without default, and the build stops unless both are `@sha256:` digests; no `EXPOSE`; the default command does not serve; non-root user before any install; `uv sync --locked` only, no other index, no URL fetch; `HF_HUB_OFFLINE=1`; no secret; images, weights, artifacts, environments, `.env`, `.git` and the stray file kept out of the build context |
| Build performed | **No.** The Docker engine is not running (client 29.7.2); the base images (Python 3.13 slim, uv) are not available locally; pulling them is an unauthorised download |
| Runtime behaviour verified | **No** |
| Deployment | **Blocked.** `serve` listens on the loopback interface only, so a server in a container cannot be reached from the host; publishing a port needs D-Q34 and D-Q7 |

**What a valid Linux build needs (D-Q37):** two digest-pinned base images and the authorisation to pull them; a choice between the lock file's CUDA PyTorch (unchanged dependencies, several GB) and a CPU-only resolution (a dependency change: re-lock, every check, the real-model tests and pip-audit again); then a build, the suite inside the image, and a recorded image digest. No size optimisation was made at the expense of reproducibility.

## 7. Security and operational-readiness matrix

| Area | Current state | Evidence | Assessment |
|---|---|---|---|
| Authentication | None. Loopback-only serving and the `Host` check are not authentication | D-038; `test_serve_command.py` | **NOT MET** for any deployment beyond this machine (D-Q34) |
| Authorisation | None: every local program can call every route; `/v1/metrics` answers loopback clients only | D-038 item 9 | **NOT MET** beyond this machine |
| Per-client rate limiting | None (every loopback client has the same address) | D-038 | **NOT MET** (D-Q34) |
| Global admission limits | 2 processing, 4 waiting, 503 `overloaded` with `Retry-After`; body, wait and processing deadlines; 256 connections; 10 s header deadline | `test_admission.py`, `test_http_protocol.py`; M11 §13 | **PASS** (global only) |
| Input validation | Type from the bytes; byte, pixel, WebP, metadata and parser-step limits before decoding; 16-bit greyscale refused | M10, M11 tests | **PASS** |
| Image-memory safety | Admission bounds what uploads add to about 0.8 GB; 48 concurrent 15 MB uploads +191.5 MB | `burst_probe.py` (M11 §13) | **PASS** on this machine |
| Logging privacy | One JSON line per request; no client data; planted values never appear | `test_log_privacy.py`; real service (M11 §7) | **PASS**; synchronous (blocks if standard error is unread) |
| Metrics privacy | Keys are service values only; loopback clients only | `test_metrics.py` | **PASS** |
| Secure defaults | Uploads never stored; EXIF stripped; limits are ceilings; unknown settings refused; loopback only | settings and CLI tests | **PASS** |
| Secrets management | No secret exists or is needed; `.env` git-ignored; no tracked `.env` | `test_security_checklist.py` | **PASS** (nothing to manage); a future API key needs a store (D-Q34) |
| Model artifact integrity | Safetensors; pinned commit; local SHA-256 checked at start-up | `test_pipeline_real.py` (gated), `model-provenance` | **PARTIAL**: upstream NOT VERIFIED (D-Q36) |
| Dependency vulnerabilities | Locked; pip-audit in CI and here: none known | CI #14; §13 | **PASS** at this date |
| Availability and denial of service | One process, CPU-bound; one local client can take every slot; uvicorn's own 503 beyond 256 connections; no supervisor or restart | M11 §17 | **PARTIAL**: acceptable for one local user, not for a service |
| Safe shutdown | Ctrl+C: requests in progress finish within 30 s; nothing persisted | `test_http_protocol.py` (flag set, signal not sent) | **PASS** (signal delivery not exercised) |
| Host and origin restrictions | `Host` names this machine only; uploads only same-origin or unmarked | `test_api_middlewares.py` | **PASS** for local use |
| Transport security for remote use | None (plain HTTP on loopback). Remote use would need TLS termination, authentication, per-client limits, a target and a security review | D-Q34, D-Q7 | **NOT MET**; not applicable while loopback-only |
| Recovery and rollback | Stateless service; restore assets from copies verified by their records; roll back by commit and `uv sync --locked` | RUNBOOK.md §13 to §15; clean clone (§4) | **PASS** for one machine (procedure tested in parts: clone, sync, checks); no release tag to roll back to yet |

**AC-18 stays NOT MET** (authentication and rate limiting for non-public deployments; the upstream revision). Local-machine restrictions are not production authentication, and no identity infrastructure was built (D-Q34).

## 8. Reproducibility manifest

`reports/milestone_12_release_manifest.json`, written by `eye-of-ra release-manifest --out` and checked by `--check` (SAME on this tree and in the clean clone, with and without assets). Sections and their evidence class:

| Section | Content | Evidence |
|---|---|---|
| `repository` | remote, base commit, source fingerprint (`3d4f35ca…`) and whether it matches the commit | repository |
| `python`, `dependencies` | `.python-version` (3.13), `pyproject.toml` and `uv.lock` hashes, 108 packages, the key versions, the Linux CUDA note | repository |
| `model` | encoder, repository, file, pinned commit, the recorded weights checksum (from the Milestone 9 evaluation-input record), `upstream_status: NOT VERIFIED` and the procedure | repository; upstream **unverified** |
| `datasets`, `reference_data` | both slices: specification hash, manifest hash, sidecar match, records per split; the landmark registry, the manifest schema and the dataset protocol | repository |
| `production_configuration` | recognizer, rule, threshold, margin, calibration identifiers and pipeline policies, read from the Gate 3 preregistration; whether the service's defaults still equal them | repository |
| `corpus`, `api`, `ci`, `reports` | corpus and evaluation-set hashes; contract version, document hash and paths; the CI commands; immutable and generated reports with the command that makes and the one that checks each | repository |
| `assets` | images, weights, gallery and calibration, embedding cache: where they go, how to obtain and verify each | declared |
| `research_status` | AC-1 to AC-14 read from the Gate 3 result; the other statuses copied from IMPLEMENTATION_STATUS.md (a test keeps them equal) | repository; declared |
| `machine` | this machine's Python, platform, the settings that differ from the defaults (names only), model cache findings, artifacts, and the permitted splits' images present and verified against their manifest SHA-256 (the test split and the holdout are not looked at) | machine |

No research value is copied into new configuration: thresholds and policies stay in the preregistration, statuses in the documents, checksums in the records. Repository values come from the code's defaults, never from the environment; paths use `/`; text is hashed as git stores it. So Windows, Linux and every checkout of one commit give the same repository values (tested by building the manifest with a changed setting, and by scanning it for Windows separators).

## 9. Operational runbook

[RUNBOOK.md](../RUNBOOK.md): requirements, checkout and environment, the checks, assets and their verification, configuration, the command line, start, check and stop, limits and load, logs, metrics, start-up troubleshooting, checksum mismatches, recovery, upgrades, rollback, shutdown. The commands marked **[tested]** were run on Windows 11 with Windows PowerShell 5.1, from the clean clone's root, against a service started there as §7 says:

- `cmd /c ".venv\Scripts\eye-of-ra serve 2>> artifacts\serve-log.jsonl"` started the service.
- `eye-of-ra ask` identified the calibration photograph as the Great Sphinx (score 0.979).
- `Invoke-RestMethod` on `/v1/health`, `/v1/version` (threshold 0.6860378980636597, manifest `cffe0e4c…`), `/v1/limits` and `/v1/metrics` answered.
- `curl.exe` uploads to `/v1/identify` and `/v1/ask` returned identified answers.
- `Get-Content … -Tail` showed JSON request lines; the `ConvertFrom-Json` filter found 0 lines with status ≥ 500.
- `Get-NetTCPConnection` with `Stop-Process` stopped the service (0 listeners afterwards).

The test found one gap, now in §2: `uv sync` fails while the service runs. Not tested: Ctrl+C itself (the graceful path is tested in code, the signal is not), the Linux and macOS commands (marked **[not run]**), an online `uv sync`, and `collect-slice`.

The Milestone 11 report names the embedding command `embed`; its name is `embed-splits` (corrected in every Milestone 12 text; the Milestone 11 report is historical and unchanged).

## 10. Research-validation register

Nothing below has been started by a person. No result, sign-off or approval exists for any of it.

| Item | Required evidence | Reviewer | Inputs | Procedure | Acceptance condition | Blocker | Without the frozen test set? | Authorisation needed |
|---|---|---|---|---|---|---|---|---|
| Gate B: label audit (D-Q19) | Independent labels of the blind sample and their agreement with the agent's labels | An independent second developer (D-032) | `data/manifests/slice-0.2.0/audit/` (instructions, template; the key stays with the owner); contact sheets rebuilt by `eye-of-ra audit-package` | Rebuild the sheets, hand out sheets and template only, score with `eye-of-ra audit-agreement --answers`, apply with `--apply` only after review | DATASET_PROTOCOL.md §6 (Gate B) | No reviewer. **The 145-image sample holds 44 test-split and 15 holdout images**; rebuilding the sheets reads them. The gallery-concentration gap is a data gap (D-026) | **No**: the sample includes test and holdout images | **Yes**: the owner must authorise showing those images to a person (D-033), or replace the sample |
| Gate 2: independent retrieval evaluation (D-Q23) | A question set written by a person who has not seen the corpus questions, and a relabelled sample of the existing set | Independent second developer | `data/corpus/eval/INDEPENDENT_SET_INSTRUCTIONS.md`; the corpus | Author the set; `eye-of-ra check-corpus --questions`; `eye-of-ra evaluate-retrieval --questions` (oracle, and predicted on `val`) | Gate 2's criteria (PROJECT_SPEC.md §8 row 6) | No author | Yes | The owner appoints the author |
| Answer audit: AC-10, AC-11, AC-12, AC-14 (D-Q25) | Human judgements of claim support, correctness and completeness; second-annotator agreement | Two independent annotators | `reports/milestone_08_answer_audit/` handed out only as a bundle (`eye-of-ra answer-audit-bundle`), never with `key.json` | Annotate; `eye-of-ra answer-audit-score`; compare with the rule checks | PROJECT_SPEC.md §5 thresholds for AC-10 to AC-12; AC-14 per D-Q30 | No annotators; D-Q30 open | Yes (text only; the package holds no image) | The owner appoints annotators |
| AC-1 partly met, AC-4 not met (D-Q4, D-Q14, D-Q20) | A reading of the criteria and, if the operating point or method changes, a new evaluation | The owner, then an independent evaluator | Gate 3 result; a new dataset version or the holdout | Decide D-Q4; new data (D-026) or method; preregister; evaluate once | AC-1 ≥ 0.90; AC-4 within its targets | Owner decisions; the test split is consumed | No: needs new evaluation data | **Yes** (a new go-ahead, D-033) |
| Gate 3 | All of the above | The owner's formal review | — | — | PROJECT_SPEC.md §8 | All of the above | — | Yes |
| AC-15 (D-Q35) | p95 latency on the named reference hardware | Engineer | `tests/service_load.py`, calibration photographs | Run the load test on that machine | ≤ 1.0 s recognition, ≤ 6 s full answer | No reference hardware named | Yes | The owner names it |
| AC-16 (D-Q31) | The Milestone 9 metrics reproduced from a clean clone within ±1 point | Engineer, under the owner's grant | A clean clone (§4); the preregistration; the ledger | If authorised: one recorded reproduction run with the unchanged preregistration and its own ledger entry, compared with the result and replacing nothing | Every metric within ±1 point | D-Q31 open; the brief forbids the test split | **No** | **Yes** |
| AC-18 (D-Q34, D-Q36) | Every NFR-6 item passes | Security reviewer | §7; D-038 | Decide D-Q34 and build what it says; run the D-Q36 request; review | All items pass | Decisions | Yes | Yes |
| NFR-3 (D-Q4) | Five clients' p95 within twice one client's | Engineer | `tests/service_load.py` | Measure on the reference hardware; change the processing bound only within the memory bound | NFR-3 | Recognition misses it with two slots on a CPU | Yes | The provisional target is the owner's (D-Q4) |
| Container (D-Q37, D-Q7) | A built image, the suite run inside it, its digest recorded | Engineer | `Dockerfile` | §6 | The suite passes in the image | Decisions and downloads | Yes | Yes |
| Upstream provenance (D-Q36) | The Hub's LFS record equal to the local checksum | Engineer | `eye-of-ra model-provenance --online` | §5 | MATCH on hash, size and commit | Network not authorised | Yes | Yes |
| Gate 4 | Every Milestone 12 artifact reviewed; AC-16; a tagged release | The owner's formal review | This report, RUNBOOK.md, HANDOVER.md, the manifest | Review, then Git closeout with a tag | PROJECT_SPEC.md §8 | AC-16, the tag, the review | — | Yes |

## 11. Decision register

Recommendations below are the engineer's; none is approved. Every item is **OPEN**.

| Decision | Exact question | Options | Security and research consequences | Conservative default (recommended) | Approver | Evidence needed |
|---|---|---|---|---|---|---|
| D-Q7 | Where would the service run beyond this machine? | Local container; single VM; managed container service | Each moves the service onto a network: needs D-Q34 first. Research: none if the configuration is the preregistered one | Stay on this machine; choose no target until D-Q34 is settled | Owner | A use case and an owner for operations |
| D-Q34 | What authentication and per-client limits must protect the service before it leaves this machine? | Keep loopback only; API keys from the environment (digests, constant-time comparison) with per-key token buckets; an authenticating reverse proxy | Without it, anyone who reaches the port can use it. With keys: key management and rotation. Proxy-only: the guarantee depends on the proxy's configuration | Keep loopback only; if needed, keys and per-key limits in the service | Owner (and a security reviewer) | A threat model and the target (D-Q7) |
| D-Q35 | Which machine is AC-15's reference hardware? | This machine; a named cloud machine; the container with set limits | Research: AC-15 can only be assessed on it | This machine for the demonstration, with its recorded description | Owner | Its description; a load-test run on it |
| D-Q36 | Is the pinned commit's weights file on the Hub the file the gallery recorded? | Leave unverified; one metadata request (`model-provenance --online`); a fresh download into an empty cache and a comparison | Unverified: the checksum proves consistency, not origin. The request reveals only that this repository's model was asked about | One metadata request when authorised | Owner (network access) | The command's output (§5) |
| D-Q37 | Which digest-pinned base images, may they be pulled, and does Linux keep the CUDA PyTorch of the lock file? | Keep the lock file; a CPU-only resolution; no container | A download from a registry (supply chain); a dependency change re-opens every check | Pull digest-pinned images and build with the unchanged lock file first | Owner | Image digests; the build log; the suite in the image |
| D-Q31 | May the Milestone 9 report be reproduced on the test split (AC-16)? | One recorded reproduction run; reproduction on `val` and `calib` with hash verification only; the holdout | A second read of the test split weakens its independence; not reproducing leaves AC-16 unmet | Do not read the test split again: accept development-data reproduction (§4) as evidence and record AC-16 as not met, or authorise one recorded run | Owner | §4 of this report |
| Release tag and Git closeout | May Milestone 12 be committed, pushed and tagged? | Commit and tag (for example `v0.4.0` or `m12`); commit without tag; hold | A tag is the rollback point and the Gate 4 artifact | Commit, push, verify CI, then tag the verified commit | Owner | This report; CI of the commit |
| Gate 4 | Are the Milestone 12 artifacts approved? | Approve; approve with conditions; reject | Research gates stay as they are either way | Review with the registers above in view | Owner (formal review) | This report and the documents it lists |

The open research decisions D-Q4, D-Q14, D-Q20, D-Q30 and D-Q33 are not repeated here (DECISIONS.md, Part B).

## 12. Tests

| File | | Tests | What it guards (Milestone 12) |
|---|---|---|---|
| `tests/unit/test_release_handover.py` | new | 18 | Line endings: a text file differing by CRLF only is named and passes; a real change, a binary file, a doubled carriage return or a NUL byte fails; the CLI answers `SAME CONTENT` or `DIFFERENT`. Model provenance: offline reading of a synthetic cache; a missing file, another `refs/main`, a branch name; a blob link where links exist (skipped on this Windows account); upstream verified only when hash, size and commit agree; the command never asks the Hub unless `--online`, refuses `--online` while `HF_HUB_OFFLINE` is set, verifies or fails on a fake Hub record, reports an unreachable Hub without its message, and needs the repository's record. Release manifest: lock file, workflow and manifest helpers; repository differences fail and machine ones are reported; the manifest of this repository reads its committed records; it is the same whatever line endings, operating system or environment variables (no Windows separator; a changed setting appears under `machine` only); the command writes and checks a manifest; the declared statuses are those of IMPLEMENTATION_STATUS.md |
| `tests/unit/test_container_definition.py` | new | 6 | Base images only from arguments without default and only by digest; no port, no serving, a non-root user before any install; the lock file unchanged, no other index, no URL fetch, offline model cache; no secret; every file pattern of `.gitignore` excluded at any depth, plus `.git`, environments, `.env`, assets and the stray file; the default command runs the checks of CI. Static reading only: nothing is built |

No test was removed or weakened. The suite never makes a network request (the Hub is replaced by a fake in every test that reaches it; the reviewer also checked for socket attempts).

## 13. Quality checks

Run on the final tree after the recovery (§1), with the project's environment (`.venv/Scripts/python.exe -m …`, `.venv/Scripts/eye-of-ra`) and `HF_HUB_OFFLINE=1`:

| Command | Result |
|---|---|
| `python -m ruff check .`; `python -m ruff format --check .` | `All checks passed!`; 221 files already formatted |
| `python -m mypy` | `Success: no issues found in 192 source files` |
| `lint-imports` | 4 contracts kept, 0 broken |
| `python -m pytest --cov=eye_of_ra -rs` | `955 passed, 12 skipped in 340.26s`; total coverage **90.11 %** (required 80 %). The skipped tests are the 11 gated real-model tests and the symbolic-link test (this Windows account cannot create links). Node.js v24.19.0 is installed and the 15 page tests ran |
| `EYE_OF_RA_RUN_MODEL_TESTS=1 python -m pytest` on the five files that read the gate | 38 passed in 300 s, on this code just before the interruption (source snapshot unchanged since; not repeated) |
| `python -m pip_audit` | `No known vulnerabilities found` (the project itself is not on PyPI and is skipped) |
| `eye-of-ra validate-registry`; `validate-manifest` (slice-0.2.0, slice-0.1.0); `check-corpus` | `RESULT: OK` each |
| `eye-of-ra gate3-report --check`; `--check-manifest reports/milestone_09_reproducibility.json` | `RESULT: CURRENT` each |
| `eye-of-ra evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` | `SAME: inputs 0c9a774c…` |
| `eye-of-ra answer-audit-package --check` | `CURRENT` (`6f3f3976bda8`); audit DELEGATED / PENDING |
| `eye-of-ra openapi --check` | `CURRENT: contracts/openapi-v1.json matches the application (9 paths)` |
| `eye-of-ra source-snapshot --check reports/milestone_12_source_snapshot.json` | `SAME: source 3d4f35ca…` (also SAME in the clean clone) |
| `eye-of-ra release-manifest --check reports/milestone_12_release_manifest.json` | `RESULT: SAME` (also in the clean clone, with and without assets) |
| `eye-of-ra model-provenance` | local bytes MATCH; upstream NOT VERIFIED (D-Q36) |
| `uv lock --check` | the lock file is unchanged (no dependency added) |
| The Gate 3 result, preregistration, ledger and the answer-audit package | unchanged (`git diff` empty) |

Not pushed, so no CI run exists for this tree. The demonstration server was checked live after the recovery: health; the Great Sphinx identified (0.979318); a Meidum Pyramid lookalike `unknown` (`low_similarity`) with its answer abstained; a cited, grounded answer; `/v1/limits`; `/v1/metrics`; the page; a JSON log.

## 14. Independent review

**Method.** A fresh reviewer reviewed the Milestone 12 code, tests, container files, RUNBOOK.md, HANDOVER.md, the manifest and the document changes. It was an agent with no part in the implementation, read-only, with no network, no test or holdout data, and no real-model tests. **Verdict: 0 Critical, 2 High, 4 Medium, 12 Low.**

It confirmed:
- the new tests pass;
- ruff, format, mypy and import contracts are green;
- a clean clone of the current tree without assets passes the suite (950 passed, 12 skipped, 90.09 %) with no network attempt;
- `build_release_manifest` does not crash without assets;
- `model-provenance` and `release-manifest` make no socket or DNS call;
- `--online` refuses when `HF_HUB_OFFLINE` is set;
- revision `4610ca14…`, checksum `04d27f34…`, manifest `cffe0e4c…` and the thresholds agree across settings, records, preregistration and the manifest;
- HANDOVER's numbers (splits, licenses, corpus, contract, Gate 3 figures) match the repository;
- the line-ending diagnosis of the two historical records is right;
- every status is carried, and AC-16 stays NOT MET, not redefined;
- no personal path or e-mail address appears in the new files;
- nothing changed in the API, the page, `serve` or the composition since `d8804ea`.

| # | Severity | Finding | Disposition |
|---|---|---|---|
| 1 | High | Five "repository" fields of the manifest were written with Windows separators (`reports\\…`), so `release-manifest --check` would fail on Linux, in CI and in the container for the same commit | **Fixed**: POSIX paths; a test scans the manifest for Windows separators |
| 2 | High | The line-ending tolerance also applied to binary files: an array corrupted by a text-mode copy (bytes 10 to 13 10) would pass `evaluation-inputs --check` as `SAME CONTENT`, and recognition would be silently wrong | **Fixed**: only text files qualify (known text suffix, no NUL byte, no carriage return outside a CRLF pair); tests with a corrupted array, a doubled carriage return and a NUL byte |
| 3 | Medium | RUNBOOK said missing weights could be obtained by letting `build-gallery` download them; that command records whatever weights it loaded and overwrites the gallery, which re-anchors the start-up check (contradicting §12) | **Fixed**: weights by a copy, or with authorised network access by one `ask`, which downloads the pinned commit and refuses other bytes; "never `build-gallery`"; rebuilds only once `model-provenance` reports MATCH and every image is present |
| 4 | Medium | `.dockerignore` patterns matched at the root only (`*.npy` does not match below it), and images, other weight formats and caches were not excluded, unlike `.gitignore` | **Fixed**: `**/` patterns mirroring `.gitignore`; a test requires every file pattern of `.gitignore` in `.dockerignore` at any depth |
| 5 | Medium | The documents named `collect-slice` as a way to obtain the images, though it cannot rebuild a frozen store, and nothing verified stored images against the manifest | **Fixed**: images are obtained by copy only; `release-manifest` now counts the development images whose SHA-256 equals their record (683 of 683 here) |
| 6 | Medium | Records and statements ran ahead of the facts: the M12 records were stale against the tree being reviewed; the status said "independently reviewed" before the review ended; the clean-clone suite figure was that of `d8804ea`; RUNBOOK marked the M12 checks as tested in a fresh clone | **Fixed**: records regenerated after the fixes and checked again in the clone; phase A (`d8804ea`) and phase C (Milestone 12 tree) figures kept apart; RUNBOOK says where each was tested and that the two M12 records hold at the release commit only |
| 7–18 | Low | The tolerance was not exact for a doubled carriage return; a rebuilt calibration could never pass the listed verification; repository values depended on environment variables; the registry and schema were not in the manifest; `--out` wrote CRLF on Windows; "MATCH" for a file merely present in the cache; `--online` would send a stored token; the Dockerfile guard runs after the pull and its command did not mirror CI; the declared-status test is one-way; the M12 records presented as health checks; `model-provenance` outside the repository root; documentation slips (a section number, "only the service checks the checksum", the README container sentence, the CLAUDE.md map, the port mapping ARCHITECTURE §9 promised, `huggingface_hub` as a transitive dependency, the stray file) | **Fixed**: the doubled carriage return, calibration verification, defaults instead of environment, registry and schema, LF output, `PRESENT`, `token=False`, the CI checks in the container command and the pull noted, the scope of the M12 records, the repository-root message, the section number, the checksum sentence, README, the port mapping in HANDOVER §15. **Recorded, not changed**: the one-way status test; `huggingface_hub` (adding a direct dependency changes the lock); CLAUDE.md (the owner's working agreement); the stray file (the owner's instruction) |

Not checked by the reviewer: a real Linux run (simulated); a Docker build; `--online`; the real-model tests; the clean-clone rebuild and rehearsal figures; CI. The fixes were checked by the tests named above, the final suite, and the clean clone again (§4, phase C).

## 15. Acceptance assessments

Each is separate; none implies another.

| Assessment | Result | Why |
|---|---|---|
| Milestone 12 engineering completion | **PASS** | Every authorised task is done and tested: manifest, provenance check, line-ending diagnosis, container definition, runbook, handover, registers, reproduction. The tag and the commit are the owner's |
| Clean-clone reproducibility | **PARTIAL** | Environment, checks, suite, gallery, calibration, answers, real-model tests and a validation rehearsal reproduce. The embedding cache and the test-split report do not (AC-16 NOT MET), and the assets come from the operator |
| Deployment packaging | **BLOCKED** | The container is authored and statically checked, not built (D-Q37); there is no deployment target (D-Q7) |
| Security readiness | **PARTIAL** | Ready for one local user; not for a network (authentication, per-client limits, TLS absent; AC-18 NOT MET) |
| Research reproducibility | **PARTIAL** | Development-data results reproduce exactly. The Milestone 9 result is verified by its hashes, not recomputed (D-Q31) |
| Human validation | **NOT VERIFIED** | No person has judged labels, questions or answers (D-032) |
| Formal research gates | **FAIL** at this date | Gate 3 NOT PASSED, Gate B OPEN, Gate 2's independent evaluation OPEN, Gate 4 NOT PASSED |
| Production readiness | **FAIL** | A research demonstration for one machine; not approved, not authenticated, not deployed |

## 16. Remaining limitations

- AC-16 is not met and cannot be without D-Q31.
- The label audit needs test and holdout images to be shown to a person (§10).
- A new machine needs operator-provided images, weights and artifacts, and the embedding cache can only be copied.
- Upstream provenance of the weights is unverified (D-Q36).
- The container is unbuilt (D-Q37).
- Linux has not run the model or the service.
- The service is for one local user (§7). The log blocks if standard error is unread, and metrics reset with the process.
- Historical fingerprints were taken from a working tree with CRLF line endings; they verify as `SAME CONTENT` in a clean clone, not byte for byte.
- No release tag exists.
- `huggingface_hub` is imported directly but declared only through `timm`; the lock file pins it.
- CLAUDE.md's repository map does not list the Milestone 12 modules and documents (the owner's working agreement; not edited).

## 17. Provenance

- `base_commit`: `d8804eadd35a75b763d7f61a03686ae2f729661a`. The code of this report is the working tree identified by `reports/milestone_12_source_snapshot.json`: fingerprint ``3d4f35ca9741b31953a199a6e5ef2e8375389a8656c15217207a3be4ada01616`` over 199 files. Run `eye-of-ra source-snapshot --check reports/milestone_12_source_snapshot.json` on the commit that finally holds the work.
- Data: the evaluation inputs of Milestone 9 (`0c9a774c…`), unchanged; a separate record.
- Model: identified by the recorded checksum `04d27f34…` and the pinned commit, not hashed again for this record.
- The handover record: `reports/milestone_12_release_manifest.json`.
- Reproduction artifacts (clone, rebuilt artifacts, rehearsal results) were kept outside the repository and are not part of it.

## 18. What formal research and production acceptance require

**Research acceptance**:

1. The owner appoints independent reviewers (D-032).
2. The answer audit (AC-10 to AC-12) and D-Q30 for AC-14.
3. The independent question set (Gate 2).
4. The label audit (Gate B), after the owner decides how the sample's test and holdout images may be shown.
5. D-Q4 and, if needed, new data and a new preregistered evaluation for AC-1 and AC-4.
6. D-Q31 for AC-16.
7. The Gate 3 and Gate 4 reviews.

**Production acceptance** (none of it is approved):

1. D-Q7 (target) and D-Q34 (authentication, per-client limits, TLS); built and independently security-reviewed.
2. D-Q36 (upstream provenance) and AC-18 passing.
3. D-Q35 and AC-15 on the reference hardware.
4. D-Q37 and a built, tested, digest-recorded image.
5. Operations: a supervisor, log rotation, monitoring of `/v1/metrics`, backups of the assets.
6. A tagged release with CI evidence.
7. The research gates above, because the system's unknown detection does not yet meet AC-4.
