# Blitz: Eye of Ra — Operator runbook

How to set up, run, check, stop, recover and roll back the research demonstration on one machine. The
service is for **this machine only**: it listens on the loopback interface, has no authentication and no
per-client limit, and must not be exposed to a network (D-038; remote serving waits for D-Q34 and D-Q7).
Nothing here deploys anything.

Commands marked **[tested]** were run on Windows 11 with Windows PowerShell 5.1 and uv 0.12.3 at
Milestone 12 (reports/milestone_12_reproducibility_handover.md §4). Commands marked **[not run]** are given
for Linux or macOS and were not executed. Run every command from the repository root.

## 1. Requirements

| Need | Value |
|---|---|
| Operating system | Windows 11 (development and every timing); Linux in CI (checks and tests only, no model) |
| Python | 3.13 (`.python-version`; `pyproject.toml` allows ≥ 3.12); uv installs it if it is missing |
| Package manager | [uv](https://docs.astral.sh/uv/); `uv.lock` pins every dependency |
| Disk | 0.74 GB for the environment (`.venv` on Windows); 0.3 GB for the 683 images of the development splits (measured in the Milestone 12 clean clone) |
| Memory | about 0.55 GB measured for the running service at rest and under the load test; the admission bounds what uploads add to about 0.8 GB at the image limits (D-037, D-038) |
| Network | none after setup: `HF_HUB_OFFLINE=1` keeps the model cache offline, `UV_OFFLINE=1` the package cache |

## 2. Initial checkout and environment

```powershell
git clone https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git        # [tested, from Git Bash]
cd Blitz-Eye-Of-Ra
uv sync --locked                                                 # downloads the locked packages
$env:UV_OFFLINE = "1"; uv sync --locked                          # [tested] offline, from uv's local cache
uv lock --check                                                  # [tested] the lock file matches pyproject.toml
```

`uv sync --locked` refuses to change the lock file. **Stop the service before `uv sync` or `uv run`:**
Windows does not let uv replace `eye-of-ra.exe` while it runs (tested: `failed to remove file …
eye-of-ra.exe … (os error 32)` with the service running, success once it was stopped). While it runs, call
`.venv\Scripts\eye-of-ra` or `.venv\Scripts\python.exe -m <tool>` directly.

## 3. Checks that need nothing but the repository

These are the commands of CI (`.github/workflows/ci.yml`) plus the data and provenance checks. All
**[tested]** in a fresh clone (§4 of the report), there through the environment's own executables
(`.venv\Scripts\…`), which is what `uv run` calls: every one passes except the two noted below.

```powershell
uv run ruff check .; uv run ruff format --check .; uv run mypy; uv run lint-imports
uv run eye-of-ra validate-registry
uv run eye-of-ra validate-manifest data/manifests/slice-0.2.0/manifest.jsonl
uv run eye-of-ra check-corpus
uv run eye-of-ra gate3-report --update              # writes the five report figures (git-ignored)
uv run eye-of-ra gate3-report --check
uv run eye-of-ra gate3-report --check-manifest reports/milestone_09_reproducibility.json
uv run eye-of-ra openapi --check
uv run eye-of-ra source-snapshot --check reports/milestone_12_source_snapshot.json
uv run eye-of-ra release-manifest --check reports/milestone_12_release_manifest.json
uv run pytest                                       # the real-model tests are skipped
uv run pip-audit
```

Without the assets of §4, `evaluation-inputs --check` reports the build artifacts as missing and
`answer-audit-package --check` stops with "missing slice artifacts"; both pass once the assets are there.
The two Milestone 12 records (`source-snapshot --check reports/milestone_12_…` and `release-manifest --check`)
hold at the commit that holds Milestone 12 and in a clean checkout of it (tested in the clean clone with the
Milestone 12 tree applied); after any later change to the code they report DIFFERENT by design. They identify
a release; they are not health checks of a later version.

## 4. Assets that are not in git

The repository holds code, manifests, the text corpus and reports (D-008). These must be given to a new
machine by its operator:

| Asset | Where it goes | How to obtain | How to verify |
|---|---|---|---|
| Slice images of the gallery, calibration and validation splits | `data\store\<characters 5–6 of the id>\<image id>.jpg` | Copy from a machine that has them **[tested]**. No command rebuilds the store of a frozen dataset version: `collect-slice` refuses an existing manifest, and `--append` adds new records to it | `eye-of-ra release-manifest`: `machine.images` counts the files present and those whose SHA-256 equals their manifest record (`verified`) **[tested]** |
| Encoder weights | Hugging Face cache, `models--timm--vit_small_patch14_dinov2.lvd142m\snapshots\4610ca14…\model.safetensors` | Copy the cache folder. With authorised network access, one `eye-of-ra ask` on a development photograph downloads the pinned commit and refuses bytes other than the recorded ones. **Never** let `build-gallery` fetch them: it records whatever weights it loaded and overwrites the gallery | `eye-of-ra model-provenance` **[tested]** |
| Gallery index and calibration | `artifacts\slice-0.2.0\gallery\`, `artifacts\slice-0.2.0\calibration.json` | Copy; or rebuild, once `model-provenance` reports MATCH and every gallery and calibration image is present: `eye-of-ra build-gallery` then `eye-of-ra calibrate --recognizer nearest_neighbour --rule similarity_and_margin --frr-target 0.05` **[tested]** (they read the gallery and calibration images only) | A copy: `eye-of-ra evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` **[tested]**. A rebuild: `gallery_build.json` names the recorded weights checksum and has an empty `missing_files`, and `release-manifest` reports `machine.artifacts.calibration_matches_preregistration: true` (a rebuilt calibration records a new time, so its bytes differ from the record) **[tested]** |
| Embedding cache | `artifacts\slice-0.2.0\embeddings\` | **Copy only.** Rebuilding it (`eye-of-ra embed-splits`) encodes every split, the frozen test split and the holdout included, which the test-access protocol does not permit | `eye-of-ra evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` |

Never copy images of the `test` or `holdout` split onto a development machine that does not already hold
them, and never point a command at them: the test split was read once at Gate 3 and the holdout is reserved
(D-033).

**Model provenance.** `eye-of-ra model-provenance` checks the local weights file of the pinned commit against
the checksum recorded with the evaluation inputs, and prints what the cache's metadata shows. It is
offline. `eye-of-ra model-provenance --online` makes one metadata request to the Hugging Face Hub (no
download) and is the procedure that would close D-Q36; run it only when the owner has authorised that
network access. Until then the upstream origin of the weights is **NOT VERIFIED**.

## 5. Configuration

Settings come from `EYE_OF_RA_*` environment variables or a git-ignored `.env` (`.env.example` lists them).
An unknown `EYE_OF_RA_*` variable, a value out of range or a limit raised above its ceiling stops every
command with `error: invalid configuration: <setting>: <problem>` and exit code 2, before anything loads.
The production values are those the Gate 3 run froze (`reports/milestone_09_preregistration.json`);
`eye-of-ra release-manifest` reports whether the defaults still equal them (`settings_defaults_match`).
Do not change `EYE_OF_RA_ENCODER_MODEL` or `EYE_OF_RA_ENCODER_REVISION`: the gallery, the calibration and
every evaluation belong to that model and commit.

**Deployment profile (tourism product T7).** `EYE_OF_RA_ENVIRONMENT` is `development` by default.
- **`staging` and `production`** apply the production rules (DEPLOYMENT.md §1): no development identity or
  secret, no `DEBUG`, `HF_HUB_OFFLINE=1`, and in production one `EYE_OF_RA_PUBLIC_HOST`. Every command refuses a
  configuration that breaks them (exit 2, every problem named, no value shown).
- **Before a start:** `uv run eye-of-ra check-config` states what is in effect without a secret or a path.

## 6. Command line

```powershell
$env:HF_HUB_OFFLINE = "1"
.venv\Scripts\eye-of-ra ask data\store\a6\img_a6513b56e4ad8f18.jpg --question "When was it built?"   # [tested]
.venv\Scripts\eye-of-ra --help
```

`ask` uses a calibration-split photograph here; use calibration or validation photographs, or your own,
never test or holdout images.

**Partner portal (tourism product T5, development only, D-044).** Off by default. To try it on this
machine with synthetic data, set `EYE_OF_RA_PORTAL_IDENTITY=fake`, a random `EYE_OF_RA_PORTAL_DEV_SECRET`
(at least 32 bytes; never a real credential) and `EYE_OF_RA_PORTAL_STORE_PATH` outside the repository, then:

```powershell
.venv\Scripts\eye-of-ra portal-init                                   # creates the store; an existing one is only checked
.venv\Scripts\eye-of-ra portal-seed-synthetic                         # an operator and two fictional organisations (empty store only)
.venv\Scripts\eye-of-ra portal-add-user --name "Synthetic guide"      # a development user, no credential
.venv\Scripts\eye-of-ra portal-dev-token --user usr_... --minutes 30  # a token for /portal (pasted, kept in memory)
.venv\Scripts\eye-of-ra portal-user-status --user usr_... --status suspended   # voids every earlier token
```

Then `serve` and open `http://127.0.0.1:8000/portal`. Only the platform operator adds a user to an
organisation (on the page or `PUT /v1/portal/operator/organisations/{tenant_id}/members/{user_id}`). A
missing or damaged store makes the portal answer 503 and is never created by the service; the tourist page
is unaffected. Delete the store file to start again. Nothing here is production authentication.

**Guest guides (tourism product T6, development only, D-045).** With the portal on: an editor writes an itinerary and a link, an administrator approves the link's guide on the page ("Approve for guests on this computer"), and the guide opens at the address the page shows, `http://127.0.0.1:8000/guide?x=<code>`, on this computer only (a phone that scans the QR code reaches itself, not this service). `portal-init` upgrades a T5 store to schema version 2. Synthetic figures for an approved guide:

```powershell
.venv\Scripts\eye-of-ra portal-seed-guest-counts --tenant org_... --link lnk_... --days 14   # ended days only, origin synthetic
```

Reports show days that have ended, never a figure below 10. `EYE_OF_RA_GUEST_RETENTION_DAYS` (2 to 366, default 90, provisional until D-Q45) sets how long figures are kept; expired ones are deleted when the service starts, every hour while it runs (whatever requests arrive), and whenever figures are counted or read (T6 final review F3). The file of a stopped service, or of one running with the portal off (which does not open the store), keeps expired figures until a service with the portal on starts; delete the development store to remove them sooner. Nothing is published.

## 7. Starting, checking and stopping the service

**Start** (Windows) **[tested]**: standard error must go to a file that is read or kept (§9).

```powershell
$env:HF_HUB_OFFLINE = "1"
cmd /c ".venv\Scripts\eye-of-ra serve 2>> artifacts\serve-log.jsonl"
```

Linux or macOS **[not run]**: `HF_HUB_OFFLINE=1 .venv/bin/eye-of-ra serve 2>> artifacts/serve-log.jsonl`.

`serve` loads the encoder, verifies its checksum, loads the gallery and the corpus, then prints the address
(`http://127.0.0.1:8000/`). It refuses any `--host` but 127.0.0.1, localhost and ::1. Start-up took 7 to
14 s on this machine.

**Check** (a second PowerShell window) **[tested]**:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/v1/health                 # status: ok
Invoke-RestMethod http://127.0.0.1:8000/v1/version | ConvertTo-Json -Depth 4
Invoke-RestMethod http://127.0.0.1:8000/v1/limits
curl.exe -s -F "image=@data/store/a6/img_a6513b56e4ad8f18.jpg" http://127.0.0.1:8000/v1/identify
curl.exe -s -F "image=@data/store/a6/img_a6513b56e4ad8f18.jpg" -F "question=Who built it?" http://127.0.0.1:8000/v1/ask
Invoke-RestMethod http://127.0.0.1:8000/v1/metrics | ConvertTo-Json -Depth 5
```

The page is at `http://127.0.0.1:8000/`.

**Stop.** Press Ctrl+C once in the window that runs `serve`: it stops accepting connections and lets
requests in progress finish for up to 30 s (tested by `tests/integration/test_http_protocol.py`; the signal
itself was not sent by a test). A second Ctrl+C stops at once. From another window, `Stop-Process` on the
process that listens on port 8000 is a **forced** stop: requests in progress are lost (nothing is persisted,
so nothing is corrupted).

```powershell
$listener = Get-NetTCPConnection -State Listen -LocalPort 8000                   # [tested]
Stop-Process -Id $listener.OwningProcess                                         # [tested] forced stop
```

## 8. Uploads, limits and load

`GET /v1/limits` states the limits the running service applies. Defaults: 20 MiB and 24 megapixels per
upload (WebP 12), JPEG, PNG and WebP only (decided from the bytes), 16-bit greyscale refused, questions of at
most 500 characters. At most two uploads are processed at a time and four wait; one more is refused at once
with 503 `overloaded` and `Retry-After: 5`, before its body is read. A body must arrive within 30 s (408), a
wait ends after 30 s (503) and processing after 60 s (503 `processing_timeout`). Settings may lower these,
never raise them. These limits are global, not per client.

On this machine (reports/milestone_11_security_reliability.md §13): recognition p95 0.34 s and full answer
p95 0.64 s with one client; 0.95 s and 1.13 s with five. 48 simultaneous 15 MB uploads raise memory by about
190 MB: six are answered and 42 are told to retry.

## 9. Logs

Every line on standard error is one JSON object: time, level, logger, message and, where they apply,
`request_id`, `method`, `route` (the declared route, `-` for a path the service does not declare), `status`,
`code`, `decision`, `duration_ms`, `cause`. No client address, header, query, file name, question or image
data is ever written. Every request leaves one line on the logger `eye_of_ra.requests`; an error response
carries the same `request_id` in its body and in `X-Request-ID`, which is how a client's report is found in
the log.

```powershell
Get-Content artifacts\serve-log.jsonl -Tail 20                                               # [tested]
Get-Content artifacts\serve-log.jsonl | ConvertFrom-Json | Where-Object { $_.status -ge 500 }  # [tested]
```

The log is written synchronously, with no buffer and no queue: if standard error is a pipe nobody reads, the
service stops when the pipe fills. Do not use PowerShell 5.1's `2>` (it wraps each line) or `uv run` (it adds
its own lines) for the log file. The service never rotates or deletes the file: rotate it while the service
is stopped. The file holds no client data, but it does hold the time, route and outcome of every request.

## 10. Metrics

`GET /v1/metrics` answers a client on this machine only (any other gets 404). Counters since the process
started: `requests` by declared route and status (a refusal before routing, such as `overloaded`, counts
under its route; status `0` is a request that got no response); `errors` by code; `processing` outcomes per
stage (`decode`, `recognise`: `succeeded`, `refused:<kind>`, `failed`, `cancelled`, `processing_timeout`);
`durations` of successful computations (count, sum, maximum, buckets up to 60 s); and `load` now (uploads
admitted, slots processing, the bounds). What to watch: rising `503` under `/v1/identify` or `/v1/ask`
(clients are being told to retry), any `failed` (a fault: find its `request_id` in the log), `processing`
staying above zero with no traffic (a computation that does not end). The web server's own 503 beyond 256
connections is not counted. Counters reset when the service restarts.

## 11. Troubleshooting start-up

| What `serve` prints | Cause | What to do |
|---|---|---|
| `error: invalid configuration: <setting>: …` (exit 2) | A setting is unknown, out of range or above its ceiling | Correct or remove the variable (§5) |
| `The demonstration listens on this machine only …` | `--host` is not a loopback name | Use 127.0.0.1, localhost or ::1; remote serving is not approved |
| `The recognition pipeline cannot be started (…): missing slice artifacts …` | Gallery or calibration absent | Provide or rebuild them (§4) |
| `… LocalEntryNotFoundError` or a message about the cache | Weights of the pinned commit are not in the cache and the machine is offline | Copy the cache folder (§4); do not change the revision |
| `… the encoder weights do not match the checksum recorded when the gallery was built` | The weights file differs from the one the gallery was built with | §12 |
| `… the gallery was built with encoder …` or `… no checksum of the encoder weights is recorded …` | The gallery belongs to another model or input size, or has no build record | Use the matching gallery, or rebuild gallery and calibration with the pinned model |
| No address printed, port error | Port 8000 is in use | `Get-NetTCPConnection -State Listen -LocalPort 8000`; stop that process or use `--port` |
| The service stops answering after a while | Standard error is a pipe nobody reads | Restart with the log sent to a file (§7) |

## 12. A checksum mismatch

The service refuses to start when the weights it loaded do not have the SHA-256 recorded with the gallery.
**Do not** edit `gallery_build.json`, rebuild the gallery to fit the new file, or change the revision: every
threshold and every reported number belongs to the recorded weights.

1. `eye-of-ra model-provenance`: it prints the local SHA-256 of the file filed under the pinned commit and
   whether it equals the recorded checksum (it cannot tell where the file came from: D-Q36).
2. Replace the cache folder of the model with a copy from a machine where `model-provenance` reports MATCH,
   or, with authorised network access, delete the snapshot folder and run `eye-of-ra ask` on a development
   photograph: it downloads the pinned commit again and refuses bytes other than the recorded ones.
3. Run `model-provenance` again, then `serve`. Record the incident.

## 13. Restoring the service after a failure

- **Readiness.** `curl.exe -s http://127.0.0.1:8000/v1/ready` from this machine: `ready`, or 503 `not_ready`
  naming the part (`pipeline`, `portal`). The reason is in the log.
- **Measured on the development machine (T7):** a restart after a forced stop was ready in 6.9 s, and the
  partner store passed `portal-verify` after the forced stop.

1. Stop it (§7). Nothing is persisted per request, so there is no state to repair.
2. Check the code and data: `git status` (no unexpected change), `eye-of-ra source-snapshot --check
   reports/milestone_12_source_snapshot.json`, `eye-of-ra evaluation-inputs --check
   reports/milestone_09_evaluation_inputs.json`, `eye-of-ra model-provenance`.
3. Restore any asset that fails its check from a known-good copy (§4).
4. Start it (§7), check `/v1/health`, one `/v1/identify` and `/v1/metrics`.

### 13a. The partner store: backup, restore, checks (T7)

Development data only (the portal is off in production). The commands need only
`EYE_OF_RA_PORTAL_STORE_PATH`.

```powershell
uv run eye-of-ra portal-verify                              # integrity, foreign keys, exact schema, audit numbering
uv run eye-of-ra portal-backup --out $env:USERPROFILE\eye-of-ra-backups\portal-2026-11-18.sqlite3   # verified
uv run eye-of-ra portal-verify --file $env:USERPROFILE\eye-of-ra-backups\portal-2026-11-18.sqlite3
```

**Backups:**
- A backup is SQLite's consistent snapshot, taken safely while the service runs.
- It never overwrites a file, is kept outside the repository (or under `data\store` or `artifacts`), and is
  **not encrypted**: keep it where only the operator can read it. On Windows it takes its folder's access
  list (`D:\` or `E:\` grant every authenticated user access on the development machine).
- Write down the `sha256` the command prints, apart from the backup (not in its folder): `portal-restore`
  requires it as `--sha256`, since a manifest can be rewritten together with the file (T7 final review
  A-F1). Without it, there is no restore.
- A `<name>.partial` or `<name>.manifest.json.partial` left by an interrupted backup, or a
  `<name>.restoring` left by an interrupted restore, is never to be used: delete it. The
  next attempt names it and refuses to run until it is gone. A backup left without its manifest by an
  interruption is refused by a restore: delete it and take the backup again.
- `portal-verify --file` opens a backup with SQLite, which reads a `-wal` or `-journal` beside it (final
  recheck FR-D1): keep nothing beside a backup. A restore reads only the backup's bytes and checks them
  against the hash kept apart, so it is the restore's check that counts.
- It keeps guest figures past their own retention until the backup itself is deleted (backup retention is a
  D-Q45 decision).

**Restore:**
1. Stop the service.
2. Move the damaged store aside, with any `-wal` and `-shm` beside it (a restore refuses a target with
   side files); never delete it before the restore is checked.
3. Point `EYE_OF_RA_PORTAL_STORE_PATH` at a path that does not exist, and run
   `uv run eye-of-ra portal-restore --from <backup> --sha256 <the hash written down>`. It checks a copy
   of the backup and ends every session. Every development token issued before is void (certain against
   the live store; overwhelmingly likely, not certain, between restores: THREAT_MODEL.md T21), so issue new
   ones. Changing the development secret as well voids every earlier token with certainty, whatever
   restores happened before (THREAT_MODEL.md T21).
4. Make again every change made after the backup: members removed, users suspended, guides withdrawn.
5. Start the service and read `/v1/ready`.

**Evidence of a damaged or tampered store:** copy `portal.sqlite3` and any `-wal` or `-shm` beside it with
the service stopped. `portal-backup` refuses a store that fails its checks.

**Limits:**
- A process that can write the store file can still change rows consistently. SQLite has no row-level
  security (THREAT_MODEL.md T9).
- `portal-verify` finds damage, a changed schema and gaps in the audit log, not every edit.

## 14. Upgrades

A dependency, model or data change is a change of the evaluated system, not maintenance.

- **Dependencies:** an owner decision. Change `pyproject.toml`, run `uv lock`, then every check of §3, the
  gated real-model tests (`$env:EYE_OF_RA_RUN_MODEL_TESTS = "1"`), `pip-audit`, and compare the
  calibration-split decisions (`tests/integration/test_pipeline_real.py`). Commit the lock file with the change.
- **The API:** additions raise the minor contract version; anything else needs `/v2` (CLAUDE.md).
- **The model or its revision, the dataset, the thresholds:** a research decision with a new gallery, a new
  calibration, a new evaluation and new reports. Never in place.

## 15. Rollback

```powershell
git checkout <previous release commit or tag>
uv sync --locked
uv run eye-of-ra evaluation-inputs --check reports/milestone_09_evaluation_inputs.json
uv run pytest
```

The build artifacts of this dataset version do not change between engineering milestones (the evaluation
inputs are the same fingerprint since Milestone 9), so a code rollback keeps them. Keep a copy of
`artifacts\slice-0.2.0` and of the model cache folder before any research change; restore them with the code
they belong to. No release tag exists yet (HANDOVER.md §18).

## 16. Safe shutdown of the machine

Stop the service with Ctrl+C (§7) before shutting down. Uploads are never written to disk and no state is
kept between requests; the only file the service writes is its log.
