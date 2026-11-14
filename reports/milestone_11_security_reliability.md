# Milestone 11 — Security, reliability, privacy and operational hardening

**Date:** 2026-11-13, final engineering closeout 2026-11-14 · **State:** implemented, tested, measured and independently reviewed twice on the working tree over `6efd389`; **not committed** (the owner authorises the Git closeout separately). Engineering work under D-035; it claims no research or release acceptance.

**Research statuses, unchanged by this milestone:** Gate 3 NOT PASSED · AC-1 partly met · AC-4 not met · AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING · Gate B OPEN · Gate 2's independent evaluation OPEN. No threshold, criterion, model, dataset or evaluation file was changed; the frozen test split and the reserved holdout were not read; `gate3-evaluate --final` was not run; only synthetic files and calibration or validation photographs were used (§15).

**Milestone 11 acceptance in one line:** AC-15 met on this machine and PENDING the reference hardware (D-Q35); **AC-18 NOT MET** (no authentication or per-client rate limit for a deployment beyond this machine, D-Q34; the upstream file of the pinned model revision is not verified, D-Q36); container BLOCKED and NOT VERIFIED (D-Q7). Details in §18.

## 1. Preflight

| Item | Found |
|---|---|
| Repository | `E:\Blitz Eye Of Ra`, remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git`, branch `main` |
| HEAD | `6efd389681df6aa28acbdf0ba70dc5b46098cd9c` locally and on `origin/main`, on 2026-11-13 (also checked on the remote with `git ls-remote`) and at the closeout on 2026-11-14 (local refs). The Milestone 11 work is uncommitted on top of it; nothing was amended, stashed or force-pushed |
| CI history | Run #13 on `6efd389` verified in the signed-in GitHub page and its job log on 2026-11-13: success in 2m 42s, 857 passed, 9 skipped (the gated model tests; the 15 Node.js page tests ran), coverage 89.82 %, `openapi --check` CURRENT, pip-audit clean. Run #12 on `2da6e7d` green, run #11 on `56b8654` failed on one Linux-only test (fixed in `2da6e7d`), run #10 on `5a9df91` green. A green run is an engineering check, not a research-gate approval |
| Stray root file | `tone 4 end-to-end vertical slice` followed by a private-use character: 4,916 bytes of a coloured `git diff --stat` (terminal output saved by accident on 2026-11-09). Disposable by its content, but left untouched and unstaged: its removal needs the owner's separate authorisation |
| Documents read | PROJECT_SPEC.md (§4 NFR-3, NFR-6, NFR-7, NFR-10; §5 AC-15, AC-16, AC-18; §8 rows 11 and 12), ARCHITECTURE.md, DECISIONS.md (D-032 to D-038, D-Q4, D-Q7, D-Q33 to D-Q35), IMPLEMENTATION_STATUS.md, CLAUDE.md, reports/milestone_10_api_demo.md (§14b, the review findings) |

## 2. The requirements of Milestone 11

**Authoritative** (PROJECT_SPEC.md §8, row 11): deliverables *authentication, rate limits, input validation, structured logging, metrics, container, load test*; acceptance check **AC-15** (p95 latency on reference hardware: recognition ≤ 1.0 s, full answer ≤ 6 s) and **AC-18** (every item of the NFR-6 security checklist passes). Related requirements: NFR-3 (five concurrent requests with p95 no worse than twice the single-request p95; provisional, D-Q4), NFR-5 (privacy), NFR-7 (structured logs, metrics), NFR-10 (container).

**The owner's briefs for this milestone** set the order and the limits. The first brief (2026-11-13) asked for: bounded admission with 503 and retry guidance; image limits and hostile-input tests measured by the operating system; 16-bit greyscale refused, not converted; one validated settings contract and a complete `/v1/limits`; cancellation and task lifecycle; privacy-safe logging; an audit of the routes; failure injection; before and after benchmarks; documentation; an independent review. The closeout brief (2026-11-14) added: an acceptance matrix in five categories; minimal privacy-safe metrics without a large dependency; the limits of the loopback controls stated; container feasibility and model provenance established without downloads; a recheck of reliability, with guidance for the log; one more focused review. Both said: no speculative authentication; no external queue; no Milestone 12 work; no commit or push.

**Reconciled scope.** Authentication and per-client rate limits were not built: the service refuses to listen beyond this machine, so no client but the programs of this machine can reach it (D-038, D-Q34). The container was not built: it is BLOCKED and NOT VERIFIED (§11). Metrics were built at the closeout (§8). The model revision was pinned at the closeout, and its upstream file is not verified (§10). Each requirement is in the acceptance matrix (§18) with its category.

## 3. What was built

| Area | Change | Files |
|---|---|---|
| Admission | Uploads admitted before their body is read; two processed, four waiting, one more 503 `overloaded` with `Retry-After`; deadlines for the body, the wait and each computation; slots kept for threads of ended requests; thread exceptions collected | `interfaces/admission.py` (new), `interfaces/api.py` |
| Serving | Loopback only; host guard and refusal of uploads not marked same-origin; 256 connections, each closed if the headers of its next request do not arrive within 10 s; graceful shutdown in 30 s | `interfaces/cli_slice.py`, `interfaces/http_protocol.py` (new), `interfaces/api_errors.py` |
| Images | 16-bit greyscale refused (`unsupported_pixel_format`); one image-type registry; limits are ceilings | `domain/images.py`, `adapters/image_store.py`, `config/settings.py`, `interfaces/composition.py`, `interfaces/cli.py` |
| Model integrity | The encoder loads the weights file it resolved and hashes that file; it must match the SHA-256 and the model identifier recorded with the gallery, or nothing is served. **Closeout:** the weights come from one pinned Hugging Face commit (`encoder_revision`), for the service and the research commands | `adapters/timm_encoder.py`, `interfaces/composition.py`, `interfaces/cli_slice.py`, `interfaces/cli_research.py`, `config/settings.py` |
| Logging | One line per request (`eye_of_ra.requests`); library messages cut to their first line; a failing handler writes one fixed line. **Closeout:** where the log goes, checked on the real service (§7) | `interfaces/api_errors.py`, `interfaces/service_logging.py`, README.md |
| Metrics (closeout) | `GET /v1/metrics` for a loopback client: requests by declared route and status, errors by code, decode and recognition outcomes, duration buckets, current load; in memory, bounded, no dependency | `interfaces/metrics.py` (new), `interfaces/api.py`, `interfaces/api_errors.py` |
| Contract | 1.1.0, additions only: six fields of `/v1/limits`, six error codes, 408 on the upload routes, `GET /v1/metrics` (nine paths) | `contracts/openapi-v1.json` (generated) |
| Evidence | Admission and failure-injection tests, real-socket protocol and shutdown tests, metrics tests, a burst probe, a load test, a checklist test | `tests/integration/test_admission.py`, `tests/integration/test_http_protocol.py`, `tests/integration/test_metrics.py`, `tests/burst_probe.py`, `tests/service_load.py`, `tests/unit/test_security_checklist.py` |

## 4. Upload admission and concurrency

```
request ──► request id, headers, log line, metrics ──► host guard (serve) ──► last-resort 500 ──► ADMISSION ──► body limit ──► route
                                                                                          │
               POST /v1/identify, /v1/ask: admitted < processing + waiting ?  ──no──► 503 overloaded, Retry-After: 5 (body not read)
                                                                                          │ yes: body must arrive within 30 s (else 408)
                                           route: wait for a processing slot ≤ 30 s (else 503 overloaded)
                                                  decode, then recognise, each in a worker thread ≤ 60 s (else 503 processing_timeout)
                                                  slot released when the request ends and its thread has ended
```

- **Bounds.** `max_concurrent_inference` (default and ceiling 2), `max_waiting_uploads` (default 4, ceiling 16), `upload_wait_seconds` 30 (1–120), `upload_body_seconds` 30 (1–120), `processing_timeout_seconds` 60 (5–300). The web server holds at most 256 connections; beyond them it answers 503 itself; a connection that does not complete the headers of its next request within 10 s is closed (`interfaces/http_protocol.py`), so idle or half-sent connections cannot hold them.
- **Accounting.** The admission ticket is taken by the middleware and returned in a `finally`; the processing slot is a per-event-loop `asyncio.Semaphore` released exactly once, by the end of the request or, if a thread still runs, by that thread's completion callback; both counters (`admitted`, `busy`) are found at zero by the tests after every outcome: success, refused image, decoder failure, model failure, invalid question, wait timeout, processing timeout, body timeout, cancellation while waiting, while working, and while the work fails, and after a graceful shutdown with an upload in progress.
- **Memory bound.** At most six uploads are inside the service, each with its body (≤ 20 MiB, held once by the multipart parser and once read), and at most two decodes at a time (≤ 0.3 GB each at the image limits, D-037): about 0.8 GB in the worst case, independent of the number of clients. Measured: §13.
- **No external queue**, no new task per waiting request beyond the request's own, no new dependency.
- **Global, not per client.** The bounds hold for all clients together. One client can take every slot and make every other client wait or be refused; on the loopback interface every client has the same address, so a per-client limit would need an identity the service does not have (D-Q34).

## 5. Image formats and limits (verified in the code)

| Limit | Value | Where | Since |
|---|---|---|---|
| Upload bytes | 20 MiB (ceiling) | `max_image_bytes`, body limit 20 MiB + 64 KiB | M10 |
| JPEG and PNG pixels | 24,000,000 (ceiling) | `max_image_pixels`, from the header | M10 closeout |
| WebP pixels | 12,000,000 | half of the above, from the file's own header | M10 closeout |
| Processing side | 3072 px longer side (ceiling); a JPEG between 1536 and 3072 | `max_decoded_side` | M10 closeout |
| Model input | shorter side to 224 px (bicubic), centre crop 224 × 224 | the encoder's `timm` transform | M4 |
| PNG metadata | 8 MiB of text and colour profiles, once inflated | `UPLOAD_METADATA_LIMIT` | M10 closeout |
| Header parsing | 65,536 PNG chunks or JPEG steps | `UPLOAD_PARSER_STEPS` | M10 closeout |
| EXIF | the orientation tag only | `_upright` | M10 closeout |
| Pixel formats | 16-bit greyscale refused (`I;16`, `I`, `F`); 16-bit colour read as 8 bits | `_UNSUPPORTED_PIXEL_MODES` | **M11** |
| Concurrency | 2 processed, 4 waiting | `max_concurrent_inference`, `max_waiting_uploads` | **M11** (waiting) |

**16-bit greyscale (D-038).** Pillow opens a 16-bit greyscale PNG as `I;16` and converts it to RGB by clipping: every sample above 255 becomes 255, so a mid-grey photograph (30,000 of 65,535) turned white (`tests/unit/test_upload_decoding.py`). The specification does not ask for 16-bit support, so the policy is fail-closed: 415 `unsupported_pixel_format`, "Save it as an 8-bit image", in every decoder. Pillow reads 16-bit RGB, RGBA and grey-with-alpha as 8-bit modes keeping the high byte, which is correct; they stay accepted (tested). Compatibility: a client that sent such a file used to get a decision on a white image and now gets a 415. Research: none of the 451 stored calibration and validation photographs is a blank white frame (§15), so the defect left no mark on the development data; the test split and the holdout were not inspected.

## 6. Cancellation, lifecycle and shutdown

- A cancelled request (client gone, server stopping) returns at once: 0.08 ms median over 20 trials; its slot is released when its thread ends (406 ms median after the cancellation for 500 ms of work cancelled at 100 ms); counters back to zero (§13).
- A thread's exception is always collected by its completion callback, so asyncio never reports it as "never retrieved" with its message; a test cancels requests whose work fails and finds no such log line and no planted text.
- Repeated cancellation cannot take more threads than the processing bound: ten waves of four cancelled requests never ran more than two computations at once.
- The model and the gallery are loaded once before the server listens and live as long as the process; nothing releases them while requests run.
- **Shutdown with a request in progress (closeout).** `serve` hands uvicorn `timeout_graceful_shutdown=30`. A test (`test_http_protocol.py`) runs the synthetic service on a real uvicorn server, starts an upload whose recognition takes 0.8 s, waits until the recognition has started and the upload holds its processing slot (asserted: one admitted, one slot taken), then tells the server to stop: the upload is answered 200, the server thread ends, the admission counters are zero and the port accepts nothing more. The test sets `should_exit`, which is what uvicorn's own signal handler sets on Ctrl+C or SIGTERM (`Server.handle_exit`); the delivery of a real signal to a process was not exercised. A second Ctrl+C stops at once (uvicorn's `force_exit`), and a computation still running after the 30 s ends with the process.
- `run_to_completion` of the Milestone 10 closeout, whose wait re-received anyio cancellations in a loop, is replaced by the completion callback; nothing else used it.

## 7. Logging privacy and where the log goes

Kept from Milestone 10: one ASCII JSON object per line, exceptions as their type, warnings as category and location, local paths redacted, no access log, no WebSocket, no multipart-parser messages. Added:

- **One line per request** on `eye_of_ra.requests` with `request_id`, `method` (a standard one, else `other`: a client may send any token as its method), `route` (the declared template, `-` for an unmatched path), `status`, `code`, `decision` (`identified` or `unknown:<reason>`), `duration_ms`. Never the path or query sent, the client address, a header, a cookie, a file name, a question, a landmark or a score.
- **Library messages** (any logger but this package's, the web server's and captured warnings) are written as their first line, at most 200 characters: asyncio appends the repr of an exception on its second line.
- **A record that cannot be written** leaves `{"level": "ERROR", "logger": "eye_of_ra.logging", "message": "a log record could not be written", "cause": "<type>"}` instead of the library's traceback; the request goes on.
- Tests plant values in the file name, the question, headers, a cookie, the query, image metadata, exception messages, warnings and failure reasons, in a fresh process with the configuration of `serve`: every line is JSON, every request has its line, nothing planted and no local path appears (`tests/integration/test_log_privacy.py`, five tests).

**The blocking limitation.** The log handler writes each line to standard error synchronously. There is no in-memory buffer, no queue and no background writer, so nothing about the log grows without bound. The cost is that a request waits while its line is written. If standard error is a pipe nobody reads, the pipe fills and the service stops at its next line; the first benchmark of this milestone ran into exactly that. This is documented, not engineered away: a bounded queue would drop lines or block in the same way when full.

**Operator guidance (README.md, "Where the log goes"), checked on the real service at the closeout:**

| Way | Result on this machine |
|---|---|
| `cmd /c ".venv\Scripts\eye-of-ra serve 2>> artifacts\serve-log.jsonl"` | Every line of the file is one JSON object (6 lines after start-up, a health check and one identification; parsed with `json.loads`) |
| `cmd /c "uv run eye-of-ra serve 2>> …"` | The file also holds uv's own messages ("Building eye-of-ra", a hard-link warning) before the service's lines: not recommended |
| Windows PowerShell 5.1 `… 2> file` | Every line of standard error is wrapped in PowerShell's error text (`NativeCommandError`, checked with a one-line program): do not use |
| A POSIX shell (`.venv/bin/eye-of-ra serve 2>> artifacts/serve-log.jsonl`), systemd's journal | Documented, not run (no Linux machine in this milestone) |

A request line is about 240 to 270 bytes (measured: 241 to 271). The service does not rotate the file. `artifacts/` is git-ignored. On the real service, a non-image uploaded as `secret-name.jpg` with the question `secret question` left two lines (`upload refused` with `cause: UnidentifiedImageError`, and the request line), and `secret` appears nowhere in the file.

## 8. Metrics (closeout)

`GET /v1/metrics` answers a client on this machine (`127.0.0.1` or `::1`) with the counters of `interfaces/metrics.py`; any other client gets 404 `not_found`, the answer for an address with nothing at it. The service listens on the loopback interface anyway, so the check is a second line, not authentication.

| Field | What it counts |
|---|---|
| `uptime_seconds` | Since the process started (counters reset with the process) |
| `requests` | Requests by declared route and HTTP status: successful and failed responses and overload rejections (`503`) per route. A request refused before routing (the admission, the body limit, the host guard) counts under the declared route its path names exactly; `-` is any path the service does not declare (never the path sent); status `0` means no response was sent |
| `errors` | Error responses by contract code: `overloaded`, `processing_timeout`, `request_timeout`, `invalid_image`, and so on |
| `processing` | Decode and recognition computations by outcome: `succeeded`, `refused:<kind>` (decoder refusals by kind, one of six fixed values: `too_many_bytes`, `too_many_pixels`, `unsupported_type`, `undecodable`, `too_much_metadata`, `unsupported_pixel_format`), `failed` (an inference or decoder fault), `cancelled`, `processing_timeout` |
| `durations` | Successful computations per stage: count, sum, maximum and eleven fixed buckets (ten bounds from 0.05 s to 60 s, and one above) |
| `load` | Now: uploads admitted (processing and waiting), processing slots taken, and the bounds |

- **Privacy.** Every key is a value of the service, so the set of keys is fixed by the code whatever clients send. No file name, question, image data, header, cookie, address or identifier can appear: the route is the declared template, a status is an integer, a code comes from the contract, and an outcome is a stage name or the kind of a refusal. A test sends 300 requests to distinct unknown paths with a planted query and cookie, 300 with an invented method, and an upload with a planted file name, query and headers: the routes counted stay `-`, `/v1/health` and `/v1/identify`, the errors stay two contract codes, and the planted text appears nowhere (`test_metrics.py`).
- **Bounds.** A fixed number of counters and ten buckets per stage; memory does not grow with traffic. A lock guards the counters, which worker threads and the event loop both update.
- **No dependency.** Standard library only; no Prometheus client. The format is the service's own JSON, described in the contract (`MetricsOut`).
- **On the real service** (closeout, calibration photograph `img_a6513b56e4ad8f18`): after one health check, one identification, one question, one unknown path and one refused upload, `/v1/metrics` reported `/v1/identify` 200: 1, `/v1/ask` 200: 1 and 400: 1, `-` 404: 1; errors `invalid_image` 1, `not_found` 1; decode `succeeded` 2 and `refused:undecodable` 1; recognition `succeeded` 2 (0.20 s and 0.26 s); load 0 of 6.
- **Not counted:** the web server's own answers: its 503 beyond 256 connections is not counted at all, and a request still running when the 30 s of a graceful shutdown end is counted with status `0` and outcome `cancelled` while uvicorn answers it 500 (closeout review).
- **Not provided:** a Prometheus text format, history beyond the process, per-client figures, tracing.

## 9. API and configuration

- **Contract 1.1.0** (additions only; `contracts/openapi-v1.json` regenerated, drift test current, nine paths). `/v1/limits` adds `max_webp_image_pixels`, `max_processing_side`, `model_input_side`, `max_concurrent_processing`, `max_waiting_uploads`, `retry_after_seconds`. New codes: `overloaded` and `processing_timeout` (503, with `Retry-After`), `request_timeout` (408), `unsupported_pixel_format` (415), `invalid_host` (400) and `cross_site_request` (403) under `serve`. New route `GET /v1/metrics`. No field removed or retyped; no code changed meaning.
- **Settings.** One registry of image types (`domain.images.SUPPORTED_IMAGE_TYPES`) checked by every command before it runs; an empty or repeated list and stored uploads refused by `Settings`; the image and load limits are ceilings (`max_image_bytes` ≤ 20 MiB, `max_image_pixels` ≤ 24 M, `max_decoded_side` ≤ 3072, `max_concurrent_inference` ≤ 2, `max_waiting_uploads` ≤ 16, deadlines bounded, `max_question_chars` ≤ 500, `encoder_image_size` ≤ 518); `encoder_revision` must be a 40-character commit (a branch name is refused). Every refusal is `error: invalid configuration: <setting>: <problem>`, exit 2, without the value, a path or a traceback.
- **Serving.** `serve` refuses any address but 127.0.0.1, localhost and ::1 before loading anything; host guard; an upload is accepted only when a browser marks it `same-origin` or `none`, or a script sends no mark (another port of this machine is the same site to a browser); 256 connections with a 10 s deadline for request headers; graceful shutdown; WebSocket handling off (as in Milestone 10).
- **What the serving checks are not.** The loopback rule and the `Host` and `Sec-Fetch-Site` checks protect against other machines and against web pages in a browser; they are not user authentication. Every program and every user account of this machine can call every route. Remote serving stays disabled until protection the owner approves exists (D-Q34, D-Q7).
- **Route audit.** Request size: the body limit applies to every route; the upload routes are admitted and timed; the other routes read no body (`/v1/landmarks`, `/v1/limits`, `/v1/version`, `/v1/health`, `/v1/metrics`) or decode one stored JPEG at a reduced scale (evidence thumbnails, gallery images only). Security headers on every response (Milestone 10). Health is liveness and readiness at once: the pipeline is loaded before the server listens. No upload is persisted (tested since Milestone 10). Complexity: a request carries one image and at most one question (more parts are refused).

## 10. Model revision and provenance (closeout)

| Item | Found | Status |
|---|---|---|
| Model | `timm/vit_small_patch14_dinov2.lvd142m` on the Hugging Face Hub, file `model.safetensors` (88,240,510 bytes), safetensors only; architecture code from timm 1.0.31 (lock file) | — |
| Local cache | `snapshots/4610ca143709d58a633b6397a74412c2c3842454/model.safetensors`; `refs/main` holds `4610ca14…`, written by the Hub client when the weights were downloaded on 2026-11-09 | Read from local metadata |
| `blobs` folder | Empty: on this Windows machine without symbolic links the Hub client stores the file in the snapshot folder, so the LFS object id (the upstream SHA-256) is not kept offline | — |
| Local checksum | SHA-256 `04d27f3400d059fc0cfd7d17dd1909a75bf3ea8fb3eeb48b97cb99e57ee20081`, equal to the record in `artifacts/slice-0.2.0/gallery/gallery_build.json` | Checksum of **local bytes** |
| Pin | `Settings.encoder_revision` (default `4610ca14…`, 40 hexadecimal characters only; `EYE_OF_RA_ENCODER_REVISION`), passed by `build_pipeline` to `TimmEncoder`, which resolves the file of that commit once (`hf_hub_download(revision=…)`), builds the model from it and hashes it | **Pinned** |
| Pinned load | Gated test: the loaded file lies in the snapshot folder of the pinned commit and its SHA-256 and model identifier equal the gallery record; the other gated tests pass with it (§15) | Verified locally |
| Upstream | Whether the Hub's file of commit `4610ca14…` has SHA-256 `04d27f34…` | **NOT VERIFIED** (no network access was authorised; D-Q36) |
| Research and evaluation commands | `build-gallery`, `calibrate`, `evaluate-slice` and `embed` built the encoder without a revision, so they took what the Hub's `main` names (the closeout review's second Medium finding). They now load the pinned commit too (`embed` only for the configured encoder; another encoder named for a benchmark has no pinned commit), and a test requires every construction of the encoder to name a revision. None of them was rerun; with `HF_HUB_OFFLINE=1` they resolved to the same commit before, so the evaluation inputs are unchanged (`evaluation-inputs --check` SAME) | **Pinned** (closeout) |
| Another encoder | The commit belongs to the default model: setting `EYE_OF_RA_ENCODER_MODEL` to another model without its own commit fails to load (closed) | Documented |

The distinction matters: the checksum proves the service uses the bytes the gallery was built with; it does not prove those bytes are the upstream publication of that commit. NFR-6's "pinned revisions" is therefore **PARTIAL**: the revision is pinned, its upstream file is unverified. Nothing about the model or its inference was changed.

## 11. Container feasibility (closeout)

**Result: BLOCKED, NOT VERIFIED. No Dockerfile was added.**

| Question | Found |
|---|---|
| Is a container tool installed? | Docker client 29.7.2 (`docker version`) |
| Is an engine running, with local images? | No: `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`. No local image could be listed; starting Docker Desktop was not part of this brief |
| Could the image be built offline from local files? | No. It needs a Linux base image (none available locally) and Linux wheels. The local uv cache holds PyTorch 2.15.0 as a Windows build only (`cp313-cp313-win_amd64`) |
| Would the lock file give a CPU-only image? | No. On Linux `uv.lock` resolves PyTorch 2.15.0 from PyPI with its CUDA packages (`cuda-bindings`, `triton` and 15 `nvidia-*` entries). A CPU-only image needs the PyTorch CPU index, which is a change of dependencies |
| Would it fit the serving policy? | A container publishes a port on an interface other than its own loopback, which `serve` refuses (D-038); that waits for D-Q34 and D-Q7 |

What a container needs: an authorised download of a base image and of the Linux CPU wheels; a decision on the package index (CPU-only PyTorch); a decision on serving beyond the loopback interface (D-Q34) and on the deployment target (D-Q7). NFR-10 stays open; the container is a Milestone 12 portability item.

## 12. AC-18: the NFR-6 security checklist

| NFR-6 item | Evidence | Result |
|---|---|---|
| Input validation: content sniffing, size, dimensions, decompression bombs | Type from the bytes; byte, pixel, WebP-canvas, metadata and parser-step limits before decoding; 16-bit greyscale refused; hostile files of three reviews refused or bounded (`test_image_decoding_rules.py`, `test_upload_decoding.py`, `test_upload_memory.py`, `test_admission.py`, `test_api_hardening.py`) | **PASS** |
| API-key authentication and rate limiting for non-public deployments | Not built. `serve` refuses every non-loopback address, so the only deployment is this machine; admission bounds the load of all clients together, not of each (`test_admission.py`, `test_serve_command.py`). The loopback and host checks are not authentication | **NOT MET** (D-Q34) |
| Secrets only through the environment | No secret exists; settings from the environment or a git-ignored `.env`; no tracked `.env` (`test_security_checklist.py`) | **PASS** |
| Retrieved text treated as untrusted data | No prompt exists (extractive generator, D-030); corpus text is sanitised and quoted, never executed, and hostile text never becomes markup on the page (Milestones 6 and 8 tests; `test_demo_page_script.py`) | **PASS** |
| Structured-output validation | Response models are the contract (`test_openapi_contract.py` validates real responses); the claim verifier checks every quoted statement (Milestone 8) | **PASS** |
| Weights from safe formats with pinned revisions and checksums | Safetensors only; the file the model was built from is hashed and must equal the SHA-256 and model identifier recorded with the gallery before serving (`test_security_checklist.py`; gated `test_pipeline_real.py` with a tampered checksum); the revision is pinned to a commit (closeout); the upstream file of that commit is not verified (§10) | **PARTIAL** (D-Q36) |
| Dependency vulnerability scanning in CI | `pip-audit` step of `.github/workflows/ci.yml`; clean on this tree | **PASS** |

**AC-18: NOT MET.** Five items pass; authentication and rate limiting for a deployment beyond this machine are not built (D-Q34), and the pinned revision is not verified upstream (D-Q36). AC-18 is not formally satisfied, and the service is not exposed beyond this machine.

## 13. Benchmarks

**Which code was measured.** The before-and-after measurements below were taken on 2026-11-13 on the Milestone 11 tree before the fixes of the first independent review and before the closeout. Those changes affect connection handling, the request log line, how the weights are loaded (bit-identical embeddings), two settings ceilings, the metrics counters (a lock and a few additions per request) and the pinned revision (the same file). The closeout measurements on the final tree are in the last part of this section.

**Machine and method.** Windows 11 (10.0.26200), Intel family 6 model 183, 20 logical processors, CPU only, Python 3.13.9, torch 2.15.0+cpu; one fresh process per measurement; memory from the operating system (peak working set; `tests/memory_probe.py` and `tests/service_load.py` read it with `GetProcessMemoryInfo`, and the resident set on Linux), never from Python's heap alone. "Before" is the code of `6efd389` (Milestone 10, extracted with `git archive`), "after" this tree; both read the same data, artifacts and model. Linux CI keeps functional bounds only (the burst test); timings are from this machine. Other programs ran on the machine during some runs and are named where known.

**Memory under a burst of large uploads** (`tests/burst_probe.py`: synthetic service with the real decoder, a 24-megapixel JPEG of 15.3 MB, all uploads at once, sent straight to the ASGI application):

| Concurrent uploads | Before: statuses | Before: peak rise | Before: p95 of answered | After: statuses | After: peak rise | After: p95 of answered | After: time to refuse |
|---|---|---|---|---|---|---|---|
| 8 (two waves) | 16 × 200 | +222 MB | 0.94 s | 12 × 200, 4 × 503 | +192 MB | 0.60 s | < 1 ms |
| 24 (two waves) | 48 × 200 | +467 MB | 4.66 s | 12 × 200, 36 × 503 | +199 MB | 0.61 s | < 1 ms |
| 48 (one wave) | 48 × 200 | +835 MB | 8.87 s | 6 × 200, 42 × 503 | +191 MB | 0.59 s | < 1 ms |

**How to read it.** Each p95 is computed over answered (200) uploads only; refused uploads are counted separately, with their own time. The lower p95 after the change is not faster inference. The work per upload is the same; fewer uploads are inside the service at once, so each waits less, and the others are refused at once and must retry later. Before, memory and waiting grew with every upload; after, both stay flat whatever the number of clients.

**Concurrent hostile uploads, after** (24 at once, same probe): a 19 MB EXIF block: 6 answered, 18 refused, +252 MB; a PNG of 63 inflating text chunks with 24-megapixel pixels: 6 refused 400 by the pre-scan, 18 refused 503, +11 MB; a 20 MB JPEG of five million empty segments behind an end-of-image marker: 6 refused 400, 18 refused 503, +132 MB, 0.53 s for all; a 12-megapixel WebP: 6 answered, +413 MB (two WebP decodes at once, as D-037 predicts).

**Latency with the real model** (`tests/service_load.py` against `serve`; 20 calibration photographs; 40 requests per route and level after one warm-up request each; every request answered):

| Route, clients | Before p50 / p95 / max | After p50 / p95 / max |
|---|---|---|
| `/v1/identify`, 1 | 0.195 / 0.291 / 0.307 s | 0.207 / 0.314 / 0.328 s |
| `/v1/ask`, 1 | 0.196 / 0.508 / 0.558 s | 0.200 / 0.505 / 0.581 s |
| `/v1/identify`, 5 | 0.735 / 0.976 / 1.036 s | 0.682 / 0.852 / 0.889 s |
| `/v1/ask`, 5 | 0.841 / 1.188 / 1.220 s | 0.769 / 1.146 / 1.155 s |

All 320 requests of each run answered 200. The differences are within the variation between runs.

**Repeated requests.** 300 sequential requests (150 per route) after the load: working set 509 → 512 MB before, 519 → 513 MB after, peak 557 MB in both; no growth.

**Start-up** (process start to the first answer of `/v1/health`, loading the model, the gallery and the corpus): 13.7 s for the first run of the day (before) and 6.8 s (after); the difference is the warm disk cache, not the code. Not a stable measurement.

**Cancellation clean-up** (admission alone, 20 trials, 500 ms of work cancelled after 100 ms): the request returned in 0.08 ms (median; 0.11 ms at most); its slot came back 406 ms later (median; 427 ms at most), when the thread ended; counters at zero.

**Final tree (closeout, 2026-11-14).** The same two measurements were repeated on the final code, after both reviews and the closeout changes, with no other test run on the machine (processor load about 20 % before the start).

- *Latency* (`tests/service_load.py http://127.0.0.1:8000 <pid> 40 1 5` against `serve`, started as README.md says with standard error to a file): `/v1/identify` one client 0.233 / 0.335 / 0.348 s (p50 / p95 / max), five clients 0.633 / 0.945 / 1.056 s; `/v1/ask` one client 0.269 / 0.636 / 0.640 s, five clients 0.677 / 1.131 / 1.225 s. All 160 measured uploads and the two warm-up requests answered 200. Working set 473 MB before and 517 MB after, peak 555 MB. Within the variation of the earlier runs; the one-client full-answer p95 is 0.13 s above the earlier 0.505 s, still far below 6 s. Afterwards `/v1/metrics` reported 81 answered requests per upload route, 162 successful decodes and 162 successful recognitions (longest 0.58 s), no error and an empty service. The log file held 168 lines, every one a JSON object (164 request lines, at most 283 bytes).
- *Burst memory* (`tests/burst_probe.py`, 48 concurrent uploads of a 15.3 MB 24-megapixel JPEG, one wave): 6 answered (p95 0.60 s, over the answered uploads only), 42 refused 503 in under a millisecond, peak rise +191.5 MB, the same as before the closeout (+191 MB).

**AC-15.** On this machine, one client: recognition p95 0.314 s (≤ 1.0 s) and full answer p95 0.505 s (≤ 6 s); with five clients 0.852 s and 1.146 s, still within; on the final code 0.335 s and 0.636 s with one client, 0.945 s and 1.131 s with five. **Met on this machine; assessment PENDING** until the owner names the reference hardware (D-Q35).

**NFR-3** (provisional): five clients against one must keep p95 within twice: recognition 0.852 s against 2 × 0.314 = 0.628 s, full answer 1.146 s against 1.010 s. On the final code: recognition 0.945 s against 2 × 0.335 = 0.670 s (missed), full answer 1.131 s against 1.272 s (within). **Not met**, before as after, because recognition misses it: two computations at a time on a CPU-bound model.

## 14. Tests

| File | | Tests in the file | What it guards (Milestone 11) |
|---|---|---|---|
| `tests/integration/test_admission.py` | new | 11 | Admission before the body is read (capacity, no read beyond it), bursts answered or refused at once with `Retry-After`, the wait, processing and body deadlines, repeated cancellation within the bound and without logged exceptions, failures that leave the service usable with exact counters, a lease runs one computation at a time, the request log line (route as declared, method `other`), and the burst probe in a fresh process (24 × 15 MB: six answered, peak rise below 320 MB) |
| `tests/integration/test_http_protocol.py` | new | 4 | A real uvicorn server: idle and half-sent connections are closed after the header deadline and the cap frees; the same on a kept-alive connection; the deadline of `serve`; **closeout:** an upload in progress is answered when the server is told to stop, the counters return to zero and the port then refuses connections |
| `tests/integration/test_metrics.py` | new (closeout) | 10 | Requests by route and status, errors by code, decode and recognition outcomes (success, refusal by kind, model failure, overload) and the load are counted exactly; 300 unknown paths, 300 invented methods and planted file name, query, cookie and headers add no key and appear nowhere; only a loopback client reads the metrics (404 otherwise); an unknown stage is refused and durations fall in the fixed buckets |
| `tests/unit/test_security_checklist.py` | new | 11 | No tracked `.env`; no secret in the settings; the encoder must match the gallery record (checksum and model identifier); no record, no service; **closeout:** the encoder revision is pinned to a 40-character commit |
| `tests/unit/test_upload_decoding.py` | changed | 81 | 16-bit greyscale refused by every decoder; 16-bit colour read as 8 bits correctly |
| `tests/unit/test_service_logging.py` | changed | 49 | No setting raises a limit above its ceiling; a branch name is refused as the encoder revision (closeout); a failing handler leaves one fixed line; library messages cut to their first line; the request-line fields |
| `tests/unit/test_api_middlewares.py` | changed | 25 | The host guard: names of this machine only, the name sent never echoed; uploads refused unless same-origin or unmarked; other traffic passes |
| `tests/integration/test_log_privacy.py` | changed | 5 | One request line per request in a fresh process with the logging of `serve`, without anything planted |
| `tests/integration/test_api_hardening.py` | changed | 30 | 16-bit greyscale answered 415 `unsupported_pixel_format`; settings refused where they are built and by the service; the contract command refuses them before running |
| `tests/integration/test_serve_command.py` | changed | 13 | `serve` refuses four non-loopback addresses before loading; the host guard on the served application; connection cap, header-deadline protocol and graceful shutdown handed to uvicorn; settings refused before any command |
| `tests/integration/test_upload_memory.py` | changed | 12 | The bound of two and the held images under the admission; a cancelled request returns at once and keeps its slot until its thread ends, without a logged exception |
| `tests/integration/test_api_service.py` | changed | 26 | `/v1/limits` of contract 1.1.0 |
| `tests/integration/test_openapi_contract.py` | changed | 14 | Version 1.1.0; 408 documented on the upload routes; `GET /v1/metrics` in the contract (closeout) |
| `tests/integration/test_demo_page_script.py` | changed | 15 | The page shows contract 1.1.0 |
| `tests/integration/test_demo_real.py` | changed (gated) | 5 | The real service reports contract 1.1.0 |
| `tests/integration/test_pipeline_real.py` | changed (gated) | 4 | A tampered weights checksum stops the real pipeline; **closeout:** the encoder loads the file of the pinned commit, whose checksum and model identifier are those of the gallery record |

Scripts (not collected by pytest): `tests/burst_probe.py` (memory under bursts, run by `test_admission.py`), `tests/service_load.py` (load test of a running `serve`, calibration photographs only).

## 15. Research consistency

| Check | Result |
|---|---|
| The 451 stored calibration (388) and validation (63) photographs through the upload decoders of Milestone 10 and of this tree | 451 identical pixel for pixel; the largest is 2916 px, below every reduction |
| Blank white frames among them (the mark of the 16-bit defect at collection) | 0 |
| Encoder embeddings of 24 calibration photographs, Milestone 10 encoder against the encoder that loads the resolved (and, at the closeout, pinned) file | bit for bit identical |
| Gated real-model tests (`EYE_OF_RA_RUN_MODEL_TESTS=1`, `HF_HUB_OFFLINE=1`; calibration and validation data only) | 38 passed in 290 s on the final code (an earlier run, before the review fixes, took 127 s; the difference was not investigated) in `tests/integration/test_demo_real.py`, `test_pipeline_real.py`, `test_encoder_real.py`, `test_gate3_cli.py` and `tests/unit/test_settings.py`. The 11 tests the gate enables all ran and passed, including the pinned-revision test and the tampered-checksum test. Calibration and validation data only (the Gate 3 smoke rehearsal reads the validation split) |
| The demonstration's pinned calibration photographs over HTTP, as JPEG, PNG and lossless WebP (2026-11-13) | the four landmarks identified with the same scores as before the changes (Sphinx 0.979318, Hatshepsut 0.93952, Abu Simbel 0.954504, Qaitbay 0.899506), in each format; two lookalikes and one unrelated photograph `unknown` with the answer abstained; citations resolve and quotations are verbatim |
| Thresholds, model, gallery, calibration, corpus | unchanged; `evaluation-inputs --check` SAME, `gate3-report --check` CURRENT |

No preprocessing or threshold was tuned; the frozen test split and the holdout were not read; `gate3-evaluate` was not run.

## 16. Independent reviews

**First review (2026-11-13).** A fresh independent reviewer (an agent with no part in the implementation; read-only, synthetic inputs, a real uvicorn server on its own port) reviewed the working tree, the weights check included. It found **no Critical and no High issue**. It confirmed: no admission bypass by path, method or chunked body (`POST /v1/identify/`, `//v1/identify`, `/V1/IDENTIFY`, `HEAD`, absolute-form: 404 or 405 without admission; a 1 MB body without length 413; counters at zero); the body deadline (408 at 1.01 s for 1.0 s); cancellation while waiting and while working (`CancelledError` propagated, ticket returned at once, slot when the thread ended, no logged exception); memory under two waves of 40 concurrent 12 MP WebP, 24 MP JPEG and 24 MP PNG uploads through uvicorn (6 × 200 and 34 × 503 each, peak 488 MiB from 81 MiB, no growth between waves); multipart parsing of 19 MiB parts in at most 0.17 s; the 16-bit refusal by both decoders; that every manifest record of every split is a JPEG, so the pixel-mode check cannot change a stored decode; every limit refused when raised from the environment; no removal or change of meaning in the contract.

| # | Severity | Finding | Disposition |
|---|---|---|---|
| 1 | Medium | uvicorn counts every open connection against the new cap of 64 and closes an idle one only after a first response: 64 idle or half-sent connections shut the service out (503) for as long as they stayed open | **Fixed**: `interfaces/http_protocol.py` closes a connection that does not complete the headers of its next request within 10 s; the cap is 256; `test_http_protocol.py` on a real server (idle, half-sent, kept-alive) |
| 2 | Low | The request log line wrote the method the client sent, any token up to 16 KiB | **Fixed**: standard methods only, else `other`; test |
| 3 | Low | The weights check hashed a file looked up again, not the one timm loaded, and no default test covered its wiring | **Fixed**: the encoder resolves the file once, builds the model from it and hashes it (embeddings bit-identical on 24 calibration photographs); the model identifier is checked too; a gated test with a tampered checksum |
| 4 | Low | `max_question_chars` and `encoder_image_size` had no ceiling | **Fixed**: 500 and 518; tests |
| 5 | Low | `same-site` uploads (another port of this machine) passed the cross-site guard | **Fixed**: only `same-origin`, `none` or no mark; test |

Not checked by that reviewer: Linux and IPv6 binding, the real model under load (measured in §13 instead), MPO and animated WebP frames, shutdown with threads still running, starvation of uploads by a flood of the synchronous GET routes, a real browser's `Sec-Fetch-Site`.

**Closeout review (2026-11-14).** A second fresh reviewer (an agent with no part in the implementation; read-only, synthetic service, uvicorn on ephemeral loopback ports, no network, no model tests, no test or holdout data) reviewed the closeout: the metrics and their wiring, the pinned revision, the shutdown test and the documentation. **Verdict: 0 Critical, 0 High, 2 Medium, 5 Low.** It ran the six closeout test files (92 passed), the related API modules (111 passed) and the shutdown test eight times (8 of 8 passed), and confirmed:
- every metrics key is a service value: constant error codes, outcomes from constants or the `ImageProblem` enum, 300 hostile paths, methods, queries, cookies and file names adding no key and appearing nowhere;
- `record_stage` cannot raise for the stages the code uses, so it cannot mask an outcome;
- the lock covers both the worker thread of the metrics route and the event loop;
- durations are recorded on success only;
- `/v1/metrics` answers 404 to `::ffff:127.0.0.1`, `127.0.0.2`, `localhost` and a request without a client, with a body identical to any `not_found`;
- `encoder_revision` refuses `main`, short or uppercase hashes, surrounding spaces, a trailing newline, 41 characters, `refs/pr/1` and Unicode digits;
- timm loads the resolved `.safetensors` file through `safetensors`;
- no test was weakened.

A local client can make itself look remote through `X-Forwarded-For` (uvicorn trusts the loopback proxy by default), which only earns it a 404 and gives it nothing.

| # | Severity | Finding | Disposition |
|---|---|---|---|
| 1 | Medium | A request refused before routing (503 `overloaded` at admission, a 413 from the declared length, the host guard's 400 and 403) was counted, and logged, under route `-`, which the contract defined as "no route matched", so overloads looked like requests to unknown paths; no metrics test covered overload | **Fixed**: `api_errors.declared_route` names such a request by the declared template, without parameters, that its path equals exactly (a closed set), else `-`; the contract text says so (regenerated, still 1.1.0); tests: overload and host-guard refusals count under `/v1/identify`, and the helper on four paths |
| 2 | Medium | Only the service passed the pinned revision: `build-gallery`, `calibrate`, `evaluate-slice` and `embed` built the encoder from the Hub's `main`, so a fresh or moved cache would make `build-gallery` record other bytes; the settings docstring overclaimed | **Fixed**: the four commands load the pinned commit (`embed` only for the configured encoder); a test requires every construction of the encoder to name a revision; docstring and D-038 corrected. None of the commands was rerun |
| 3 | Low | The shutdown test relied on a 0.4 s sleep and did not prove the upload was being processed when the server was told to stop | **Fixed**: it waits for an event set inside the recognition and asserts one admitted upload and one slot taken before stopping; five more runs passed |
| 4 | Low | The web server's own answers (503 beyond the connection limit, the 500 after the graceful timeout) carry no contract headers and are not counted; README claimed every response carries the headers; status `0` was undocumented | **Documented** (README, ARCHITECTURE, D-038, the contract and §8); not changed: these answers come from uvicorn before or after the application |
| 5 | Low | `encoder_revision` is not tied to `encoder_model`: another model with the default commit cannot load | **Documented** (settings docstring, D-038, §10); fails closed |
| 6 | Low | No metrics test covered overload, `failed`, `cancelled` or the 408 | **Fixed in part**: tests for overload and model failure (`failed`, no duration, no planted text); `cancelled` and the 408 were checked by the reviewer's probes, not by a metrics test (the admission tests cover both paths) |
| 7 | Low | Documentation that was stale or imprecise: "ten buckets" (there are eleven), "`-`: no route matched", the ARCHITECTURE middleware count and its code list, the stale status and report lines on the revision and the metrics | **Fixed** in DECISIONS.md, ARCHITECTURE.md, README.md, IMPLEMENTATION_STATUS.md and this report |

Not checked by that reviewer: the gated real-model tests, the embeddings and the benchmark figures, upstream verification (no network), a real signal, the log redirection, Linux, the container, and the full suite, `lint-imports` and `pip-audit` (run in §19 instead). Its first two test runs may have refreshed git-ignored `__pycache__` files; no tracked file was changed by it.

## 17. Remaining risks and operational notes

- **Not for a network.** No authentication and no per-client rate limit (D-Q34); `serve` refuses non-loopback addresses. The loopback and host checks are not authentication: every local program and user can call the service. A reverse proxy must not be used to expose it until D-Q34 is settled.
- **Global limits only.** One local client can take every processing and waiting slot; others are refused with `Retry-After` until it stops.
- **No container** (BLOCKED, NOT VERIFIED; D-Q7, D-Q34, an authorised download, a package-index decision; NFR-10 open).
- **Model revision pinned, upstream unverified** (D-Q36): the checksum guards the local file, not the publication.
- **NFR-3 not met** at two processing slots on this machine.
- **The waiting uploads hold their bodies** (≤ 6 × 20 MiB inside the service); a client that sends many 20 MiB bodies costs the bandwidth to receive them up to the admission refusal, which comes before the body is read.
- **Headers and slow connections**: h11's 16 KiB header limit, 256 connections, a 10 s deadline for request headers and 5 s keep-alive. A local process that keeps opening connections faster than they time out can still fill the cap for a while; only a local process can reach the service.
- **Logging blocks if standard error is not read**: run `serve` with standard error to a file or a journal (§7). The service does not rotate the file.
- **Metrics reset with the process** and are a snapshot, not a history; no alerting exists. The web server's own 503 and 500 answers carry no contract headers and are not counted as such (§8).
- **Windows and Linux.** Timings, memory figures and the log redirection are from Windows; CI on Linux checks the functional bounds and the redaction of both path styles.

## 18. Acceptance matrix

Each requirement of Milestone 11 is in exactly one category. A control that is related to a requirement does not make that requirement pass. "Tests" names the default suite unless marked gated.

**A. Implemented and tested**

| Requirement | Source | Implementation | Tests | Evidence |
|---|---|---|---|---|
| Input validation (content sniffing, size, dimensions, decompression bombs) | §8 deliverable; NFR-6 item 1 | §5, §9 | decoding, upload, memory, admission and hardening tests | §13 hostile uploads |
| Structured logging: one JSON object per line, one line per request, no client data | §8 deliverable; NFR-5; NFR-7 in part | §7 | `test_log_privacy.py`, `test_service_logging.py`, `test_admission.py` | the real service's log file (§7) |
| Metrics: requests by route and status, processing outcomes, overload rejections, current load, duration summaries, failures by safe category; privacy-safe, bounded, no dependency | §8 deliverable; closeout brief §3; NFR-7 in part | §8 | `test_metrics.py`, `test_openapi_contract.py` | the real service's `/v1/metrics` (§8) |
| Load test | §8 deliverable | `tests/service_load.py`, `tests/burst_probe.py` | burst test in the default suite | §13 |
| Bounded admission, 503 `overloaded` with `Retry-After`, deadlines | first brief | §4 | `test_admission.py` | §13 |
| 16-bit greyscale refused, not converted | first brief | §5 | decoder and API tests | §15 |
| One settings contract and a complete `/v1/limits` | first brief | §9 | settings, CLI, service and contract tests | — |
| Cancellation, task lifecycle, graceful shutdown with a request in progress | first brief; closeout brief §6 | §6 | `test_admission.py`, `test_upload_memory.py`, `test_http_protocol.py` | §13 cancellation |
| Failure injection | first brief | — | `test_admission.py`, `test_api_hardening.py`, `test_serve_command.py`, `test_service_logging.py` | — |
| Loopback-only serving with host and origin checks | closeout brief §4 | §9 | `test_serve_command.py`, `test_api_middlewares.py` | — |
| Secrets only through the environment | NFR-6 item 3 | §12 | `test_security_checklist.py` | — |
| Untrusted retrieved text; structured-output validation | NFR-6 items 4 and 5 | Milestones 6, 8, 10 | as listed in §12 | — |
| Safetensors weights checked against the recorded checksum and model identifier | NFR-6 item 6 in part | §10 | `test_security_checklist.py`; gated `test_pipeline_real.py` | §15 |
| Dependency vulnerability scanning in CI | NFR-6 item 7 | `.github/workflows/ci.yml` | pip-audit | §19 |
| Independent review | first and closeout briefs | §16 | — | §16 |

**B. Partially implemented**

| Requirement | What exists | What is missing |
|---|---|---|
| Rate limits (§8 deliverable) | Global admission (2 processing, 4 waiting), connection cap 256, header deadline | Any per-client limit (D-Q34) |
| Pinned model revision (NFR-6 item 6) | Commit `4610ca14…` pinned in settings and used by the service and the research commands; local bytes checked | Upstream verification of that commit's file (D-Q36) |
| Observability (NFR-7) | JSON log with request id, decision and abstain reason, duration; metrics endpoint with stage durations | Stage timings and top-k scores in the log (left out by design: the log is not a record of what a photograph showed); generator token usage (no generator exists, D-030); tracing (optional) |
| Operational logging | Synchronous, bounded (no buffer, no queue), privacy-safe; operator guidance checked on Windows | The blocking when standard error is unread is documented, not removed; no rotation; the POSIX and journal forms were not run |

**C. Not implemented**

| Requirement | Why |
|---|---|
| Authentication (§8 deliverable; NFR-6 item 2) | The owner asked for no speculative authentication; the service serves this machine only. The loopback and host checks are not authentication |
| Per-client rate limits | On the loopback interface every client has the same address; a per-client limit needs an identity (D-Q34) |
| NFR-3 throughput (provisional) | Measured and **not met**: five clients raise p95 above twice the single-client p95 (§13); not addressed by this milestone |

**D. Blocked by an unresolved decision**

| Requirement | Blocking decision |
|---|---|
| Serving beyond this machine, with authentication and per-client limits | D-Q34 and D-Q7; remote serving stays disabled until then |
| Container (§8 deliverable; NFR-10) | D-Q7 (target), D-Q34 (a published port), an authorised download of a base image and Linux wheels, and a decision on the CPU-only package index (§11). BLOCKED, NOT VERIFIED |
| AC-15 assessment | D-Q35 (reference hardware). Met on this machine (§13) |
| Upstream verification of the model revision | D-Q36 (network access for one metadata request) |
| AC-18 | Follows D-Q34 and D-Q36. **NOT MET** |

**E. Deferred to Milestone 12, with justification**

| Item | Justification |
|---|---|
| Container build and image | PROJECT_SPEC §8 row 12 is release, reproducibility and portability; the build needs the downloads and decisions of D |
| Deployment guide | A row 12 deliverable; there is no deployment target (D-Q7) |
| AC-16 clean-clone reproduction of the Milestone 9 report | A row 12 acceptance check; it must not rerun the test split (D-033) |
| Upstream verification of the weights | Before release, once authorised (D-Q36) |
| The delegated human validations | After Milestone 12 (D-032); AC-10, AC-11, AC-12 and AC-14 stay DELEGATED / PENDING |

**Outcome.** Every Milestone 11 requirement that does not wait on a decision is implemented and tested. **AC-15: PENDING** (met on this machine). **AC-18: NOT MET.** Engineering acceptance is separate from research acceptance: none of the above moves a research status, and test coverage is not evidence of acceptance.

## 19. Quality checks

| Command | Result |
|---|---|
| `python -m ruff check .` | `All checks passed!` |
| `python -m ruff format --check .` | all files formatted |
| `python -m mypy` | `Success: no issues found` |
| `lint-imports` | 4 contracts kept, 0 broken |
| `python -m pytest --cov=eye_of_ra` | `932 passed, 11 skipped`, 256 s; total coverage **90.02 %** (required 80 %); the 15 Node.js page tests ran; the 11 skipped are the gated real-model tests |
| `EYE_OF_RA_RUN_MODEL_TESTS=1 HF_HUB_OFFLINE=1 python -m pytest` on the five files that read the gate | 38 passed in 290 s on the final code (an earlier run, before the review fixes, took 127 s; the difference was not investigated) in `tests/integration/test_demo_real.py`, `test_pipeline_real.py`, `test_encoder_real.py`, `test_gate3_cli.py` and `tests/unit/test_settings.py`. The 11 tests the gate enables all ran and passed, including the pinned-revision test and the tampered-checksum test. Calibration and validation data only (the Gate 3 smoke rehearsal reads the validation split) |
| `python -m pip_audit` | `No known vulnerabilities found` (the project itself is not on PyPI and is skipped) |
| `eye-of-ra validate-registry`; `validate-manifest` (slice-0.2.0, slice-0.1.0); `check-corpus` | `RESULT: OK` each |
| `eye-of-ra gate3-report --check`; `--check-manifest reports/milestone_09_reproducibility.json` | `RESULT: CURRENT` each |
| `eye-of-ra evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` | `SAME: inputs 0c9a774c…` |
| `eye-of-ra answer-audit-package --check` | `CURRENT` (`6f3f3976bda8`; the answer layer did not change); audit DELEGATED / PENDING |
| `eye-of-ra openapi --check` | `CURRENT: contracts/openapi-v1.json matches the application (9 paths)` (contract 1.1.0) |
| `eye-of-ra source-snapshot --check reports/milestone_11_source_snapshot.json` | `SAME: source 1c3a5b9d…` |
| `uv lock --check` | the lock file is unchanged (no dependency added) |

The commands ran on the final tree with the project's virtual environment (`.venv/Scripts/python.exe -m …`); CI runs them through `uv run`. Not pushed, so no CI run exists for this tree.

## 20. Provenance

- `base_commit`: `6efd389681df6aa28acbdf0ba70dc5b46098cd9c`. The code that produced this report is not that commit: it is the working tree identified by `reports/milestone_11_source_snapshot.json` (`eye-of-ra source-snapshot`): fingerprint ``1c3a5b9d91606433d77d939cd99e9d2af4d4e9a4988f29aee0066a28408f97c1`` over 194 files, written at the closeout. Run `eye-of-ra source-snapshot --check reports/milestone_11_source_snapshot.json` on the commit that finally holds the work.
- Data: the evaluation inputs of Milestone 9 (`0c9a774c…`), unchanged (`evaluation-inputs --check` SAME). The two fingerprints are separate records.
- Model: identified by the recorded checksum `04d27f34…` and the pinned commit `4610ca14…` (§10), not hashed again for this record.
- Benchmark inputs: synthetic files made by the probes; calibration photographs listed by `tests/service_load.py`; the old code from `git archive 6efd389`.

## 21. Milestone 12 dependencies (not started)

- **D-Q7** (deployment target) and **D-Q34** (authentication and per-client limits) before any deployment beyond this machine; remote serving stays disabled until then.
- **D-Q35** (reference hardware) to assess AC-15.
- **D-Q36** (upstream verification of the pinned weights), with network access for one metadata request.
- **The container**: an authorised download of a base image and Linux CPU wheels, and a decision on the package index; then a build and a test of the image.
- **AC-16**: the clean-clone reproduction of the Milestone 9 report, which must not rerun the test split (D-033).
- **CI of this tree**: after the owner authorises the commit and push.
- **The delegated human validations** after Milestone 12 (D-032): AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING, the label audit (D-Q19) and the independent question set (D-Q23).
- Open owner decisions this milestone did not answer: D-Q4, D-Q14, D-Q20, D-Q30, D-Q31, D-Q33.
