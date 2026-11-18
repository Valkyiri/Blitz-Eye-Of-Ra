# Blitz: Eye of Ra — Threat Model

**Status.** Tourism product T7, D-046 (Proposed). This is a model-reviewed draft (T7 report §13). PRODUCT_SPEC.md
T7 asks for a *reviewed* threat model; a human security review has not happened, so that criterion is **NOT
MET** (DELEGATED / PENDING). Nothing here is production approval.

**Scope.** The service as it exists at T7:
- the tourist service: recognition, answers, discovery, the pages;
- the development-only partner portal and guest guides;
- the operator's commands;
- the deployment templates under `deploy/`.

It covers a deployment *shape* (one host, a TLS reverse proxy in front of a loopback service), not a deployed
system: no host, domain, identity provider or container exists (D-Q7, D-Q34, D-Q37, D-Q42, D-Q44 OPEN).

## 1. Assets

| Asset | Where | Why it matters |
|---|---|---|
| Visitors' photographs and questions | memory only, per request | Personal data in transit; never stored (NFR-5) |
| Research assets: encoder weights, gallery, calibration, manifests, corpus, test split and holdout, ledger | `artifacts/`, `data/`, the model cache | Integrity of every answer; the frozen research record (D-033) |
| The partner portal's store: organisations, members, roles, itineraries, links, guides, audit log, guest figures | one SQLite file | Tenant isolation; audit integrity; aggregate figures of guests |
| Development secret and tokens | the environment of a development run | Grant portal access; never used in staging or production |
| Configuration | environment variables, `.env`, the deployment environment file | Decides what runs and whether the strict rules apply |
| Backups of the portal store | operator-chosen files with a manifest | Hold everything the store holds, unencrypted |
| Logs and metrics | the service's output | May reveal behaviour; must not hold personal data or secrets |

## 2. Actors

- **Anonymous visitor**: uses the tourist page and the API through the proxy.
- **Anonymous guest**: opens a guest guide by its code (development preview on this machine only).
- **Partner member**: administrator, editor or viewer, with the development identity only.
- **Platform operator**: a portal role without content access; also the person running the commands.
- **Host administrator**: controls the machine, the files and the configuration.
- **Network attacker**: on the path to the host.
- **Malicious website**: tries to make a visitor's browser act on the service (CSRF, DNS rebinding, framing).
- **Local process with file access**: can write the store file directly.

## 3. Trust boundaries

1. **Internet → TLS proxy.** The `deploy/nginx` template:
   - TLS 1.2 and 1.3 only, for one server name;
   - other names refused;
   - plain HTTP only redirected;
   - placeholder per-client rate limits (D-Q34);
   - operator, portal and guide routes not forwarded.
2. **Proxy → service.** Loopback HTTP on the same host:
   - the service listens on 127.0.0.1 only (D-038);
   - it accepts the loopback names and the one configured public host;
   - in production it adds HSTS.
3. **Service → partner store.** SQLite on the local file system:
   - tenancy is enforced in the store's own transactions;
   - the schema is compared in full before every transaction.
4. **Operator → commands.** Same machine and user; the commands are not reachable over HTTP.
5. **Development → production.** The profile rules (`domain/deployment.py`) make staging and production
   refuse the development identity, its secret, debug logging and online model loading.

## 4. Threats and mitigations

Statuses: **M** = mitigated and tested; **P** = partly mitigated; **O** = open; **B** = blocked on a decision.

| # | Threat | Boundary | Mitigation (where tested) | Status |
|---|---|---|---|---|
| T1 | Production runs the development identity (fallback, misconfiguration) | 5 | Strict profiles refuse `portal_identity=fake` and any development secret in every command and in `create_app`; no fallback (`test_deployment.py`, `test_deployment_profiles.py`) | M |
| T2 | The service answers another host name (DNS rebinding, host header attacks) | 2 | Host guard: loopback names plus the configured public host, whole header parsed (T6 R-1); strict profiles cannot be built without it | M |
| T3 | Operator routes (`/v1/metrics`, `/v1/ready`) reached through the proxy, which connects from loopback | 1, 2 | In staging and production they need a loopback `Host`; the proxy template does not forward them (`test_deployment_profiles.py`, `test_deployment_templates.py`) | M |
| T4 | Downgrade to HTTP, cookie-less session theft | 1 | TLS-only template, HSTS from the service in production, no cookie anywhere (T5) | P: TLS not verified on a server |
| T5 | Cross-site requests (CSRF) from a malicious page | 2 | `Sec-Fetch-Site` and `Origin` checks on uploads, portal changes and guest events; no cookie or ambient credential | M |
| T6 | Framing, clickjacking, script injection | 2 | CSP `default-src 'none'`, `frame-ancestors 'none'`, `X-Frame-Options: DENY`; service text written as text only (`test_demo_ui.py`, page script tests) | M |
| T7 | Abuse: floods, oversized or slow bodies, decompression bombs | 1, 2 | Body limits per route, body deadlines, header deadline, upload admission (2 processing + 4 waiting), pixel limits, connection cap; per-client limits only at the proxy, as placeholders | P: per-client limits are D-Q34 |
| T8 | Tenant data crosses organisations through the API | 3 | Grants from the store's membership check per transaction; every query filtered by tenant; 205-case role matrix (T5, T6) | M |
| T9 | A process writes the store file directly: changes grants, rewrites the audit log | 3 | Schema compared in full each transaction; `portal-verify` checks integrity, foreign keys, schema and audit numbering. A writer with file access can still change rows consistently | **O**: SQLite has no row-level security (D-044 item 12); a production store needs a database with its own access control (D-Q42) |
| T10 | Audit records removed or altered | 3 | Append-only triggers; schema check; audit numbering checked by `portal-verify` and backups. Not tamper-proof against T9 | P |
| T11 | A guest guide reaches the public, or a partner publishes without authority | 1, 3 | Guides answer on the loopback origin only; no publication route, permission or state; production keeps the portal and guides off; the proxy does not forward them | M for T7; publication **B** (D-045, D-Q44, D-Q45) |
| T12 | Guide codes guessed or enumerated | 2 | 128-bit codes; unknown and malformed codes answer the same 404; no listing | M; code rotation not built (T6 R-4) |
| T13 | Small-count inference from guest figures | 3 | Nothing below 10 shown, ended days only, per-organisation limits (T6 F2). A member who sends events still recovers hidden counts | **O**: a design limit for D-Q45 (D-045 item 9) |
| T14 | Personal data or secrets in logs | 2 | JSON logs with an allow-list of fields; no client address, header, body, token or path; the start line names the profile only (`test_log_privacy.py`, `test_service_logging.py`, `test_deployment_profiles.py`) | M |
| T15 | Backups leak or are restored over live data | 4 | Files are created exclusively and linked into place, so nothing is ever replaced, even a file that appears meanwhile; owner-only on POSIX. A restore goes into a new file only. A failure leaves no partial copy. Backups are **not encrypted**, and on Windows they take the folder's access list (broad on this machine's drives: T7 review B-F9) | P: encryption, off-host storage and access lists are D-Q44 |
| T16 | A tampered backup is restored | 4 | The copy is what is checked: SHA-256 against the manifest and against the hash kept apart from the backup, which a restore requires (`--sha256`; T7 final review FR-A1). Then integrity, the exact schema, audit numbering to the last record, no operator holding a membership, and no guide on another organisation's itinerary (`test_portal_maintenance.py`). A writer who also sets SQLite's counter back can hide cut records (post-fix review R-5): only the hash kept apart protects a backup. The manifest itself is not authenticated: a backup changed consistently, with its manifest rewritten (an account made platform operator, a viewer made administrator, an enrolment), passes every check of the file itself and is refused only by the hash kept apart. Backup and restore work on images in memory: no SQLite connection opens a partial file, so a write-ahead log planted beside one while a backup is written is never folded into it, and the printed hash is that of the image made in memory (final recheck FR-C1, Medium, fixed; FR-C2) (final review FR-A1, `test_a_backup_and_its_manifest_forged_together_are_refused_by_the_hash_kept_apart`). The hash is an integrity reference, as trustworthy as the place it is kept; nothing authenticates who made a backup | **P**: integrity against the kept hash is enforced; authenticity of the producer needs a key outside the store, a production requirement **BLOCKED** (D-Q44); T9 applies |
| T17 | Model or dependency substitution (supply chain) | 5 | Lock file with hashes (`uv sync --locked`); pip-audit; encoder pinned to a commit and its checksum recorded; models offline at run time; the unit denies outbound network | P: upstream weights not verified (D-Q36); no image scan (no image, D-Q37) |
| T18 | Research assets modified by the product | — | Product milestones change no research asset; Gate 3 files immutable; checks in CI and the test suite | M |
| T19 | Debug or development settings in production | 5 | DEBUG refused in strict profiles; unknown `EYE_OF_RA_*` variables refused; `strip_exif` required; uploads never stored | M |
| T21 | A restore brings back what was revoked after the backup (members removed, users suspended, guides withdrawn) | 4 | The restore ends every session (tokens issued before are void, T7 review B-F3) and says to make every later change again; RUNBOOK §13a. Session versions move by one random offset in [2^32, 2^48) per restore: certain against the store the backup came from and its later states (fewer than 2^32 changes), overwhelmingly likely between two restores, two restores of the same backup included (a pair collides with probability at most (k_a + k_b + 1)/(2^48 - 2^32) for k status changes each, and a revived token must also be unexpired, 60 minutes by default); changing the development secret after a restore makes it certain. A copy left by an interrupted restore is empty, marked as incomplete (refused by every program of this service), or a complete restore whose sessions are all ended (final review FR-A2, final recheck FR-C3) | P: later changes are re-applied by a person; the session invariant is probabilistic between restores unless the secret is changed |
| T20 | Denial of service through the portal store (lock contention) | 3 | Short transactions, a 5 s busy timeout, per-user and per-guide limits (T5, T6) | P: SQLite serialises writers; measured, not load-tested on a target |

## 5. Residual risks and blockers

- **Not resolvable within T7:**
  - T9 and T10, the SQLite trust boundary;
  - T13, small-count inference;
  - per-client rate limits (T7, D-Q34);
  - publication of guides (T11);
  - backup encryption (T15);
  - upstream weight verification (T17, D-Q36);
  - a scanned image (D-Q37).
- **Needs a human:** the review of this document, a penetration test, and the legal review of retention and
  notices (D-Q45).

## 6. Review record

| Date | Reviewer | Kind | Result |
|---|---|---|---|
| 2026-11-18 | Independent model reviewers (T7 report §13) | Model review, synthetic probes | See the T7 report; **not a human review** |
| — | Human security reviewer | Review and penetration test | **PENDING** |
