# Blitz: Eye of Ra — Deployment

**Status.** Tourism product T7, D-046 (Proposed). This is restricted engineering only:
- **Nothing is deployed.** No host, domain, certificate, container image or provider exists.
- **No public address or QR link is active.**
- **The service listens on the loopback interface only** (D-038).

This document is a deployment *contract* and the procedures for it. A template existing does not mean a
requirement is met. The readiness checklist (§10) says what is implemented, what was tested where, and what
waits on a decision or a person.

Related documents:
- [THREAT_MODEL.md](THREAT_MODEL.md): threats and trust boundaries;
- [RUNBOOK.md](RUNBOOK.md): day-to-day operation;
- [DECISIONS.md](DECISIONS.md): D-046, and D-Q7, D-Q34, D-Q35, D-Q36, D-Q37, D-Q42, D-Q44, D-Q45.

## 1. Profiles (`EYE_OF_RA_ENVIRONMENT`)

| Profile | For | Rules |
|---|---|---|
| `development` (default) | this machine | As before T7. The partner portal's development identity may run, on loopback only |
| `test` | the test suite, CI | As `development` |
| `staging` | a loopback-only simulation of production | The production rules, with no public host: only loopback names are answered, so no other machine can reach it |
| `production` | one host behind a TLS reverse proxy on the same machine | The production rules below. The service still listens on 127.0.0.1 only |

**Production rules** (`domain/deployment.py`). Every command and `create_app` check them before doing anything,
report every problem at once without its value, and refuse to run (exit 2). There is no fallback.

- **No development identity.**
  - `EYE_OF_RA_PORTAL_IDENTITY` must be `off` and no development secret may be set.
  - No production identity exists (D-Q34, D-Q42), so the partner portal and the guest guides stay off.
- **No `DEBUG` logging**, and photograph metadata stripped (`EYE_OF_RA_STRIP_EXIF=true`).
- **`HF_HUB_OFFLINE=1`**: the encoder is never fetched at run time.
- **Production only:** `EYE_OF_RA_PUBLIC_HOST` names the one DNS name the proxy serves. It must not be an IP
  address, a port, a wildcard, or a local or reserved name.
- **Host guard.** The server is built with the host guard accepting the loopback names (and, in production,
  that public name) and nothing else.
- **Production only:** every response the service sends carries `Strict-Transport-Security: max-age=31536000`.
  Responses that nginx makes itself (its own 404, 413 and 429) do not, unless the proxy adds the header: a
  deployment choice (T7 review F7).
- **Operator routes.** `/v1/metrics` and `/v1/ready` answer only a loopback client that addresses a loopback
  name. The proxy's forwarded requests also come from loopback, but carry the public name, so they are refused.

`eye-of-ra check-config` (`--json`) states the profile in effect without a secret or a path. A configuration
that breaks a rule never reaches it.

## 2. Topology (production)

```
visitor ──HTTPS──▶ nginx (deploy/nginx, TLS 1.2/1.3, one name) ──HTTP, loopback──▶ eye-of-ra serve (127.0.0.1)
                    · operator routes, /portal, /guide, /v1/portal, /v1/guest: not forwarded
                    · placeholder per-client rate limits (D-Q34), no access log (the error log level
                      and retention, which can hold a client address, are D-Q45)
```

The unit template (`deploy/systemd`):
- runs `check-config` before `serve`;
- runs as an unprivileged user, with a read-only system; only the model cache under the state folder is
  writable (the gallery, calibration and image store are read only);
- allows no network connection beyond the host (the model cache is local);
- restarts the service on failure, but not after a refused configuration (exit status 2), and at most five
  times in five minutes.

The proxy waits 100 s for an answer, longer than the service's own limits (30 s for an upload, 60 s of
processing), so the service's 503 `processing_timeout` reaches the client rather than a 504.

## 3. Configuration reference

Every `EYE_OF_RA_` variable is a setting; an unknown one is refused. No setting is required in development.
Production requires `EYE_OF_RA_ENVIRONMENT=production` and `EYE_OF_RA_PUBLIC_HOST`. Paths may be relative to the
working directory, the repository.

| Variable | Default | In staging and production |
|---|---|---|
| `EYE_OF_RA_ENVIRONMENT` | `development` | `staging` or `production` |
| `EYE_OF_RA_PUBLIC_HOST` | none | production: required, the proxy's DNS name; staging: must be unset |
| `EYE_OF_RA_LOG_LEVEL` | `INFO` | not `DEBUG` |
| `EYE_OF_RA_STRIP_EXIF` | `true` | must stay `true` |
| `EYE_OF_RA_PERSIST_USER_IMAGES` | `false` | must stay `false` (refused otherwise in every profile) |
| `EYE_OF_RA_PORTAL_IDENTITY` | `off` | must stay `off` |
| `EYE_OF_RA_PORTAL_DEV_SECRET` | none | must stay unset |
| `EYE_OF_RA_PORTAL_STORE_PATH` | none | unset (the portal is off); the backup commands read it |
| `EYE_OF_RA_PORTAL_TOKEN_MAX_MINUTES` | `60` | unused while the portal is off |
| `EYE_OF_RA_PORTAL_REQUESTS_PER_MINUTE` | `120` | unused while the portal is off |
| `EYE_OF_RA_PORTAL_WRITES_PER_MINUTE` | `30` | unused while the portal is off |
| `EYE_OF_RA_GUEST_RETENTION_DAYS` | `90` (provisional, D-Q45) | unused while the portal is off |
| `EYE_OF_RA_GUEST_EVENTS_PER_MINUTE` | `60` | unused while the portal is off |
| `EYE_OF_RA_IMAGE_STORE_DIR` | `data/store` | under the state folder (gallery photographs; never uploads) |
| `EYE_OF_RA_ARTIFACTS_DIR` | `artifacts` | under the state folder (gallery index, calibration) |
| `EYE_OF_RA_ENCODER_MODEL` | `vit_small_patch14_dinov2.lvd142m` | unchanged (research asset) |
| `EYE_OF_RA_ENCODER_REVISION` | the pinned commit | unchanged (a 40-character commit only) |
| `EYE_OF_RA_ENCODER_IMAGE_SIZE` | `224` | unchanged |
| `EYE_OF_RA_REGISTRY_PATH` | `data/landmarks.json` | unchanged |
| `EYE_OF_RA_MANIFEST_SCHEMA_PATH` | `data/manifest.schema.json` | unchanged |
| `EYE_OF_RA_SLICE_SPEC_PATH` | `data/slice/slice-0.2.0.json` | unchanged |
| `EYE_OF_RA_MANIFESTS_DIR` | `data/manifests` | unchanged |
| `EYE_OF_RA_CORPUS_DIR` | `data/corpus` | unchanged |
| `EYE_OF_RA_CORPUS_SOURCES_PATH` | `data/corpus/sources.json` | unchanged |
| `EYE_OF_RA_QUESTION_LEXICON_PATH` | `data/multilingual/question_lexicon.json` | unchanged |
| `EYE_OF_RA_TEXT_RETRIEVER` | `hybrid` | unchanged |
| `EYE_OF_RA_FUSION_POLICY` | `diverse` | unchanged |
| `EYE_OF_RA_VISUAL_MAX_PER_GROUP` | `2` | unchanged |
| `EYE_OF_RA_ANSWER_POLICY` | `grounded` | unchanged |
| `EYE_OF_RA_TEXT_EVIDENCE_K` | `3` | unchanged |
| `EYE_OF_RA_MAX_ANSWER_CLAIMS` | `2` | unchanged |
| `EYE_OF_RA_ANSWER_INTENT_EVIDENCE` | `true` | unchanged |
| `EYE_OF_RA_VISITOR_INFO_MAX_AGE_DAYS` | `1095` | unchanged |
| `EYE_OF_RA_MAX_QUESTION_CHARS` | `500` | at most 500 |
| `EYE_OF_RA_MAX_IMAGE_BYTES` | 20 MiB | at most 20 MiB (a ceiling) |
| `EYE_OF_RA_MAX_IMAGE_PIXELS` | 24,000,000 | a ceiling |
| `EYE_OF_RA_MAX_DECODED_SIDE` | `3072` | a ceiling |
| `EYE_OF_RA_MAX_CONCURRENT_INFERENCE` | `2` | at most 2 |
| `EYE_OF_RA_MAX_WAITING_UPLOADS` | `4` | at most 16 |
| `EYE_OF_RA_UPLOAD_WAIT_SECONDS` | `30` | 1 to 120 |
| `EYE_OF_RA_UPLOAD_BODY_SECONDS` | `30` | 1 to 120 |
| `EYE_OF_RA_PROCESSING_TIMEOUT_SECONDS` | `60` | 5 to 300 |
| `EYE_OF_RA_ALLOWED_MIME_TYPES` | JPEG, PNG, WebP | a subset |
| `EYE_OF_RA_EVIDENCE_THUMBNAILS` | `true` | as decided for the deployment |
| `EYE_OF_RA_COMMONS_USER_AGENT` | the project's | unused by `serve` |

**Not settings, read from the environment:**
- `HF_HUB_OFFLINE` must be `1` in staging and production.
- `HF_HOME` places the model cache.
- `EYE_OF_RA_RUN_MODEL_TESTS` gates the real-model tests only.

**Secrets.** Production needs none: the portal is off. Rules for the development secret:
- it lives in the environment of a development run only, never in a tracked file (`.env` is ignored);
- it never goes into a deployment environment file, which a strict profile refuses anyway;
- the environment file is owned by root and readable by the service's group only (mode 0640).

## 4. Reproducible start

1. A clean checkout of a commit whose CI run passed.
2. `uv sync --locked` (the lock file with hashes; the build fails if it is stale).
3. Place the slice artifacts (gallery index, calibration) and the model cache in the state folder. They are not
   in git (D-008) and not in the wheel. `eye-of-ra model-provenance` checks the local weights against the
   recorded checksum; the upstream check is D-Q36.
4. Fill the environment file from `deploy/env/production.env.example`. Run `eye-of-ra check-config`; it must
   say `configuration: ok` and `environment: production`.
5. Start the unit, which runs `check-config` again first.
6. Check readiness from the host itself: `curl -s http://127.0.0.1:<port>/v1/ready`, expecting `"status": "ready"`.
   Through the proxy, `/v1/ready` must answer 404.

A wheel (`uv build`) holds the code, the pages and their catalogs only (161 files at T7). The registry, corpus,
manifests and artifacts come from the repository checkout and the state folder.

## 5. TLS

- The proxy terminates TLS 1.2 and 1.3 for exactly one name. Other names get no certificate (`ssl_reject_handshake`).
- Plain HTTP redirects to the fixed HTTPS name.
- HSTS comes from the service, one year, without `includeSubDomains` or `preload`.

Not decided:
- the certificate authority and its renewal;
- OCSP stapling;
- any client certificate;
- whether to add `includeSubDomains`.

None was tested against a server.

## 6. Backups and recovery

- **The partner portal's store** (development data only while the portal is off in production):
  - `eye-of-ra portal-backup --out <file>`: SQLite's consistent online backup, taken into memory and checked
    there, then written once as one file. It never overwrites and is owner-only on POSIX. The SHA-256 it prints
    is that of the bytes made in memory. A manifest beside it records the SHA-256, the size, the schema version
    and the rows per table.
  - `eye-of-ra portal-verify [--file <backup>]`: the full integrity check, foreign keys, the exact schema, the
    audit log numbered without a gap, and guide codes.
  - `eye-of-ra portal-restore --from <backup> --sha256 <hash kept apart>`: into a store path that does not
    exist. **The hash is required** (T7 final review FR-A1): a process that can write a backup can also
    rewrite its manifest, and a consistent forgery (an account made operator, a viewer made administrator)
    passes every check of the file itself. It reads the backup's bytes once and checks those bytes:
    - their SHA-256 against the manifest and against the hash kept apart (THREAT_MODEL.md T16);
    - in memory: the exact schema, then every session ended in one transaction, then every check above.

    The restored image is written once into a new file, marked as incomplete (a schema version no program
    accepts) until its last four-byte write, read back, and linked into place only if the target and its
    side files still do not exist (a writer of the folder can still race this last check, or plant a side
    file before the service first opens the store: T9, final recheck FR-D4). **No SQLite connection opens a partial file** (T7 final recheck FR-C1 to
    FR-C3): a side file planted beside one is never read in, and no transaction on disk can be torn.

    Ending every session moves every session version by one random offset. No token issued on the live
    store matches (certain for fewer than 2^32 changes after the backup: T7 post-fix review R-1). Between
    two restores, two restores of the same backup included, no match is overwhelmingly likely, not certain
    (THREAT_MODEL.md T21). Changing the development secret after a restore voids every earlier token with
    certainty.
  - **What the hash kept apart gives, and what it does not.** It detects any change to the backup, if it is
    kept where a writer of the backup folder cannot change it. It does not say who made the backup: nothing
    signs a backup, and an authenticated backup needs a key outside the store, a production requirement
    (**BLOCKED**, D-Q44).
  - **A leftover from an interrupted backup or restore** (`<name>.partial`, `<name>.manifest.json.partial`,
    `<name>.restoring`) is named by the next attempt, which refuses to run until it is deleted. It is never
    to be used: delete it. A `.restoring` file is empty, marked as incomplete (refused by every program of this
    service; SQLite's own tool can still open it), or,
    if the process stopped just before placing it, a complete restore whose earlier sessions are all ended
    (and possibly a second name of a store already in place). A process stopped just after a backup was
    linked into place can leave the backup without its manifest; a restore refuses it ("no manifest"):
    delete it and take the backup again (final recheck FR-D2).
  - Backups and restores place files with hard links, which never replace a file. A file system without
    hard links (FAT, exFAT, some network shares) is refused cleanly, with nothing left behind.
  - **A restore brings back the store as it was.** Make again every change made after the backup: members
    removed, users suspended, guides withdrawn.
  - **Expired guest figures** in a backup come back with it, until the service's first deletion of expired
    figures (at its start).
  - A restore drill on a synthetic store passed on the development machine (T7 report §9). That is not proof of
    production recovery.
- **What a backup does not do:**
  - **Encryption.** None: a backup holds the store in clear. Encryption at rest and off-host copies depend on
    the host (D-Q44).
  - **Windows permissions.** POSIX systems get owner-only files. On Windows a backup takes its folder's access
    list, and the drives of the development machine grant all authenticated users access (T7 review B-F9).
    Keep backups in a folder only the operator can read, such as one under the operator's profile.
  - **Retention.** None: how long backups are kept is a D-Q45 decision, because they hold guest figures past
    their own retention.
- **The model cache and the slice artifacts** are reproducible from the pinned model and the gallery build.
  Keep a copy with the recorded checksums. `eye-of-ra release-manifest` (Milestone 12) lists them.
- **Schema migrations.**
  - `portal-init` upgrades only an exact version 1 store to version 2.
  - There is no downgrade: take a backup before any upgrade and restore it to roll back.

## 7. Monitoring and incident response

- **Liveness:** `GET /v1/health`.
- **Readiness:** `GET /v1/ready`, for the operator on the host. 503 `not_ready` names the part (`pipeline`,
  `portal`), never why; the log names the error's type.
- **Counters:** `GET /v1/metrics`, for the operator on the host. Requests by route and status, error codes,
  stage timings, and the admission load.
- **Logs:** JSON lines on standard error, with:
  - the profile at start (`service starting: environment …`);
  - one line per request: route as declared, status, code, duration; no client address, header, body, token
    or path;
  - warnings for an unavailable pipeline or store, and failed hourly deletions of guest figures (by error type).
- **Resource use** is measured outside the service. T7 measured a working set of 488 MB to 563 MB under load on
  the development machine.

**First steps in an incident** (a draft: the owner names who acts and whom to notify):
1. **Contain.** Stop the unit, or take the proxy's site down.
2. **Preserve evidence.** Keep the logs, and copy the store's files (`portal.sqlite3` and any `-wal` or
   `-shm` beside it) with the service stopped. `portal-backup` refuses a store that fails its checks (a
   tampered one, for example), so it cannot be the evidence copy.
3. **Check integrity.** Run `portal-verify` and `eye-of-ra source-snapshot --check` against the deployed commit's
   snapshot, and compare the artifacts' checksums.
4. **If a development token or secret could have leaked:** in development, change the secret (every token is
   void) and suspend the users concerned (`portal-user-status`). Production has neither.
5. **Report.** Any suspected personal-data incident goes to the owner at once; the legal duties are D-Q45's.

## 8. Guest guides: the publication contract (BLOCKED)

No public guide or QR code exists. Before one may, all of these are needed, and none is done:
- **Authority.**
  - An approved publication policy that names who may publish. A tenant administrator is not assumed to be a
    publisher (D-045).
  - An approval that covers a content version, recorded in the audit log with that version (T6 R-2).
- **Public address.** A host and domain (D-Q44), with the guide's address on `https://<public host>/guide?x=`
  only. The origin is validated like the public host, and every QR code is regenerated for it.
- **Codes and shutdown.**
  - Code rotation on re-approval and on demand (T6 R-4).
  - An operator kill switch that works without a restart.
  - Revocation that reaches caches: guest answers are `Cache-Control: no-store` today.
- **Abuse limits.** Per-client limits on guide reads and refused events at the edge (D-Q34, T6 R-7).
- **Privacy.** The D-Q45 legal review: consent, retention, the processor, and the small-count inference limit
  of D-045 item 9. Notices reviewed by counsel and fluent readers (PA-T6.5).
- **An embeddable view.** Its own framing policy (`frame-ancestors` per approved partner origin) and a
  clickjacking review. Today every page refuses framing.

## 9. Container

The `Dockerfile` (Milestone 12) is a reproduction environment that runs the checks; it serves nothing. No
serving image exists. The base images, the PyTorch index and the download of either are D-Q37's decisions,
and a serving image also needs D-Q7 and D-Q34. So **PRODUCT_SPEC.md T7's "image scan" is BLOCKED**: there is no
image to scan.

## 10. Deployment-readiness checklist

Status values:
- **Implemented**: in the code and tested locally.
- **CI**: in the test suite that GitHub Actions runs. T7 is not committed, so no CI run has included it
  yet.
- **Blocked**: needs infrastructure that does not exist.
- **Decision**: waits on the owner or the company.
- **Human**: waits on a person's validation.

| Item | Status |
|---|---|
| Profiles with fail-closed production rules; no fallback to the development identity | Implemented; in the CI suite |
| `check-config` before start | Implemented; in the CI suite |
| Host guard with the public host; HSTS in production; operator routes kept from the proxy | Implemented; in the CI suite |
| Readiness endpoint (`/v1/ready`, contract 1.6.0) | Implemented; in the CI suite |
| Proxy, unit and environment templates | Templates, text-checked by the CI suite; **Blocked** on a host to run them (D-Q44) |
| TLS certificate, domain, DNS | **Blocked / Decision** (D-Q44) |
| Per-client rate limits | Placeholders in the proxy template; **Decision** (D-Q34) |
| Production identity for partners | **Decision** (D-Q34, D-Q42); the portal stays off |
| Partner store with database-enforced access control | **Decision** (D-Q42, D-044 item 12); SQLite cannot provide it |
| Portal store backup, verify, restore; local restore drill | Implemented; drill passed locally; tests in the CI suite |
| Backup encryption, off-host copies, backup retention | **Decision** (D-Q44, D-Q45) |
| Guest guides published, QR codes public, embeddable view | **Blocked** (§8) |
| Serving container and image scan | **Blocked** (D-Q37, D-Q7) |
| pip-audit, lock file, license inventory, secret scan | pip-audit and the locked install run in CI; the license inventory and the secret scan were run locally only |
| Upstream verification of the encoder weights | **Decision** (D-Q36; one metadata request not authorised) |
| Load test on the target (NFR-3, AC-15) | **Blocked** (D-Q35, D-Q44); measured on the development machine only, NFR-3 not met there |
| Seven days in staging within an agreed availability objective | **Blocked**: no staging host, no objective agreed |
| Threat model reviewed | Model-reviewed only; **Human** pending |
| Penetration test | **Human** pending |
| Incident response roles and notification duties | **Decision** (the owner; D-Q45 for privacy) |
