# Tourism product T7: production infrastructure, security hardening and deployment readiness

**Date:** 2026-11-18.

**Product milestone:** T7 of T1–T8 (PRODUCT_SPEC.md §3, "Secure production infrastructure"). Design: D-046,
**Proposed** (a restricted engineering design; owner acceptance **PENDING**). The decisions it depends on stay
**OPEN**: D-Q7, D-Q34, D-Q35, D-Q36, D-Q37, D-Q42, D-Q44 and D-Q45. D-044 and D-045 stay **Proposed**.

**State:**
- **Done here.** Implemented on the working tree over `fa2da4f`, tested, measured and drilled on this machine,
  and reviewed by two fresh independent reviewers, then a focused post-fix reviewer (§13).
- **Not done.** Not committed, not pushed, not deployed:
  - no cloud resource, host, domain, certificate, container image, identity provider, analytics or map
    provider exists or was activated;
  - no public address or QR link is active;
  - T8 was not begun.
- **T7 is NOT PASSED** (§19). Of its five proposed criteria:
  - one is met on this machine: the restore drill;
  - one has had a model review only: the threat model;
  - three need infrastructure or decisions that do not exist.

This is a product engineering report. It is not:
- acceptance evidence for a research gate, and it moves no research status (§17);
- production approval, a penetration test, a legal review or an availability claim.

Every number below comes from a command or measurement run in this session, on the hardware of §11. The code
that ran is the working tree recorded by `reports/product_t7_source_snapshot.json` (§17); `fa2da4f` is only its
base commit.

## 1. Git and CI preflight

| Check | Result |
|---|---|
| Repository | `E:\Blitz Eye Of Ra`, branch `main`, remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git` |
| HEAD, `origin/main`, remote `main` (`git ls-remote`) | all `fa2da4f2e0dbad13716a2754f25536eec1959c3d` |
| T6 CI | run #21 (https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/44268306734): **Success**, 3 m 52 s. Verified earlier in this session from the job log: every step successful; 1,830 passed, 12 skipped, coverage 91.28 %. Now recorded in PRODUCT_STATUS.md, IMPLEMENTATION_STATUS.md and DECISIONS.md |
| Working tree at the start | clean apart from the unrelated untracked root file `tone 4 end-to-end vertical slice…` (4,916 bytes, 2026-11-09), untouched |
| Interrupted git operations, stash, tags | none |
| T6 v2 snapshot | `source-snapshot --check reports/product_t6_source_snapshot_v2.json` → **SAME** (`9b06c13e…`) at the start |
| Historical snapshots and reports | no tracked file under `reports/` changed in `fa2da4f` other than the T6 ones; none changed by T7 (§18) |
| Deployment or provider activation | none |

## 2. The authoritative T7 criteria

PRODUCT_SPEC.md §3, T7, quoted in substance.

**Scope:**
- the hosting target (D-Q44, with D-Q7);
- the container (D-Q37);
- TLS, authentication and rate limits (D-Q34);
- secrets, backups, monitoring and incident response;
- upstream model provenance (D-Q36).

**Proposed criteria.** The report labels them PA-T7.1 to PA-T7.5, in the specification's order.

| Label | Criterion (PRODUCT_SPEC.md) |
|---|---|
| PA-T7.1 | **Threat model.** Reviewed |
| PA-T7.2 | **Vulnerabilities.** pip-audit and an image scan without known high-severity vulnerabilities |
| PA-T7.3 | **Load.** A load test meets NFR-3 and AC-15 on the target (D-Q35) |
| PA-T7.4 | **Recovery.** A restore drill completes |
| PA-T7.5 | **Staging.** Seven days in staging within the agreed availability objective |

**Related requirements:**
- NFR-3 (provisional, D-Q4): with 5 concurrent requests, p95 no worse than twice the single-request p95.
- AC-15: p95 at most 1.0 s for recognition and 6 s for a full answer, on reference hardware (D-Q35).

Checkpoint P3 (after T6) reviews the T7 targets. No requirement was replaced by an assumption. A criterion that
needs a host, an image, seven days or a person is BLOCKED or PENDING (§19), not met by a synthetic test.

## 3. The deployment architecture built (D-046)

```
visitor ──HTTPS──▶ TLS reverse proxy (template: deploy/nginx) ──HTTP, loopback──▶ eye-of-ra serve (127.0.0.1)
                   one name · TLS 1.2/1.3 · no access log          profile rules · host guard · HSTS
                   operator, portal and guide routes not forwarded  operator routes refused to the proxy
```

- **Environments** (`domain/deployment.py`, `EYE_OF_RA_ENVIRONMENT`):
  - `development` (default) and `test`: as before.
  - `staging`: a loopback-only simulation under the production rules.
  - `production`: behind the proxy, with one public DNS name.
- **One host, no orchestration.** The service keeps D-038: it listens on 127.0.0.1 only. The proxy, the systemd
  unit and the environment files are reviewed **templates** under `deploy/`. They are checked as text by
  `tests/unit/test_deployment_templates.py`, and the environment examples are loaded through the real settings
  and profile rules.
- **Reproducible start** (DEPLOYMENT.md §4):
  1. `uv sync --locked`;
  2. the state folder (artifacts, model cache);
  3. `eye-of-ra check-config`;
  4. `serve`;
  5. `/v1/ready` on the host.
- **The `Dockerfile` is unchanged** (Milestone 12): a reproduction environment that serves nothing. A serving
  image is **BLOCKED** (D-Q37, D-Q7).

## 4. Environment and configuration protections

- **Fail closed, no fallback.** In staging and production, every command (before any work) and `create_app`
  refuse:
  - the development identity, or a development secret;
  - `DEBUG` logging;
  - `strip_exif=false`;
  - `HF_HUB_OFFLINE` not exactly `1`;
  - in production, a missing or invalid public host;
  - outside production, any public host.

  Every problem is named at once, without its value (exit 2). Tested in `tests/unit/test_deployment.py`
  (46 cases) and `tests/integration/test_deployment_profiles.py` (9).
- **Public host.** One lower-case DNS name. Refused:
  - IP addresses, ports, schemes, paths, wildcards, trailing dots and upper case;
  - names reserved for this machine, local networks, reverse lookups, tests or non-DNS namespaces (`.local`,
    `.localdomain`, `.internal`, `.lan`, `.home`, `.corp`, `.intranet`, `.private`, `.arpa`, `.onion`,
    `.alt`, `.test`, `.invalid`, `localhost`).
- **Host guard.**
  - A strict profile cannot be built without it. It accepts exactly the loopback names, plus the public
    host in production, and exactly one `Host` header (T7 review A-F1).
  - `serve` in production adds the public host and still binds loopback; a public name is refused as a bind
    address.
- **Check before start.** `eye-of-ra check-config [--json]` states the profile without a secret or a path. The
  unit template runs it before `serve`.
- **Secrets.** Production needs none: the portal is off. The development secret is refused in strict
  profiles; the environment file holds no secret (template test); `.env` is git-ignored.
- **The start line.** `serve` logs `service starting: environment <e>, portal <p>, guest guides <g>, public
  host set|none`: fixed words, no value that could be a secret or a path.

## 5. Identity and tenant-isolation readiness

- **No production identity exists** (D-Q34, D-Q42 OPEN), so production keeps the partner portal and the guest
  guides **off**: there is no fallback to the development identity. Nothing of T5's or T6's authorization was
  weakened: `portal_api.py` and the guest routes are unchanged, and `portal_store.py` gained only the read-only
  `schema_problem`. The 205-case role matrix runs unchanged.
- **Session, token, membership and role boundaries, as they stand:**
  - tokens are HMAC development tokens, minted only by the command line;
  - session versions void tokens on suspension;
  - grants come from the store's membership check per transaction;
  - only the platform enrols;
  - an operator is never a member (now also checked by `portal-verify`).
- **Revocation and restores.** A restore ends every session, and the operator must make every later
  revocation again (T7 review B-F3; RUNBOOK §13a).
- **Direct database writes (THREAT_MODEL.md T9).** SQLite has no row-level security. A process that can write
  the file can change roles, memberships and audit rows consistently. `portal-verify` and the per-transaction
  schema check find damage, a changed schema, operator memberships and audit gaps or truncation, not every
  consistent edit (§13, B-F2).
- **What production needs.** A database with its own access control (or a store the service alone can reach),
  a reviewed identity provider, and keys for authenticated manifests, all owner decisions (D-Q42, D-Q44,
  D-044 item 12). No migration was made; D-044 was not approved.
- **Browser storage, cookies, cross-site requests.** No cookie anywhere. Pages keep no token in storage (T5).
  `Sec-Fetch-Site` and `Origin` are checked on every change; CORS is off (the reviewer's OPTIONS probe: 405,
  no `Access-Control-Allow-Origin`).

## 6. Guest QR and publication readiness

**Public guides remain BLOCKED.** No real public QR URL exists or became active. Production keeps guides off,
and the proxy template does not forward `/guide`, `/v1/guest/` or `/v1/portal/`. DEPLOYMENT.md §8 is the
publication contract: every item below is needed, and none is done.

| Item | Where it stands |
|---|---|
| Published host and domain validation; TLS | The production public host rules and the TLS template exist. A guide's address is still the loopback origin, validated as such (T6); it moves to `https://<public host>/guide?x=` only with D-Q44 |
| QR link generation | T6: the server encodes the guide's address; regenerated per origin |
| Code rotation; emergency kill switch | **Not built** (T6 R-4). Today: withdraw a guide (administrator), suspend an organisation (command line, at once), or turn the portal off (restart) |
| Revocation and cache invalidation | Guest answers are `Cache-Control: no-store`; a withdrawn or changed guide answers 410 at the next request |
| Content-version approvals; publishing authority | T6 binds an approval to link and itinerary versions. A tenant administrator is **not** a publisher; an approved publication policy is needed (D-045). Approval versions are not in the audit record (T6 R-2) |
| Embedded guide; framing and CSP | **BLOCKED**: every page sends `frame-ancestors 'none'` and `X-Frame-Options: DENY`. An embed needs a per-partner framing policy and a clickjacking review |
| Public endpoint abuse, enumeration, disclosure | 128-bit codes; one 404 for unknown and malformed; limits per guide and per organisation (T6). Per-client limits at the edge are D-Q34 placeholders |
| Tenant boundaries; anonymous access | Unchanged from T6: the guest transaction has no tenant method and returns no identifier |

D-045 stays **Proposed**.

## 7. Privacy and consent limitations (carried forward from T6, unchanged)

T7 changed no guest-figure behaviour: purge, limits, consent and the threshold are unchanged (reviewer B,
`git diff` of the T6 modules empty). These limits are stated, not solved:

- **The reporting threshold.** It does not stop small-count inference: a member who sends controlled events
  recovers hidden counts (D-045 item 9, T6 final review F1).
- **Retention.** The 90-day value is provisional and not approved policy (D-Q45). Expired figures can remain in
  the file of a stopped service, or of one running with the portal off, until a service with the portal on
  starts. A backup keeps figures past their retention, and a restore brings them back until the service's
  start purge (DEPLOYMENT.md §6).
- **The notice.** The privacy notice has no qualified language or legal approval (PA-T6.5 NOT MET). The
  consent wording's Low accuracy issue (T6 R-3) is open.
- **No mathematical claim.** No claim is made that the anonymous analytics are mathematically
  privacy-preserving.
- **Reviewed for this milestone:**
  - data minimisation: unchanged, one number per guide, day, event, place and origin;
  - deletion: hourly, at start, on count and read;
  - aggregate access: per organisation, the figures permission;
  - replays: one key counts once;
  - notice delivery: before any event;
  - logs: no guest identifier;
  - backups: they hold retained data.

**Options for D-Q45** (no choice made):
- verified events only;
- noise added before suppression;
- accept and disclose the limit.

## 8. Security headers and network hardening

| Area | State | Evidence |
|---|---|---|
| Headers | CSP `default-src 'none'` and the rest, `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, CORP, Permissions-Policy on every response. **HSTS** (one year) on every response the service sends in production, errors included, and in no other profile | `test_deployment_profiles.py`; reviewer A (404, 405, 413, 400, 500 all carry it) |
| Allowed hosts | Loopback names, plus the public host in production; exactly one `Host` | `test_api_middlewares.py`, A-F1 |
| TLS termination | Proxy template, TLS 1.2/1.3, default servers refuse (444 and no handshake), redirect to a fixed name | template test; **not run** against nginx |
| CORS, CSRF | No CORS; `Sec-Fetch-Site` and `Origin` on changes; no cookie | T5, T6 tests; reviewer A |
| Rate limits, body limits, DoS | Unchanged service limits (admission, body deadlines, header deadline, connection cap, per-user and per-guide limits). Per-client limits are placeholders in the proxy (D-Q34) | M11–T6 tests |
| Errors, traversal, redirects | One error shape, no echo; fixed allow-lists for static files; `redirect_slashes=False` | reviewer A, priority 7 |
| Uploads, injection | Unchanged: never stored, decoded with limits; parameterised SQL only; text, never markup | earlier milestones |
| Operator and health routes | `/v1/health` public; `/v1/metrics` and `/v1/ready` only for a loopback client addressing a loopback name in strict profiles; not forwarded by the proxy | `test_deployment_profiles.py` |
| Debug settings | `DEBUG` refused in strict profiles; no `/docs` or `/redoc` | `test_deployment.py` |
| Secrets in artifacts | none in `deploy/`; the secret scan of §12 | template test |

## 9. Database integrity, backup and recovery

**Commands** (`adapters/portal_maintenance.py`, `interfaces/cli_portal.py`). They need only
`EYE_OF_RA_PORTAL_STORE_PATH`.
- **`portal-backup --out`**: SQLite's online backup into a file created exclusively (owner-only on POSIX). It is
  verified, then linked into place, so it never replaces a file. A manifest records the SHA-256, size, schema
  version and rows per table.
- **`portal-restore --from --sha256`**: the SHA-256 that `portal-backup` printed, kept apart from the backup,
  is **required** (final review FR-A1, §25). The backup's bytes are read once and checked against the
  manifest's hash and the hash kept apart.
  - In memory: the exact schema, then every session ended in one transaction, then every check below and
    the rows.
  - The image is written once, marked as incomplete until its last four-byte write, and linked into a path
    that does not exist, after its side files are checked again.
  - No SQLite connection opens a partial file (final recheck FR-C1 to FR-C3). A failure leaves nothing.
- **`portal-verify [--file]`** checks:
  - `integrity_check`, `foreign_key_check` and the exact schema;
  - the audit log, numbered without a gap or repeat per organisation, every organisation with its records,
    and none missing after the last (SQLite's sequence);
  - that no operator holds a membership;
  - guide codes, and no guide on another organisation's itinerary;
  - no session version above 2^62 (final review FR-A3).

  A guide whose itinerary was deleted is a *note*.

**The restore drill (PA-T7.4).** It was first run on the implementation's code and run again on the
final, reviewed code. §25.6 has the final run's results, which supersede the first run's. The first run
described the sessions as ended by one step up, before post-fix review R-1 moved them by a random offset.

- **Crash consistency.** The service was killed with `Stop-Process -Force` during a run. The store, with its
  `-wal` and `-shm` left behind, then passed `portal-verify`.
- **Recovery time.** The restarted service was ready (`/v1/ready` 200, pipeline and portal `ok`) 6.89 s after
  launch (§11).
- **Tests** (`tests/integration/test_portal_maintenance.py`): 16 passed and 1 POSIX-only skipped on Windows
  at implementation; 40 passed and 1 skipped after the final review (§25). They cover:
  - the drill compared table by table and served again;
  - an existing target, a changed backup, a missing manifest, and a forged manifest against the kept hash;
  - a planted journal;
  - schema extension, an audit record removed with its trigger restored, the last records cut, an
    organisation's log removed, an operator membership, a cross-tenant itinerary;
  - a broken store, a backup during concurrent writes, a guide whose itinerary was deleted;
  - a file that appears after the checks, a failure mid-copy;
  - path aliases, and no path in errors.
- **What the drill is not.**
  - Not proof of production recovery (a local synthetic drill only).
  - Not encrypted, and backup retention is not decided (D-Q44, D-Q45).
  - Not tamper-proof (§5, T9 and T16).
  - Schema migration upgrades version 1 to version 2 only, with no downgrade: roll back by restoring a backup.

## 10. Observability and operational controls

| Need | What exists | Not logged |
|---|---|---|
| Health and readiness | `/v1/health`; `/v1/ready` (contract 1.6.0): ready, or 503 `not_ready` naming `pipeline` or `portal` (any failure, A-F6) | the reason (the log has its type) |
| Start-up and configuration failures | refused before start with every problem named; the profile line at start | values, secrets, paths |
| Database availability | readiness `portal`; a warning naming the error type | paths |
| Request failures | one JSON line per request (route as declared, status, code, duration); `/v1/metrics` counters by route, status and code | client address, header, body, token, path, query |
| Model-loading failures | `serve` does not start, and says why on the console; readiness `pipeline` | — |
| Resource usage | measured outside the service (§11); the unit template caps memory (placeholder) | — |
| Guide-service failures | 410 or 404 to guests; warnings by type | guide codes are never logged by the service |
| Failed authorisation | counted in `/v1/metrics` by status (401, 403, 404) | the token |
| Audit integrity | `portal-verify` | — |
| Maintenance and retention failures | `expired guest figures not deleted this time: <type>` (T6), hourly | — |

**Drills run:**
- a forced kill and restart (§11);
- a broken store under a running service (readiness 503 `portal`, a test);
- a missing pipeline (readiness 503, a test);
- a failing deletion turn (T6 test).

## 11. Performance measurements (this machine only)

**Hardware and environment.**
- Machine: 13th Gen Intel Core i7-13650HX (14 cores, 20 logical), 15.7 GB of RAM, Windows 11 Pro 10.0.26200.
- Software: Python 3.13.9, PyTorch 2.15.0+cpu (14 threads), SQLite 3.51.0, CPU only.
- Setup: `eye-of-ra serve` on loopback (development profile, portal on with the development identity, a
  synthetic store).
- Client: Python `urllib`, a new connection per request. Medians and p95 over 30 requests after a warm-up.

| Flow | Median | p95 | Bytes |
|---|---|---|---|
| Start-up, process launch to listening (model, gallery, corpus loaded) | 7.59 s | — | — |
| Ready again after a forced kill (to `/v1/ready` 200) | 6.89 s | — | — |
| `GET /` (tourist page HTML) | 4.3 ms | 16.1 ms | 20,018 |
| `GET /portal` | 11.6 ms | 28.6 ms | 15,590 |
| `GET /guide` | 14.5 ms | 27.8 ms | 5,670 |
| `/static/app.js`, `portal.js`, `guide.js`, `app.css` | 14.2, 12.9, 8.7, 16.3 ms | 28.4, 28.7, 23.8, 28.4 ms | 99,550, 60,984, 20,696, 30,487 |
| `/v1/health`, `/v1/ready`, `/v1/landmarks` | 14.0, 21.2, 13.8 ms | 20.2, 34.4, 17.3 ms | — |
| QR code (`…/links/{id}/qr`) | 33.4 ms | 40.8 ms | 1,359 |
| Figures, default 28 days / 89 days (250 synthetic figures seeded) | 24.4 / 21.6 ms | 32.5 / 36.5 ms | 7,776 / 21,271 |
| Guest guide view | 22.0 ms | 33.8 ms | 454 |
| Guest events, 8 threads × 50 at once (database concurrency) | 30.3 ms | 88.5 ms (max 2.33 s, a write-lock wait) | 400 × 204, all 400 stored; 105 events/s |

**Recognition load** (`tests/service_load.py`, 20 calibration-split photographs per level; never `test`, never
holdout):

| Level | `/v1/identify` p50 / p95 | `/v1/ask` p50 / p95 | Statuses |
|---|---|---|---|
| 1 client | 0.180 / 0.291 s | 0.178 / 0.549 s | 40 × 200 |
| 5 clients | 0.656 / 1.002 s | 0.727 / 1.145 s | 40 × 200 |

- **Memory.** The service's working set was 487.5 MB before and 510.7 MB after; its peak was 562.9 MB.
- **AC-15 on this machine.** Recognition p95 0.291 s ≤ 1.0 s; full answer p95 0.549 s ≤ 6 s (one client).
- **NFR-3 NOT MET on this machine.**
  - Recognition: 1.002 s against 2 × 0.291 = 0.582 s.
  - Full answer: 1.145 s against 1.098 s.
  - This is the same outcome as Milestone 11: two computations at a time on a CPU-bound model.
- **PA-T7.3 BLOCKED.** The criterion is "on the target" (D-Q35, D-Q44), and no target exists.
- **Against T6's code** (§25.7): in alternating runs, T6 misses NFR-3 alike. It is an existing capacity
  limit, not a T7 regression.
- **Not performed:** realistic concurrent visitor traffic, a soak test, a cloud cost or an SLA.

**Page sizes** (bytes on disk, as the size tests measure them):

| Page | Bytes | Limit |
|---|---|---|
| Tourist page | 174,911 (174,828 at T6; T7 added the English sentence of `not_ready`, 83 bytes) | 176 KiB (180,224 bytes), the T4 provisional budget (`test_page_mobile.py`) |
| Guide page | 62,273 (unchanged since the T6 closeout) | 64 KiB, the T6 provisional budget |
| Partner page | 122,934 | **new**: 128 KiB, a provisional engineering budget against regressions (`test_page_portal.py`); not a product budget |

## 12. Supply-chain checks

| Check | Result |
|---|---|
| Locked install | `uv lock --check`: 109 packages, current. CI installs with `uv sync --locked` |
| Pinned packages, integrity | every package in `uv.lock` with its sdist and wheel SHA-256; T7 added no dependency |
| License inventory | `reports/product_t7_license_inventory.json` (installed metadata only; not legal advice). 89 packages installed on this Windows machine (the lock also resolves other platforms' packages, such as Linux's CUDA ones); none missing from the lock, no version differs. Three are MPL-2.0 (file-level copyleft) and listed for review: certifi, pathspec, tqdm. The project itself is `LicenseRef-Proprietary` |
| Vulnerability audit | `pip-audit`: **No known vulnerabilities found** (run on this tree, against the installed environment). The project itself, `eye-of-ra 0.4.0.dev0`, was skipped: it is not on PyPI |
| Secret scan | 46 changed and new files: **no credential, token, key, personal e-mail address or home-directory path found**; every hit read (below the table) | |
| Reproducible build | `uv build --offline --wheel` into the scratch folder (its `build/` and `egg-info` outputs then removed): 161 files. Code, pages and catalogs only: no data, test, store, image, weight, manifest, holdout or local path. The wheel alone cannot serve: the registry, corpus, manifests and artifacts come from the checkout and the state folder (DEPLOYMENT.md §4) |
| Container | the reproduction `Dockerfile` and `.dockerignore`, unchanged; no image built; **image scan BLOCKED** (D-Q37) |
| Model and dataset boundaries | `.gitignore` and `.dockerignore` exclude stores, images, weights and artifacts (D-008); unchanged. `model-provenance` checks the local weights' checksum; the upstream check stays D-Q36 |
| Deployment artifacts | the templates hold no secret, credential or machine path (test) |

**Secret scan** (run again at the closeout on the final files: the same classes of hit, no secret). Pattern scan of the 46 changed and new files (`git status`; the unrelated root file was excluded and not opened). It looked for personal and machine paths, e-mail addresses, private keys, GitHub, AWS and API-key forms, bearer values, assigned secrets, long hex and base64-like strings, and URLs. **No credential, token, key, personal e-mail address or home-directory path was found.** Every hit was read:
- **Assigned secret (8) and bearer value (1).**
  - Four are code variable names.
  - Three are SYNTHETIC test secrets that the strict profiles must refuse.
  - Two are the synthetic page-test token `dev1.synthetic.token`.
- **E-mail form (2).** The hostile Host value of the T6 Host-guard test (port 8000 joined to an `evil.example` name), in the guard's comment and in its test.
- **Home path (1).** A synthetic home-directory path in the test that error details never carry a path.
- **The repository's own folder (3).** It appears in CLAUDE.md and IMPLEMENTATION_STATUS.md (the working agreement's boundary, committed before T7) and in this report's preflight.
- **Long hex (287 at the closeout scan; 288 before the final review).**
  - Commit identifiers and the pinned model revision.
  - 275 file SHA-256 values in the source snapshot.
- **URLs (60).**
  - Loopback addresses and template placeholders.
  - The project's own GitHub repository and CI runs.
  - Documentation (uv, Wikimedia Commons, Wikidata, W3C).
  - Reserved example names (`.example`, `.invalid`) in tests.
- **Deployment templates.** They hold placeholders only (`{{PUBLIC_HOST}}`, `{{SERVICE_PORT}}`): no secret, development key, credential or machine path. `test_deployment_templates.py` also asserts this.

## 13. Independent security review

The implementation's reviews follow. The final independent review of the closeout (four more fresh
reviewers) is §25.

Fresh model reviewers (agents with no part in the implementation). They were read-only on the repository,
used synthetic probes, and bound no public address.

**Reviewer A: the development-to-production boundary.** Ran 133 tests plus probes. No Critical, High or
Medium.
- **Low, fixed:**
  - A-F1: two `Host` headers read differently by the guard and the operator check;
  - A-F2: `HF_HUB_OFFLINE=" 1"` accepted by the rule, though the library reads it as online;
  - A-F3: local names such as `localhost.localdomain`, `.lan` and `.arpa` accepted as a public host;
  - A-F4: the HTTPS default server without `return`, and `server_tokens` only in one server;
  - A-F5: the unit's state folder writable, and missing hardening directives.
- **Info:**
  - A-F6, fixed: readiness gave a 500 on an unexpected pipeline error;
  - A-F7, fixed: the documents claimed HSTS on every response, including the proxy's own;
  - A-F8, fixed: a race in "never overwrites";
  - A-F9, fixed: documents marked "CI" for uncommitted work.
- **Held:** the boundary itself. No configuration reached a strict profile with the development identity,
  debug or a missing guard, through `.env`, case or whitespace, `model_construct`, or the commands.

**Reviewer B: backups, store tampering, privacy.** Ran 78 tests plus probes.
- **Medium, all fixed:**
  - B-F1: a routine deletion of an approved guide's itinerary failed `portal-verify` and blocked every backup.
    Now a note.
  - B-F2: a backup changed consistently, with a forged manifest, restored privilege changes. Now there are
    semantic checks for operator memberships, audit truncation and cross-tenant itineraries, and the hash can
    be kept apart (`--sha256`). The residual is documented (T16 lowered to P).
  - B-F3: a restore silently undid later revocations. It now ends every session, and the documents tell the
    operator to make later changes again.
- **Low, fixed:**
  - B-F4: check-then-act overwrite windows; now hard links and exclusive creation;
  - B-F5: the restore checked a file other than the one it copied; now it checks the copy;
  - B-F6: a planted `-journal` beside the target;
  - B-F7: audit truncation undetected;
  - B-F8: leftovers after a failure, uncaught `sqlite3.Error` and a path in an error.
- **Low, documented:** B-F9, Windows permissions (DEPLOYMENT.md §6).
- **Info, fixed:**
  - B-F10: path aliases of the repository;
  - B-F11: overclaims in the documents (the CI statuses, "the log says why", "never overwrites").

**Focused post-fix review:** Reviewer C ran 209 tests on the nine T7 files and 347 on the neighbouring suites. ruff, mypy on the changed
modules and `openapi --check` were clean. It ran every T5 and T6 flow through the API and the command line;
the new store checks gave no false positive. Its findings:

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| R-1 | **Medium** | The restore's `session_version + 1` could equal a version the live store reached after the backup (a reactivation adds one), or the one an earlier restore of the same backup gave. A token issued at that version worked again on the restored store (`probe2.py`: 200 before and after) | **FIXED**: every restore moves all session versions by one random offset in [2^32, 2^48), drawn anew for each restore. Tests: the drill (a token at the backup's version + 1 gets 401; one offset for every user, in range) and `test_two_restores_of_one_backup_give_different_sessions` |
| R-2 | Low | The read-only final check ran after the switch to WAL and left `<name>.restoring-shm` and `-wal` behind, so a second restore into the same name was refused | **FIXED**: the final check runs while the copy is one file; empty side files are removed after the switch; the drill test asserts that only the store is left |
| R-3 | Low | The hash and the manifest were written outside the cleanup: a failure left a full copy (`.partial`) or a backup without a manifest, and a link that worked could be reported as a failure | **FIXED**: the hash is inside the guarded work; a backup whose manifest cannot be written is removed (`test_a_backup_whose_manifest_cannot_be_written_is_not_kept`); a failed removal of the partial name after the link is not a failure |
| R-4 | Low | Text in SQLite's counter of the audit log crashed the check (`ValueError`, exit 2, no `RESULT`) | **FIXED**: the counter is read with its type; text is a problem (`test_a_counter_that_is_not_a_number_is_a_problem_not_a_crash`) |
| R-5 | Info | A writer who also sets SQLite's counter back can hide cut records | **DOCUMENTED** (THREAT_MODEL.md T16): only the hash kept apart protects a backup |
| R-6 | Low (documents) | Hard links needed by backups and restores; side files when moving a store aside; "one writable state folder" | **FIXED** (DEPLOYMENT.md §2 and §6, RUNBOOK.md §13a) |

**Verdicts on the earlier fixes:**
- **Fixed:** A-F1 to A-F9 (A-F4 and A-F5 as text only); B-F1, B-F2 (no false positives), B-F4 (on NTFS),
  B-F5, B-F6, B-F10.
- **Incomplete until R-1:** B-F3.
- **Partly fixed:** B-F7 (R-5 is a residual); B-F8 (completed by R-2 and R-3).

The fixes of R-1 to R-6 were checked by tests and mutations (§15). They were not reviewed again by another
reviewer.

**Not a human review.** Model reviews do not replace a human penetration test or a reviewed threat model.

## 14. Remaining findings

| Class | Findings |
|---|---|
| Critical, High | **None** found by any reviewer |
| Medium | **None open.** Six were found: B-F1, B-F2, B-F3 and R-1 during the implementation, then FR-A1 and FR-C1 at the final review (§25). All six are fixed with tests; the last two were also rechecked independently |
| Low, open | **B-F9:** a backup on Windows takes its folder's access list, broad on this machine's drives (documented). **Template directives:** the systemd hardening (A-F5) and the nginx changes (A-F4) are unverified on a server. **Carried from T6:** R-2 (approval versions not in the audit record), R-3 (the consent wording), R-4 (no code rotation or kill switch), R-6, R-7, F5 (the seeder's retention) and C-1 (shared replay keys). **Final review (§25):** FR-B2 (a `.env` in the working directory changes strict settings), FR-D1 (`portal-verify --file` reads side files beside a backup), FR-D2 (an interruption just after a link leaves the placed file); Info FR-A6 and FR-B5 to FR-B9 |
| Residual or architectural limitations | **The SQLite trust boundary** (THREAT_MODEL.md T9): a file writer can change roles and rows consistently. **No authenticated backup** (T16): the hash kept apart is required and gives integrity against a trusted reference; authenticity of the producer is **BLOCKED** (D-Q44). **The session invariant between restores is probabilistic** (T21); it is certain with a new development secret. **The small-count inference limit** (T13, D-045 item 9). **A restore brings back the store as it was** (T21): later revocations are made again by a person |
| Company decision blockers | Hosting, domain and certificate (D-Q44, D-Q7); container (D-Q37); per-client limits and production identity (D-Q34, D-Q42); reference hardware (D-Q35); upstream weights (D-Q36); privacy, retention and backups (D-Q45); incident roles; an availability objective |
| Human security review pending | the threat model (PA-T7.1), a penetration test, a production identity assessment, and the notices (PA-T6.5) |

## 15. Regression and mutation tests

**New and changed tests:**
- `tests/unit/test_deployment.py`;
- `tests/integration/test_deployment_profiles.py`;
- `tests/unit/test_deployment_templates.py`;
- `tests/integration/test_portal_maintenance.py`;
- cases added to `tests/unit/test_api_middlewares.py`;
- the partner-page size test;
- the contract version pins (1.6.0) in three tests, and the version the tourist page shows
  (`test_demo_page_script.py`);
- the catalog version pin (`test_locales.py`: tourist catalogs 1.6.0).

No earlier test was weakened. The contract test lists `/v1/ready` as an addition. The first full run on the
final tree failed two existing tests, as they should: the page showed contract 1.6.0, and the new error code
`not_ready` had no sentence in the tourist catalogs (`test_every_error_the_service_can_send_has_a_sentence_in_every_language`).
The four tourist catalogs gained that sentence (version 1.6.0, 343 messages; the French, Spanish and Arabic
ones are drafts; LOCALIZATION.md §1.12), and the pins moved.

**After the final review:** the tests listed in §25 and the 59 mutations of §25.9 (58 killed, 1
equivalent).

**Mutations.** Each new safeguard was undone on a copy of the tree, and the tests that should catch it were
run:

The runner copies the final tree to a scratch folder, applies one mutation, and runs the five T7 test files
(baseline on the copy: 144 passed, 1 skipped). 41 mutations; **40 killed, 1 survived as equivalent**:

| Group | Mutations | Result |
|---|---|---|
| Profile rules (D1 to D10) | a strict profile runs the development identity, keeps a development secret, logs at DEBUG or fetches models online; production without a public host; the public host not checked; reserved names or an IP address accepted; `check_settings` ignores the profile; models taken as offline whatever `HF_HUB_OFFLINE` says | 10 killed |
| Service (S1 to S8) | a strict profile without its host guard; no HSTS in production; operator routes ignore the Host or the client; readiness turns a failure into a 500; two Host headers accepted; the profile's headers never added; `serve` in production forgets the public host | 8 killed |
| Store maintenance (M1 to M17) | an orphan guide blocks backups; an operator membership, cut last audit records, an organisation without records, a gap in one organisation's numbering or a guide on another organisation's itinerary passes; a restore keeps every session or moves them by the same 1; text in SQLite's counter crashes the check; a backup whose manifest failed is kept; the final step replaces what appeared meanwhile; a failure leaves the partial copy; a rollback journal beside the target is not refused; the hash kept apart or the manifest's hash is ignored; a store that fails its checks is backed up; the backup's rows are not compared with the manifest | 17 killed |
| Commands (C1 to C3) | a backup inside the repository allowed; the long-path prefix not removed; an operating-system error printed with its path | C1 and C3 killed. **C2 survived and is judged equivalent on this machine:** Python 3.13's `resolve` and `samefile` already accept the `\\?\` spelling, so the test sees no difference; the stripping stays as a defence |
| Templates (P1 to P3) | the proxy forwards `/v1/metrics`; the unit may open any network connection; the production example runs the development identity | 3 killed |

**How the set was made sound:**
- **Survivors became tests.** M5 and M14 survived a first round: `test_one_organisations_audit_numbering_with_a_gap_is_found` and `test_a_manifest_whose_rows_were_changed_is_refused` were added. M13 survived after its anchor was fixed: `test_a_store_that_fails_its_checks_is_refused_before_anything_is_copied` was added.
- **C3's test was strengthened.** It now asserts that the folder's name is absent, because Windows doubles the backslashes of a path in an error text.
- **Contamination found and removed.** C1 once left `reports/never-here.sqlite3` in the copy, which made C2 and C3 look killed. Each was run again on a fresh copy, which gave the results above.
- **M3 was re-anchored.** It now targets the `elif` it was meant to change.

Not tested by mutation: the nginx and systemd directives on a real server (only their text is tested), and
the commands' wording.

## 16. Full tests and coverage

This is the final run on the final, reviewed working tree (Windows 11, Python 3.13.9). Every row ran after the
last change to `src` and `tests`, and the source snapshot (§17) identifies that tree.

| Check | Command | Result |
|---|---|---|
| Lint and format | `ruff check .`, `ruff format --check .` | All checks passed; 290 files already formatted |
| Types | `mypy` (strict) | no issues in 246 source files |
| Layers | `lint-imports` | 5 contracts kept, 0 broken |
| **Tests** | `pytest --cov` | **1,938 passed, 15 skipped, 0 failed; coverage 91.38 %** (297.01 s) |
| Real-model | `EYE_OF_RA_RUN_MODEL_TESTS=1 HF_HUB_OFFLINE=1 pytest` on the five model files | 39 passed in 124.07 s |
| Contract | `openapi --check` | CURRENT, 29 paths, version 1.6.0 |
| Languages | `check-locales` | OK: tourist catalogs 1.6.0 (343 messages), portal 1.1.1 (202), guide 1.0.1 (45), lexicon 0.3.0 |
| Data | `validate-registry`, `validate-manifest` (0.2.0, 0.1.0), `check-corpus` | OK (3,517 and 1,091 records; 205 chunks; 90 questions) |
| Gate 3 | `gate3-report --check`, `--check-manifest` | CURRENT (`e5d25488958e`); CURRENT (10 files) |
| Answer audit | `answer-audit-package --check` | CURRENT (`6f3f3976bda8`); the audit DELEGATED / PENDING |
| Lock, audit | `uv lock --check`, `pip-audit` | 109 packages; no known vulnerabilities (the project itself is not on PyPI) |
| Weights | `model-provenance` | local bytes MATCH; upstream NOT VERIFIED (D-Q36) |
| Configuration | `check-config` | configuration ok (development profile, portal off) |
| Snapshot | `source-snapshot --out`, then `--check` | `a8074e43…`, 273 files: SAME |

**What the suite covers.** The frontend and Node tests (the page scripts run under Node.js), tenant
authorization, the QR guide lifecycle, consent and retention, security and deployment, and backup and
restore are all part of `pytest`.

**The skips (15).**
- Twelve need the real model; they ran separately above.
- Two need symbolic links, which Windows refuses without privilege.
- One is the POSIX permission test of a backup.

**Differences:**
- **From T6 on Windows** (1,828 passed, 14 skipped, about 91.3 %). T7 adds 111 tests:
  - `test_deployment.py`: 46;
  - `test_deployment_templates.py`: 13;
  - `test_deployment_profiles.py`: 9;
  - `test_portal_maintenance.py`: 41, one of them the POSIX skip;
  - one Host-guard case;
  - the partner-page size test.

  1,828 + 110 = 1,938 passed, and 14 + 1 = 15 skipped.
- **From the run before the final review** (1,920 passed, 91.33 %): 18 more maintenance tests, from FR-A1 to
  FR-A5, FR-C1 to FR-C4, FR-D3 and the M12 survivor.
  - Intermediate runs gave 1,931 and 1,937 as they were added.
  - The first full run of the implementation failed 2 existing tests, rightly (§15).
- **Linux CI** (T6: 1,830 passed, 12 skipped, 91.28 %). Linux runs the two symbolic-link tests and the POSIX
  one. If every new test passes there, CI would show 1,941 passed and 12 skipped. **This is an estimate:**
  the actual counts come from the CI run after the push.
- **Coverage.** The new modules are covered by their own tests:
  - `domain/deployment.py`, `interfaces/cli_deploy.py` and `config/settings.py`: 100 %;
  - `adapters/portal_maintenance.py`: 93.2 %, the lines left being failure branches;
  - `interfaces/api.py`: 98.1 %, `interfaces/api_errors.py`: 99.7 %, `interfaces/cli_portal.py`: 90.5 %.

  In total, 17,049 statements and 4,336 branches: 91.38 %.
- **Real-model wall time** was 124.07 s here, against 130.80 to 274.98 s in earlier runs, for the same 39
  tests on the same laptop. It is not a performance figure.

## 17. Research and snapshot integrity

- **Research assets untouched.** No research data, test or holdout image, model weight, threshold,
  calibration, benchmark, preregistration, ledger, historical report or protected manifest was changed. The
  test split and the holdout were not read: the load test used calibration photographs, the drill a synthetic
  store.
- **Research checks current.** `gate3-report --check`, `--check-manifest`, `answer-audit-package --check`,
  `validate-manifest` (0.2.0, 0.1.0) and `check-corpus` (§16).
- **This milestone's snapshot.** `reports/product_t7_source_snapshot.json` records the final, reviewed tree (written again after the final review, before it was ever committed): source fingerprint `a8074e432c259db341fc4ee00e448b3cda7646526b28f21b492549681f5e07f8`, 273 files, base commit `fa2da4f` (the base, not the code that ran: the tree is uncommitted). `source-snapshot --check` on it: SAME. To be checked again on the commit that finally holds the work.
- **Earlier snapshots.** The T6 v2 snapshot now reports DIFFERENT by design (T7 changed `src`, `tests` and
  `pyproject.toml`). Neither it nor any earlier snapshot was overwritten.

## 18. Protected historical assets

Checked read-only against the T6 commit `fa2da4f` (2026-11-18 10:35:06 +02:00), after the final run:

- **Tracked research files.** `git diff` names no tracked file under `data/` or `reports/`. Under `contracts/`,
  only `openapi-v1.json` changed, regenerated for 1.6.0 (additions only).
- **Gate 3 is immutable.**
  - `milestone_09_gate3_eval.json` (`e5d25488958e`), the preregistration (`7c1e15aae33c`) and the test-access
    ledger (`e3f870bd0126`) are unchanged.
  - `gate3-report --check` and `--check-manifest` report CURRENT.
  - The ledger has no new entry: no command used the test split.
- **Git-ignored stores.**
  - `data/store` (images): 0 files written since the T6 commit.
  - `artifacts`: 33 files in six new folders `gate3/gate3-rehearsal-val-20261118T…Z/`. These are the smoke
    rehearsals on **validation** images that the real-model runs write (`test_gate3_cli.py`); one folder is
    partial, from the run the end of a session interrupted.
  - 46 such folders exist from earlier runs.
  - They are build outputs, not results. Nothing existing was overwritten, and none is staged (git ignores
    `artifacts/`).
- **Weights, thresholds, calibration.** Unchanged. `model-provenance` reports that the local bytes MATCH the
  recorded checksum. No calibration, threshold, benchmark or preregistration file is in the diff.
- **The test split and the holdout.** No T7 source line reads them. The only new "test" in the changed
  source is the name of the `test` deployment profile. The load tests used calibration photographs.
- **Evaluation files and snapshots.** None was overwritten. The T6 v2 snapshot reports DIFFERENT, by design:
  T7 changed `src`, `tests` and `pyproject.toml`.
- **The unrelated root file.** The 4,916-byte file at the repository root was not opened, changed or staged.

## 19. T7 product acceptance mapping

| Label | Criterion | Status |
|---|---|---|
| PA-T7.1 | Threat model reviewed | **NOT MET**: THREAT_MODEL.md written and model-reviewed (§13); human review **PENDING** |
| PA-T7.2 | pip-audit and an image scan without known high-severity vulnerabilities | **PARTLY MET**: pip-audit clean (§12); the image scan **BLOCKED**: no image exists (D-Q37, D-Q7) |
| PA-T7.3 | Load test meeting NFR-3 and AC-15 on the target | **BLOCKED** (no target, D-Q35, D-Q44). On this machine AC-15 is met and NFR-3 is **not** met (§11); T6's code misses it alike (§25.7) |
| PA-T7.4 | A restore drill completes | **MET on this machine**, for the partner store on synthetic data (run again on the final code, §25.6). Not proof of production recovery; backup encryption and retention are D-Q44 and D-Q45 |
| PA-T7.5 | Seven days in staging within the agreed availability objective | **BLOCKED**: no staging host, and no availability objective agreed. The `staging` profile is a loopback simulation only |
| — | Scope: hosting, container, TLS, authentication and rate limits, secrets, backups, monitoring and incident response, model provenance | Templates and contracts for hosting and TLS; the container BLOCKED; authentication and per-client limits **Decision** (D-Q34); secrets (none needed in production) and backups **implemented**; monitoring implemented locally; incident response drafted (DEPLOYMENT.md §7, roles **Decision**); upstream provenance **Decision** (D-Q36) |

**T7 is NOT PASSED.** Nothing here is production readiness or release authorization.

## 20. Open owner and company decisions

- **Hosting and infrastructure:**
  - D-Q7 and D-Q44 (hosting, region, residency);
  - D-Q37 (container images and index);
  - D-Q35 (reference hardware).
- **Identity:** D-Q34 (authentication, per-client limits) and D-Q42 (business identity, a store with its own
  access control).
- **Privacy:** D-Q45 (consent, retention, processor, the inference limit, backup retention).
- **Provenance:** D-Q36 (upstream weights).
- **The incident roles** and the availability objective.
- **Decision records:** D-044, D-045 and D-046 stay **Proposed**.

## 21. Product and research gate statuses

**Product:**
- P1 **NOT PASSED**, P2 **NOT PASSED**, P3 **NOT REACHED**;
- T5, T6 and T7 **NOT PASSED**.

**Research, unchanged:**
- AC-1 partly met, AC-4 not met;
- AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING;
- Gate B OPEN, Gate 2's independent evaluation OPEN, Gate 3 NOT PASSED;
- AC-15 PENDING (D-Q35), AC-16 NOT MET (D-Q31), AC-18 NOT MET, NFR-3 NOT MET, Gate 4 NOT PASSED.

**Release blockers of T2 to T6, all still open:**
- answers in the visitor's language;
- a screen-reader pass and real-device checks;
- a map and dated visiting facts (D-Q43);
- production identity (D-Q34, D-Q42);
- the SQLite trust boundary;
- the inference limit and retention (D-Q45);
- the reviewed notices (PA-T6.5);
- public hosting (D-Q44).

## 22. Changed-file inventory

17 new and 29 modified files (`git status`; `git diff --numstat` against `fa2da4f`), after the final review; the closeout added no file to the inventory:

| Status | File | Lines |
|---|---|---|
| new | `DEPLOYMENT.md` | 305 |
| new | `THREAT_MODEL.md` | 104 |
| new | `deploy/env/production.env.example` | 19 |
| new | `deploy/env/staging.env.example` | 11 |
| new | `deploy/nginx/eye-of-ra-proxy.conf.template` | 18 |
| new | `deploy/nginx/eye-of-ra.conf.template` | 107 |
| new | `deploy/systemd/eye-of-ra.service.template` | 75 |
| new | `reports/product_t7_license_inventory.json` | 977 |
| new | `reports/product_t7_production_infrastructure.md` | 1007 |
| new | `reports/product_t7_source_snapshot.json` | 291 |
| new | `src/eye_of_ra/adapters/portal_maintenance.py` | 540 |
| new | `src/eye_of_ra/domain/deployment.py` | 139 |
| new | `src/eye_of_ra/interfaces/cli_deploy.py` | 60 |
| new | `tests/integration/test_deployment_profiles.py` | 271 |
| new | `tests/integration/test_portal_maintenance.py` | 895 |
| new | `tests/unit/test_deployment.py` | 194 |
| new | `tests/unit/test_deployment_templates.py` | 168 |
| modified | `ARCHITECTURE.md` | +4 / -1 |
| modified | `CLAUDE.md` | +3 / -3 |
| modified | `DECISIONS.md` | +30 / -1 |
| modified | `IMPLEMENTATION_STATUS.md` | +12 / -2 |
| modified | `LOCALIZATION.md` | +2 / -1 |
| modified | `PRODUCT_STATUS.md` | +17 / -2 |
| modified | `README.md` | +6 / -3 |
| modified | `RUNBOOK.md` | +61 / -0 |
| modified | `contracts/openapi-v1.json` | +92 / -2 |
| modified | `pyproject.toml` | +1 / -0 |
| modified | `src/eye_of_ra/adapters/portal_store.py` | +10 / -0 |
| modified | `src/eye_of_ra/config/settings.py` | +26 / -0 |
| modified | `src/eye_of_ra/interfaces/api.py` | +121 / -5 |
| modified | `src/eye_of_ra/interfaces/api_errors.py` | +18 / -5 |
| modified | `src/eye_of_ra/interfaces/cli.py` | +2 / -0 |
| modified | `src/eye_of_ra/interfaces/cli_portal.py` | +145 / -2 |
| modified | `src/eye_of_ra/interfaces/cli_slice.py` | +14 / -1 |
| modified | `src/eye_of_ra/interfaces/composition.py` | +26 / -3 |
| modified | `src/eye_of_ra/interfaces/static/locales/ar.json` | +2 / -1 |
| modified | `src/eye_of_ra/interfaces/static/locales/en.json` | +2 / -1 |
| modified | `src/eye_of_ra/interfaces/static/locales/es.json` | +2 / -1 |
| modified | `src/eye_of_ra/interfaces/static/locales/fr.json` | +2 / -1 |
| modified | `tests/integration/test_api_service.py` | +1 / -1 |
| modified | `tests/integration/test_demo_page_script.py` | +1 / -1 |
| modified | `tests/integration/test_demo_real.py` | +1 / -1 |
| modified | `tests/integration/test_openapi_contract.py` | +3 / -1 |
| modified | `tests/integration/test_page_portal.py` | +10 / -0 |
| modified | `tests/unit/test_api_middlewares.py` | +15 / -0 |
| modified | `tests/unit/test_locales.py` | +1 / -1 |

Not in the inventory:
- the 4,916-byte unrelated root file, untracked and never opened;
- deletions: none;
- scratch scripts, logs, drill stores, probes and build outputs, kept in the session's scratch folder
  outside the repository;
- the validation rehearsal folders under `artifacts/`, which git ignores.

## 23. Git working-tree status

- Branch `main`, HEAD `fa2da4f2e0dbad13716a2754f25536eec1959c3d`, the same as `origin/main` and the remote's `main`, at the time of this
  report: nothing committed or pushed before the closeout.
- 29 modified and 17 untracked T7 files, plus the unrelated root file; nothing staged.
- No reset, clean, stash, amend, rebase or force-push. No branch, tag or remote was created.
- The closeout commit, its push and its CI run come after this report and are reported outside it.

## 24. Readiness

- **The final independent review is done** (§25). No Critical or High was found. The two Medium findings
  are fixed, regression-tested and independently rechecked.
- **The restricted closeout's conditions** are recorded in §25.11.
- **T7 is NOT PASSED** (§19):
  - PA-T7.1 needs a human review of the threat model;
  - PA-T7.2's image scan, PA-T7.3 and PA-T7.5 are BLOCKED on company decisions and infrastructure;
  - PA-T7.4 is met only on this machine, on a synthetic store.
- **Not claimed:**
  - production readiness, a release or public-hosting authorization;
  - a penetration test, or a model review standing in for one;
  - legal, privacy or retention approval;
  - capacity, cost or availability figures for any real deployment.
- **Not done, as the briefs said:** no deployment, cloud resource, provider, real account, public QR link,
  Strelitzia change or T8 work.

## 25. Final independent review and closeout (2026-11-18)

The owner's closeout brief authorized:
- a final independent review;
- then, if the conditions hold, a restricted commit, a normal push and the CI check.

This review's finding IDs are kept apart from the implementation reviews' (A-F#, B-F#, R-#):
- **FR-A#**: backup and restore;
- **FR-B#**: deployment;
- **FR-C#**: recheck of FR-A's fixes;
- **FR-D#**: recheck of FR-C's fixes.

**Reviewers.**
- Four fresh model reviewers, none of whom wrote the code under review or reviewed it before:
  - FR-A reviewed backup and restore;
  - FR-B reviewed profiles, configuration and templates;
  - FR-C rechecked FR-A's fixes, with real process kills;
  - FR-D rechecked the in-memory redesign that fixed FR-C's findings.
- All four were read-only on the repository, used synthetic stores and probes in the session's scratch folder,
  and bound loopback only.
- **These are model reviews: not a human security review, and not a penetration test.**

### 25.1 Backup and restore (reviewer FR-A)

FR-A rechecked the four earlier Medium findings:

| Earlier finding | Verdict |
|---|---|
| B-F1: an orphaned guide blocked backups | **Holds**: a note; backup and restore succeed with identical tables |
| B-F2: a forged manifest restored privilege changes | **Partly held**: only with `--sha256`, which was optional. A forgery could restore an account made platform operator: FR-A1 |
| B-F3: a restore undid revocations | **Holds for tokens**: every old or revoked token gets 401. The revocations themselves come back: T21, re-applied by a person |
| R-1: session-version collisions | **Holds, with high probability, not as a certainty** (25.4) |

FR-A's own findings:

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| FR-A1 | **Medium** | Without `--sha256`, a backup and a manifest forged together restored privilege changes (outsider made operator, viewer made admin, outsider enrolled), and new tokens got the escalation | **FIXED**: the hash kept apart is required (`portal-restore --sha256`; `restore_store(..., expected_sha256)`), 64 hex digits. Tests: `test_a_restore_needs_the_hash_kept_apart_from_the_backup`, `test_a_backup_and_its_manifest_forged_together_are_refused_by_the_hash_kept_apart` |
| FR-A2 | Low (on the invariant) | A restore killed after the copy, or inside the session transaction, left `.restoring` with the old session versions. Moved into place by hand, an old token worked again | **FIXED**, first by marking the on-disk copy, then by the in-memory design (25.3). The restored image is written with schema version `INCOMPLETE_VERSION` until its last four-byte write, and its sessions are already ended. Test: `test_an_interrupted_restore_never_leaves_an_earlier_session_usable` (three stages) |
| FR-A3 | Low | At `session_version` 2^63−1 a user could no longer be suspended | **FIXED**: a version above 2^62 is a problem, and a restore that would pass it is refused with nothing left (`test_a_session_version_beyond_the_safe_range_is_refused`). Residual: the suspension's uncaught `IntegrityError` at 2^63−1 needs a direct file write, which the check reports |
| FR-A4 | Low | A failure while writing the manifest left a truncated manifest and blocked the retry | **FIXED**: written under a partial name and linked; on any interruption neither file is kept (`test_a_manifest_that_fails_while_it_is_written_leaves_nothing`) |
| FR-A5 | Low (needs write access to the target folder) | A `-wal` planted after the first checks was read into the placed store | **FIXED**: side files are checked again just before the link (`test_a_side_file_that_appears_before_the_copy_is_placed_is_refused`). Races that remain need a writer of the folder (boundary d): the instant between that check and the link, and the time before the service first opens the store |
| FR-A6 | Info | A partial name that cannot be removed after the link stays as a second name of the store | **OPEN** (documented: delete the leftover) |
| FR-A7 | Info | `verify_store` creates empty side files beside a write-ahead-log store | **DOCUMENTED**; the next write removes them |
| FR-A8 | Info | On Windows a backup takes its folder's access list | Already B-F9, documented |

### 25.2 Deployment and configuration (reviewer FR-B)

FR-B's results:
- **Configuration.** 29 environment cases against 7 commands. Every insecure strict configuration exited 2
  before any work, and nothing fell back to the development identity.
- **Host smuggling refused:** duplicate or empty Host, NUL, obs-fold, IPv6 and decimal spellings.
- **Operator routes** stayed 404 through the proxy shape.
- **`serve`** refused every non-loopback bind.
- **Logs** carried no token, guest code or path.

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| FR-B1 | Low | The nginx template said it wrote no access log, but its default servers inherit the global log, and `limit_req` refusals reach the error log with the client address | **FIXED**: `access_log off;` in every server; the claim reworded (the error log's level and retention are D-Q45). The test counts four servers |
| FR-B2 | Low | A `.env` in the working directory changes settings in a strict profile; the profile's rules still apply to the result | **OPEN**: listed for D-046; `check-config` does not report it |
| FR-B3 | Low | The proxy timed out (75 s) before the service's own limits (30 s + 60 s) | **FIXED**: 100 s, and a test compares it with the settings |
| FR-B4 | Low | A refused configuration would restart every 5 s, indefinitely | **FIXED**: `RestartPreventExitStatus=2`, `StartLimitIntervalSec=300`, `StartLimitBurst=5` (tested as text) |
| FR-B5 | Info | `serve --host localhost` is resolved by the hosts file at bind time | **OPEN** |
| FR-B6 | Info | `deployment_facts` relies on validated settings; `model_construct` could bypass the normalisation, though no entry point does | **OPEN** |
| FR-B7 | Info | Names that public DNS resolves to loopback, and `.svc` and `.example`, are accepted as a public host. This is harmless: the operator check uses literal names | **OPEN** |
| FR-B8 | Info | With the portal off, the app still serves `/portal`, `/guide` and their assets; only nginx hides them | **OPEN**: listed for T8 |
| FR-B9 | Info | The nginx `{{PUBLIC_HOST}}` and `EYE_OF_RA_PUBLIC_HOST` are filled separately | **OPEN**: a render step is a deployment decision |

**Not validated on a server:**
- `nginx -t`, virtual-server selection, URI normalisation;
- `systemd-analyze`, the system call filter with PyTorch, `IPAddressDeny`, the restart behaviour.

### 25.3 The recheck of FR-A's fixes (reviewer FR-C) and the in-memory redesign

FR-C killed restores for real (TerminateProcess) at 11 points and planted side files at every reachable
moment.

**FR-C's verdicts on FR-A's fixes:**
- FR-A1, FR-A3 and FR-A5: **hold**.
- FR-A2 and FR-A4: **partly hold**, through FR-C3 and FR-C4 below.

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| FR-C1 | **Medium** | A forged `-wal` planted beside `<backup>.partial` while `portal-backup` ran was folded into the backup, and the printed hash vouched for it. Restored with that hash, the outsider reached the operator routes (200) | **FIXED** by the redesign below. Tests: `test_a_write_ahead_log_planted_beside_a_backup_being_written_is_never_read` (it kills the mutation that reopens the partial with SQLite on its own) and `test_no_sqlite_connection_opens_a_partial_file` |
| FR-C2 | Low (boundary d) | Side files planted beside `<target>.restoring` were read into the restored copy | **FIXED** by the redesign (the same structural test) |
| FR-C3 | Low | A kill during the on-disk COMMIT (1 in 40 tries) left a file correct only together with its hot journal. Moved alone, 13 of 13 old tokens were accepted | **FIXED** by the redesign: there is no transaction on disk, and the sessions are ended before anything is written |
| FR-C4 | Info | An interrupt after the manifest was placed left a manifest with no backup (this fails closed) | **FIXED**: the manifest is recognised by its stat (`test_a_manifest_interrupted_once_it_is_in_place_is_not_kept`) |
| FR-C5 | Info (documents) | "Never a usable store" was untrue after COMMIT. The session guarantee was stated as certain for two restores of the same backup | **FIXED** in the docstrings, DEPLOYMENT.md §6, RUNBOOK §13a and THREAT_MODEL T21 |

**The redesign.** Backup and restore work on images in memory:
- **Backup.** SQLite's online backup goes from the live store (read only) into `:memory:` and is checked
  there. Its image is written once into the partial file, fsynced and read back. The printed SHA-256 is that
  of the image made in memory.
- **Restore.** The backup's bytes are read once and hashed. In memory: `deserialize`, then the exact schema,
  then the sessions ended in one transaction, then every check and the rows. The image is written once, marked
  as incomplete, fsynced and read back. The last four-byte write gives the schema version.
- **The invariant.** No SQLite connection opens a partial file, the backup during a restore, or the restored
  store before it is placed.
- **Leftovers.** A copy an interrupted restore leaves is empty, marked as incomplete (refused by every
  program), or a complete restore whose sessions are all ended.
- **Test helper.** `test_a_copy_not_written_as_it_was_made_is_not_kept` covers the read-back.

**The recheck of the redesign (reviewer FR-D).** FR-C1 to FR-C4 hold, and so do FR-A1, FR-A3 and FR-A5:
- **FR-C1.** A forged `-wal` and a hot `-journal`, each first shown to work against a plain copy, were planted
  at 7 points beside `<backup>.partial` and beside the backup.
  - 14 of 14 backups were clean: the printed hash equals the image and the file, the outsider is no operator,
    and the operator route gives 403 after a restore.
  - 0 forged-in observations.
- **FR-C2.** 16 of 16 plants beside `.restoring` were not read. A plant beside the target after the last
  check is read by the service: the race that `_place` and DEPLOYMENT §6 state (T9).
- **FR-C3.**
  - Real kills at 19 points, and torn writes emulated at six prefix lengths: every leftover is empty, marked
    as incomplete (refused), or a complete restore with no session from before.
  - 100 timed kills on a 150,008-user store (17.7 MB): 0 of 5 old tokens accepted on every leftover.
- **FR-C4.** Nothing is left after an interrupt at or after the manifest's link.
- **The restored store.**
  - The header bytes are right (backup 1/1; restored 2/2, `user_version` 2, page count matching), and
    `journal_mode` reads `wal`.
  - It works through the service with new tokens (200, 201).
  - 400 fuzzed images given their own hash: no crash and no leftover.
- **Memory.** A backup peaks at about 3.3× the store, a restore at about 4.4× the backup (35 MB store).
  Stores near 1 GiB, SQLite's limit for a deserialized database, are UNTESTED.

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| FR-D1 | Low | `portal-verify --file` opens a backup with SQLite, which reads a `-wal` or `-journal` beside it: a forged log made the check report content the bytes do not hold. A restore is unaffected | **DOCUMENTED** (RUNBOOK §13a: keep nothing beside a backup; the restore's hash check is what counts); **OPEN** |
| FR-D2 | Low | An interruption just after a link leaves the placed file: a backup without its manifest (a restore refuses it), or a complete restore the command did not report | **DOCUMENTED** (DEPLOYMENT §6, RUNBOOK §13a); **OPEN** |
| FR-D3 | Info | A schema in invalid UTF-8 escaped as an error (exit 2) instead of a refusal (exit 1); nothing was left | **FIXED**: a value that cannot be decoded is a refusal (`test_a_backup_that_cannot_be_decoded_is_refused_not_a_crash`; mutation N15 killed) |
| FR-D4 | Info (documents) | DEPLOYMENT §6 left out the race between the last side-file check and the link, and "refused by every program" meant this service's programs | **FIXED** in DEPLOYMENT §6, THREAT_MODEL T21 and the module docstrings |

No Critical, High or Medium finding remains open from the final review.

### 25.4 Revoked-token non-revival

**The design.** Development tokens carry the user's session version. A restore moves every version by one
random offset in [2^32, 2^48), drawn anew for each restore.

**The guarantee.**
- **Certain** against the store the backup came from and its later states, as long as there are fewer than
  2^32 status changes after the backup.
- **Overwhelmingly likely, not certain,** between two restores, two restores of the same backup included. A
  pair collides with probability at most (k_a + k_b + 1)/(2^48 − 2^32), where k is the number of status changes
  after each; for example about 3.6·10^-7 over 1,000 restores with 100 changes each.
- A revived token must also be unexpired: 60 minutes by default, 480 at most.
- Changing the development secret after a restore makes it certain (RUNBOOK §13a).
- The limit is recorded in THREAT_MODEL.md T21.
- A deterministic design (a random store epoch carried in tokens) would need a schema and token change; it was
  not made.

**Evidence** (probes of FR-A and FR-C, the tests, and the drill below):

| Case | Observed |
|---|---|
| Token issued before the backup | 401 in the store's check and through the API |
| Membership removed or user suspended on the live store after the backup; then restore | the old token 401 |
| Suspended and reactivated (versions up, then back); then restore | 401 |
| Token issued on the live store after the backup, before the restore | 401 |
| Every version from 1 to v+64 for every user, against a restored store | 0 accepted |
| Service rebuilt 3 times over a restored store | same codes each time |
| 12 restores of one backup, crossed (FR-A); 8, crossed (FR-C) | 0 of 1,056; 0 of 448 accepted |
| Backup of a restored store, then restored | 0 of 12; 0 of 8 accepted |
| The original backup restored again after everything above | 0 of 80 accepted |
| Retry after a wrong reference, or after a failure at placement | nothing left; 401 |
| Real kills outside the on-disk COMMIT of the earlier design | leftovers refused, or 401 |
| Real kill during that COMMIT, leftover moved alone (FR-C3) | 13 of 13 accepted **before the redesign**; the redesign has no on-disk transaction |
| A forged backup plus manifest | refused by the hash kept apart (FR-A1) |
| A forged `-wal` planted while a backup is written | **before the redesign:** folded in (FR-C1); **after:** never read (test) |
| The drill below: old, live + 1, and cross-restore tokens | 8 of 8 refused |

### 25.5 What the hash kept apart protects, and what it does not

- **(a) Corruption detection.** The manifest's SHA-256 and `integrity_check` catch accidental damage to
  either file.
- **(b) Integrity against a trusted reference.** The SHA-256 that `portal-backup` printed, computed over the
  image made in memory, must be given to `portal-restore`. Every change to the backup is refused, including one
  made consistently with its manifest. The reference is only as trustworthy as the place it is kept: away from
  the backup's folder.
- **(c) Authenticity of the producer: none.** Nothing signs a backup, and no claim of cryptographic
  authenticity is made. An authenticated backup needs a key outside the store: a production requirement,
  **BLOCKED** (D-Q44).
- **(d) File-system access control assumed.** The backup, target and store folders are writable only by the
  operator and the service. On Windows they inherit the folder's access list (B-F9). A writer of the live
  store's folder can still change the store itself (T9).

### 25.6 The restore drill on the final code (PA-T7.4)

The drill ran on a copy of the T6 smoke store (2 organisations, 5 users, 4 memberships, 14 audit records,
2 guides, 41 figures), with a fresh synthetic development secret; the store holds no secret.

| Step | Result |
|---|---|
| `portal-verify` (source) | RESULT: OK (1.06 s, mostly Python start-up) |
| `portal-backup` | written and verified, 110,592 bytes (0.94 s) |
| `portal-restore` without `--sha256` | refused, exit 2: the argument is required |
| `portal-restore --sha256 000…` | refused, exit 1: "the backup does not match the SHA-256 kept apart from it"; nothing left |
| `portal-restore --sha256 <printed>` | restored and verified (0.92 s); `portal-verify` OK |
| `portal-restore` again | refused: `portal.sqlite3 already exists; nothing is overwritten` |
| A second restore of the same backup, elsewhere | restored (0.93 s) |
| Tables | identical row for row, except `users.session_version`: one offset per restore, in [2^32, 2^48), different between the two restores |
| Served again | old, live + 1 and cross-restore tokens: 401 (8 of 8). With new tokens, the administrators' answers equal the source's for both organisations; the preview guide 200 and the withdrawn one 410, as on the source |

The `-wal` and `-shm` beside the restored store came from `portal-verify`'s read-only check of a WAL store
(FR-A7). The restore itself leaves only the store (tested). This drill is local and synthetic: **not proof of
production recovery**.

### 25.7 NFR-3: an existing capacity limit, not a T7 regression

**Threshold.** NFR-3 (provisional, D-Q4): five concurrent requests with p95 no worse than 2× the
single-request p95.

**Method.**
- The T6 code (`git archive fa2da4f`) against the T7 tree, in alternating rounds.
- Each round started a loopback `serve` (development profile, portal off, models offline) and ran the
  unchanged `tests/service_load.py`: 40 requests per level, 20 calibration photographs (never `test` or
  holdout), levels 1 and 5.
- All 640 requests answered 200.

| Round | Contract | Recognition p95, 1 → 5 clients | Ratio | Full answer p95, 1 → 5 clients | Ratio |
|---|---|---|---|---|---|
| T6 | 1.5.0 | 0.143 → 0.360 s | 2.52 | 0.244 → 0.549 s | 2.25 |
| T7 | 1.6.0 | 0.135 → 0.407 s | 3.01 | 0.260 → 0.599 s | 2.30 |
| T6 | 1.5.0 | 0.140 → 0.374 s | 2.67 | 0.264 → 0.547 s | 2.07 |
| T7 | 1.6.0 | 0.140 → 0.389 s | 2.78 | 0.258 → 0.565 s | 2.19 |

- **T6 misses NFR-3 as T7 does,** and Milestone 11 recorded the same. Two processing slots run a CPU-bound
  model, so five clients queue.
- **The single-client p95 is equal.**
- **The five-client difference is within the run-to-run spread.** T7's five-client p95 is 0.389–0.407 s
  against T6's 0.360–0.374 s. A p95 here is the 39th of 40 samples, and T7 changed nothing on the
  recognition path.
- **No correction was made.** The processing slots are capped at two by design (a resource limit), and NFR-3
  cannot be met without changing that. NFR-3 stays **NOT MET**, an outstanding performance blocker.
- **The absolute values differ from §11's run** (0.291 and 1.002 s): the same machine in another state.
- **Memory is not reported for this run.** The venv launcher's process id hides the server's working set.

### 25.8 The surviving mutant C2

C2 removes the stripping of the `\\?\` long-path prefix in `cli_portal._same_place`. It was probed over 19
spellings: long-path, device namespace `\\.\`, admin shares `\\localhost\E$` and `\\127.0.0.1\E$`,
`\\?\UNC\…`, case, `..`, `.`, forward slashes, and paths under `artifacts`, inside and outside the repository.
The shipped function and the mutant agree on every one, and the repository check gives the right verdict for
each.

The invariant, that a backup inside the repository is refused however it is spelled, is enforced by `resolve`
and `samefile` comparing files, and the long-path test exercises it. The mutant is **unobservable on this
runtime** (Windows 11, Python 3.13.9) and masks no untested invariant. The stripping stays as a defence.

### 25.9 Mutations on the final tree

**The final set: 59 mutations.**
- The 41 of §15, with the anchors moved by the fixes updated (M7, M11, M14, M16).
- N1 to N15 for FR-A1 to FR-A5, FR-C1 to FR-C4 and FR-D3: the reference required, the mark and the last write, the
  schema checked first, the ceiling, the manifest partial and its identity, side files, SQLite reopening a
  partial (backup N11, restore N12), the read-back, and an undecodable schema (N15).
- P4 to P6 for FR-B1, FR-B3 and FR-B4.

**C1 ran last,** so the file it leaves in the copy could not affect any other mutation.

**Runs.**
- **The first run (54 mutations, before the redesign):** 52 killed.
  - **M12 survived** (the manifest's own hash ignored). With the reference required, the manifest's hash still
    checks that the manifest describes this backup. `test_a_manifest_that_describes_another_file_is_refused`
    was added, and M12 was killed.
- **After the redesign (58):** 56 killed. M7's anchor had moved; with it updated, M7 was killed. N15 was added
  with FR-D3's fix and killed.
- **Final: 58 killed, 1 equivalent (C2).**

### 25.10 Verification on the final reviewed tree

§16 holds the final run on this reviewed tree, with the differences from T6 and from the runs before.

### 25.11 Closeout conditions

The conditions of the closeout brief, checked before staging:

- **Security findings.** No Critical or High was found. The final review's two Medium findings (FR-A1,
  FR-C1) are fixed, regression-tested, and rechecked by reviewers who did not write the fixes (FR-C, FR-D).
  No Medium remains open.
- **The restore-token invariant.**
  - No earlier or revoked token was accepted in any restore history the reviewers and tests tried (25.4).
  - Between restores, the guarantee is probabilistic, as THREAT_MODEL.md T21 states, and certain with a new
    development secret. The design is not claimed to guarantee more.
- **The final tests pass** (§16).
- **The change inventory** (§22) is T7's 17 new and 29 modified files. The closeout changed files within it
  and added none.
- **External blockers stay documented** (§19, §20). D-044, D-045 and D-046 stay **Proposed**; D-Q7, D-Q34,
  D-Q35, D-Q36, D-Q37, D-Q42, D-Q44 and D-Q45 stay **OPEN**.

The commit, the push and the CI result come after this report and are reported outside it.
