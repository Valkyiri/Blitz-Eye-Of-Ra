# Tourism product T5: business accounts, tenant isolation and the partner portal

**Date:** 2026-11-17.

**Product milestone:** T5 of T1–T8 (PRODUCT_SPEC.md). Design: D-044, **Proposed**. It is a synthetic,
offline development design, and formal owner acceptance is **PENDING**. D-Q42 (business identity and
tenancy) and D-Q34 (authentication and per-client limits) stay **OPEN**: T5 used the owner's provisional
assumptions and answers neither.

**State:** implemented and tested on the working tree over `4f1f4d1` and checked in a browser (§11). It was
reviewed by an independent security reviewer, fixed, reviewed again by a fresh reviewer, fixed, and
those fixes checked by a third fresh reviewer, whose last findings were fixed with tests (§13).
**A final tenant-isolation security review followed** (reports/product_t5_final_security_review.md). It found
two High defects in the page's session handling that the three reviews below had missed, and they were
fixed with tests and reviewed again. Where this report and that one differ, the final review is the later
record. **Committed and pushed in the owner-authorized restricted T5 engineering closeout (2026-11-18,
parent `4f1f4d1`); not deployed.** **T5 is NOT PASSED** (§17).

This is a product report. It creates no acceptance evidence for a research gate and moves no research
status (§15).
- Every number below comes from a command or a browser measurement run in this session.
- Every organisation, person, itinerary and link is synthetic and fictional.
- The code that ran is the working tree, recorded by its source snapshot
  `reports/product_t5_source_snapshot.json` (`cf6e4751…`, 247 files); `4f1f4d1` is only its base commit.

## 1. Preflight

| Check | Result |
|---|---|
| Repository | `E:\Blitz Eye Of Ra`, branch `main`, remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git` |
| HEAD and `origin/main` | both `4f1f4d184b1cf1b69330d33c7cd60fa2b1577908` (T4, `feat: add offline landmark discovery and itinerary planning`, 2026-11-17 16:44 +0200) |
| T4 CI | GitHub Actions run #19 (https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/44106511823): success, all 16 steps; 1278 passed, 12 skipped, coverage 90.57 % on Linux; Node.js page tests ran. Verified in the job log at the T4 closeout; recorded now in PRODUCT_STATUS.md and IMPLEMENTATION_STATUS.md |
| T4 snapshot | `source-snapshot --check reports/product_t4_source_snapshot.json` reported SAME in a fresh clone of `4f1f4d1` (T4 closeout) |
| Working tree at the start | clean apart from the unrelated untracked root file `tone 4 end-to-end vertical slice…` (4,916 bytes), which T5 leaves untouched and unstaged |

## 2. The authoritative T5 requirements

PRODUCT_SPEC.md §3 (T5) takes precedence where it differs from the brief.

**Scope:**
- organisation identity, members and roles (D-Q42);
- authentication and per-client limits (D-Q34);
- a portal for the organisation profile, branded links and curated itineraries;
- an audit log.

CRM integration and payments are out of scope. §2.2 adds that a business never changes a recognition
result, score, answer or citation, never adds text to the evidence corpus without review, and never
receives a visitor's photograph or question. Sponsored or business-written content is labelled as such.

| ID | Criterion (PRODUCT_SPEC.md; proposed, confirmed by the owner at P2) |
|---|---|
| PA-T5.1 Tenant isolation | No cross-tenant read or write on any endpoint, tested per endpoint and role |
| PA-T5.2 Authentication | It follows a reviewed design |
| PA-T5.3 Audit | Every change to business content is in the audit log |
| PA-T5.4 Corpus | Business content can never reach the evidence corpus or the answer layer (an architecture test) |
| PA-T5.5 Security review | An independent review finds no open high-severity issue |

The owner's T5 brief authorises synthetic and offline engineering only, on these provisional assumptions:
- an immutable tenant identifier;
- tenant-owned objects reference their tenant;
- access only through explicit membership, never inferred from names, domains or e-mail addresses;
- cross-tenant access fails closed;
- a deterministic fake identity provider;
- no real credentials, invitations, OAuth or OpenID Connect, or external identity API;
- no default administrator or anonymous bypass;
- no silent access to tenant data for platform administration.

It forbids T6 (QR codes, tracking, analytics), real businesses or employees, production e-mail, external
authentication, test-only sign-in routes, insecure fallbacks and any change to research artefacts. No
ROADMAP file exists: PRODUCT_SPEC.md §3 is the roadmap.

## 3. Design (D-044, Proposed)

The full record is in DECISIONS.md.

**Store: SQLite through the standard library.** It adds no new dependency: `sqlite3` ships with Python.

Properties of the store:
- STRICT tables;
- schema version 1 in `PRAGMA user_version`;
- WAL;
- `BEGIN IMMEDIATE` for writes and `PRAGMA query_only` for reads;
- foreign keys on and `trusted_schema` off;
- a file opened with `mode=rw`, so the service never creates a missing store; only `portal-init` does;
- SQLite 3.38 or later required, else the store is refused.

Alternatives:
- **PostgreSQL with row-level security** is the production equivalent. It was not built: it needs a server,
  a driver dependency and hosting (D-Q44, D-Q7).
- **JSON files** were rejected: they have no transactions.
- **An external OpenID Connect provider** was not authorised.
- **One deployment per business** removes tenancy from the code instead of testing it.

**Row-level security, assessed.** SQLite has none. Four mechanisms in the persistence layer stand in for it:
1. **Grants.** The store issues a `TenantGrant` per transaction, only after it finds:
   - the token's user, active and at the token's session generation;
   - a membership of an active organisation.

   Every store method then accepts only the very grant objects that open transaction issued, compared by
   identity, and re-checks the permission.
2. **Filtering.** Every statement on tenant data is filtered by the grant's tenant.
3. **Composite keys.** A branded link's itinerary is a foreign key `(tenant_id, itinerary_id)`.
4. **Triggers.** Identifiers and tenant keys are immutable; organisations and users are never deleted; the
   audit log refuses `UPDATE`, `DELETE` and an insert that would replace a record.

The tests attack each of these directly (§6).

**Development identity, not authentication.**
- **Format.** A token is `dev1.<payload>.<signature>`, signed with HMAC-SHA256 under
  `EYE_OF_RA_PORTAL_DEV_SECRET` (at least 32 bytes).
- **Claims.** Exactly six: audience, user, session generation, issue time, expiry and a random id. A role
  or tenant claim is refused.
- **Verification order.** Format, then a constant-time signature check, then the payload, then the lifetime:
  60 minutes by default and never above 480.
- **Revocation.** Suspending or reactivating a user raises the user's session generation and voids every
  token issued before.
- **Where tokens come from.** Only from the command line (`portal-dev-token`). No route signs anyone in,
  issues a token, sets a cookie or accepts a password.

**Off by default, closed when broken.**
- `EYE_OF_RA_PORTAL_IDENTITY` is `off` unless it is set to `fake`. Off, every portal address answers the
  generic 404.
- `fake` requires the secret and a store path outside the tracked repository paths. A missing value is a
  configuration error.
- A missing or damaged store gives 503 `portal_unavailable`, and the tourist routes keep working.

**What production identity will require** (D-044 item 12; not built):
- a reviewed identity design under D-Q42 (for example OpenID Connect with organisation claims);
- multi-factor authentication for administrators and operators;
- short-lived tokens with issuer, audience and key-id checks, key rotation and revocation;
- invitations by single-use, expiring codes, and account recovery;
- TLS and a secret manager (T7);
- database-enforced row-level policies with migrations and backups;
- per-client limits at the edge (D-Q34);
- audit retention, export and tamper evidence;
- a logged, tenant-visible break-glass procedure if one is ever wanted;
- CSRF tokens if cookies ever replace the bearer header;
- data-protection terms, a privacy notice and member-data retention (GDPR; Egypt's Law No. 151 of 2020);
- a threat model and a penetration test before any exposure beyond the loopback interface.

## 4. Data model

| Table | Holds | Tenancy |
|---|---|---|
| `users` | id `usr_<16 hex>`, display name, status, session generation, operator flag | platform-wide; never deleted; no e-mail, password or other personal data |
| `organisations` | id `org_<16 hex>` (the tenant), name, description, website (`https` only), status, version | the tenant itself; never deleted |
| `memberships` | (tenant, user), role `admin`/`editor`/`viewer` | primary key `(tenant_id, user_id)`; keys immutable |
| `itineraries` | id `iti_…`, title, business-written note, 1–20 supported landmark ids, version | `tenant_id` on every row; keys immutable |
| `branded_links` | id `lnk_…`, slug (unique per tenant), label, optional itinerary, version | composite foreign key `(tenant_id, itinerary_id)` |
| `audit_log` | per-tenant number, time, actor (or the command line), action, object, field names, optional role or status value | append-only; `value` limited by a CHECK to roles and statuses |

**Limits:**
- 80 characters for names, titles and labels; 500 for descriptions and notes;
- 20 stops per itinerary;
- 100 itineraries, 100 links and 200 members per organisation.

Identifiers are random and cannot be counted. Text is normalised to NFC. Text refuses:
- control characters, except line breaks in multi-line text;
- direction controls;
- invisible characters: format, unassigned, private-use and surrogate code points, and line and paragraph
  separators. The zero-width joiner and non-joiner are allowed in multi-line text only.

## 5. Roles and permissions

| Permission | admin | editor | viewer | operator |
|---|---|---|---|---|
| View the organisation | ✓ | ✓ | ✓ | name and status only, for every organisation |
| Edit the profile | ✓ | — | — | — |
| View members | ✓ | ✓ | — | — |
| Change roles, remove members | ✓ | — | — | — |
| Add a member | — | — | — | ✓ (enrolment; never an operator account) |
| View itineraries and links | ✓ | ✓ | ✓ | — |
| Edit itineraries and links | ✓ | ✓ | — | — |
| View the audit log | ✓ | — | — | — |
| Create, suspend or reactivate organisations | — | — | — | ✓ |

**Rules that hold across roles:**
- Nobody raises their own role.
- An organisation always keeps one *active* administrator. Removing or demoting the last one is refused,
  and a suspended administrator does not count.
- The operator has no membership, and therefore no access to profiles, members, content or audit logs.
- There is no superuser and no break-glass path.

**Sensitive actions are audited:**
- role changes, removals and enrolments;
- organisation and account status changes;
- profile changes and every content change.

## 6. Isolation and security tests

315 new tests in eight modules:

| Module | Tests |
|---|---|
| `tests/unit/test_tenancy.py` | 75 |
| `tests/unit/test_dev_tokens.py` | 23 |
| `tests/integration/test_portal_store.py` | 15 |
| `tests/integration/test_portal_api.py` | 170 |
| `tests/integration/test_portal_concurrency.py` | 6 |
| `tests/integration/test_page_portal.py` | 20 |
| `tests/integration/test_portal_cli.py` | 3 |
| `tests/architecture/test_portal_boundaries.py` | 3 |

All the data is synthetic (`tests/portal_world.py`): two fictional organisations A and B, each with an
administrator, an editor and a viewer; an operator; an outsider.

| What the brief asked | How it is tested |
|---|---|
| Tenant A reading or modifying B, per endpoint and role | 15 tenant operations × 8 actors = 120 cases. Each role of A gets its answer (200, 201 or 204, or 403). B's people, the outsider and the operator get the generic 404. B's audit count is unchanged after each case. A test checks that the list covers every tenant route of the contract |
| Forged identifiers and membership | Foreign, missing and malformed identifiers, B's objects through A's address and encoded path tricks: all answer the identical 404 body. At the store: hand-built grants; copies with another tenant, another role or identical fields; grants from closed transactions; a hand-built operator grant (`test_portal_store.py`) |
| Role escalation | Self-promotion; unknown role names; the last and the last active administrator; two administrators demoting each other concurrently (always one remains); the operator cannot enrol itself or another operator account |
| Cross-tenant references | A link to another tenant's itinerary is refused, by the service (422) and by the schema's composite foreign key even in raw SQL |
| Deleted and suspended members, deactivation | A removed member reaches nothing with a valid token. A suspended user's earlier tokens stay void after reactivation. A suspended organisation is closed to its members (403) and unknown to others (404) |
| Concurrency | No write by a member is ordered after that member's removal; no write lands after a suspension; one winner among stale edits; one link per slug; one enrolment among concurrent requests (three repeated runs passed after the first fixes) |
| Enumeration through errors, search, counts and summaries | Identical 404 bodies. Slug clashes, limits and conflicts are counted per tenant. Audit numbers are each tenant's own (finding M1). An administrator cannot probe whether a user exists (finding M3). `/me` lists only the caller's memberships; the operator list shows name, status and creation time only |
| Unauthorized access, token replay, revocation | 10 malformed, expired, foreign-secret, wrong-generation and over-long tokens give 401 with a Bearer challenge. A cookie is never a credential. The gate answers before any body is read (finding L2) |
| XSS, CSRF, injection | Hostile text in every field is written as text by the page (no `innerHTML`, no link built from service text). Error details never repeat client input, field names included (finding L1). The host guard refuses cross-site `POST`, `PUT`, `PATCH` and `DELETE`. The store passes every value as a parameter (an AST test); SQL-shaped text is stored as given |
| Limits | Per-user requests and changes per minute (429 with `Retry-After`), counted before any body is read; 16 KiB body limit under `/v1/portal/` before parsing |
| Business content kept from the answers | An import contract forbids the corpus, retrieval, evidence, answer and pipeline modules (and `domain/ports.py`) from importing any portal module. An HTTP test finds a business-written marker in no identification, answer or landmark response |

## 7. The portal

A separate page, `/portal` (`portal.html`, `portal.css`, `portal.js`, `static/locales/portal/`). It is
served beside the tourist page, which it does not change.

**What each user sees:**
- The development token is pasted, kept in the page's memory only and sent with `credentials: "omit"`.
- After sign-in: the caller's organisations, with role, status and identifier.
- An open organisation shows:
  - its profile (editable by administrators);
  - members, with role buttons for administrators;
  - curated itineraries, built from the landmarks the running service can recognise, with a preview that
    labels the note as written by the organisation;
  - branded links, as drafts that no public address serves;
  - the audit log, for administrators: latest first, field names, the new role or status, and the actor or
    "the platform's command line".
- The operator sees organisation names and statuses, creates organisations, enrols users and suspends or
  reactivates organisations.

**What the page does not do:**
- It writes no historical text of its own.
- It builds no link from service text.
- It uses no storage, cookie, location, camera or other origin.

It is not presented as production-ready: a draft notice and a development notice are on every screen. QR
codes, public links, embeds and analytics are T6 and are not built.

## 8. Public and partner separation

| Requirement | State |
|---|---|
| The tourist experience needs no account | Unchanged routes and responses. Checked in the browser with the portal on: the tourist page loads its own assets, `/v1/limits`, `/v1/landmarks` and `/v1/version`, sends no portal request and uses no storage |
| Partner routes and assets separated | `/v1/portal/…` (20 operations) and `/portal` with its own script, stylesheet and catalogs. Off, the API answers 404; the page itself is served and says nothing was found |
| Public API changes additive only | Contract 1.3.0 → 1.4.0: added paths, schemas and six error codes (`unauthenticated`, `forbidden`, `organisation_suspended`, `conflict`, `rate_limited`, `portal_unavailable`). The cross-site sentence now also names changes, under the existing code. `openapi --check` CURRENT (22 paths, sha256 `5800326b…`) |
| Tenants cannot modify research artefacts | No portal module imports or writes recognition, calibration, the corpus, the registry or evaluations. Itinerary stops are read-only references to the served catalogue |

## 9. Languages

The portal catalogs are version 1.0.0, 154 keys each. English is the `source`; French, Spanish and Arabic
are `draft`. Arabic is laid out right to left.

`check-locales`: RESULT OK, and the catalog rules (`check_catalogs`) give 0 issues. The tourist catalogs
went from 1.3.0 to 1.4.0: six error sentences were added, 341 keys.

No historical evidence is translated. Business text stays the business's own, labelled as such.

A human review of the French, Spanish and Arabic portal texts is **DELEGATED / PENDING** (PRODUCT_STATUS.md §5).

## 10. Files

**New, source:**
- `domain/tenancy.py`, `domain/dev_tokens.py`, `domain/portal_ports.py`;
- `application/portal.py`;
- `adapters/portal_store.py`;
- `interfaces/portal_api.py`, `interfaces/cli_portal.py`;
- `interfaces/static/portal.html`, `portal.css`, `portal.js`;
- `interfaces/static/locales/portal/{en,fr,es,ar}.json`.

**New, tests:** the eight modules of §6 and `tests/portal_world.py`.

**Changed, source:**
- `interfaces/api.py`: wiring, contract 1.4.0, the gate's place in the middleware stack;
- `interfaces/api_errors.py`: codes, a body limit by path, the host guard for all changing methods, error
  locations without client input;
- `interfaces/composition.py`, `interfaces/web_ui.py`, `interfaces/cli.py`, `interfaces/cli_multilingual.py`;
- `interfaces/admission.py`: the upload body deadline extracted, unchanged, into `receive_within`, which the portal gate reuses;
- `config/settings.py`: portal settings, off by default;
- the four tourist catalogs: six error keys;
- `pyproject.toml`: package data and an import contract;
- `contracts/openapi-v1.json`: regenerated.

**Changed, tests:** existing test modules, for version pins, the served files, the expected operations and
the security checklist. No other test changed; the T1–T4 tests still pass unchanged otherwise.

**Changed, documentation:**
- `DECISIONS.md`, `PRODUCT_STATUS.md`, `IMPLEMENTATION_STATUS.md`;
- `ARCHITECTURE.md`, `LOCALIZATION.md`, `README.md`, `RUNBOOK.md`, `CLAUDE.md`, `.env.example`;
- this report, and `reports/product_t5_source_snapshot.json`.

## 11. Browser check (Chromium, the in-app browser)

**Set-up:**
- a loopback service (`serve --port 8765`), with the portal on;
- a store and a random development secret in the session's scratch directory, outside the repository;
- the synthetic seed;
- one itinerary and one link created through the API.

**Measured with `tests/js/layout_probe.js`** (organisation open, administrator):

| Width (CSS px) | Language | Overflow | Small controls | Clipped | Low contrast |
|---|---|---|---|---|---|
| 320 | en | 0 | 0 | 0 | 0 of 117 texts |
| 320 | ar (rtl) | 0 | 0 | 0 | 0 of 118 |
| 367 (pane) | en | 0 | 0 | 0 | 0 of 117 |
| 375 | ar, en | 0 | 0 | 0 | 0 |
| 1265 | en | 0 | 0 | 0 | 0 |

Each width had 29 controls.

**Network and storage:**
- No request went to another origin.
- `localStorage`, `sessionStorage` and cookies were empty.

**Enrolment through the operator's form:**
- The first enrolment said "The member is added."
- A repeat said the person is already a member.
- Enrolling the operator itself was refused (422).

**Over HTTP:**
- The organisation's audit log is numbered 1 to 7 for that organisation alone.
- The operator's enrolment appears with the operator as actor and value `editor`.
- `?before=3` returned records 2 and 1.
- An administrator's `PUT …/members/{user}` for a non-member answered 404.

**Finding of the browser check.** After sign-out, and after a different user signed in, the previous
organisation's members, audit log, itineraries, links and profile text stayed in the page's document,
hidden (700 characters of audit text, for example).
- **Fixed:** the page now empties every organisation and operator section whenever none is open.
- **Test:** `test_page_portal.py::test_signing_out_forgets_everything` asserts it.
- **Re-checked in the browser:** every section held 0 characters after sign-out.

The duplicate-enrolment message ("already has this role") was reworded to "already a member of this
organisation; nothing was changed", in four languages.

**Not verified:**
- a screen reader;
- Safari, Firefox and real phones;
- a throttled network.

The portal page loads 65,329 bytes before its first interaction (final tree) (`portal.html`, `portal.css`, `portal.js`,
`locales/portal/en.json`, uncompressed). The tourist page's four files weigh 174,753 bytes: T4 had
174,361, and en.json gained six error sentences. That is within the provisional 176 KiB regression limit
(180,224 bytes; 5,471 bytes of headroom). Performance acceptance stays PENDING.

## 12. Tests, checks and coverage

| Check (final tree) | Result |
|---|---|
| `uv lock --check` | current; `uv.lock` unchanged (no new dependency) |
| `ruff check .`; `ruff format --check .` | All checks passed; 265 files already formatted |
| `mypy` | no issues in 227 source files |
| `lint-imports` | 5 contracts kept, 0 broken (the new "Business content never reaches…" contract among them) |
| `pytest --cov` | **1591 passed, 14 skipped, coverage 90.94 %**; the Node.js page tests ran |
| `pip-audit` | No known vulnerabilities found (`eye-of-ra` itself is not on PyPI) |
| Permitted real-model tests (`EYE_OF_RA_RUN_MODEL_TESTS=1`, cached weights, offline) | **39 passed** (as at T4: no real-model test was added or changed) |
| `openapi --check` | CURRENT (22 paths) |
| `check-locales`, `validate-registry`, `validate-manifest`, `check-corpus` | RESULT: OK (the manifest's mixed-versions warning is unchanged) |
| `gate3-report --check`, `--check-manifest reports/milestone_09_reproducibility.json`; `answer-audit-package --check` | CURRENT; CURRENT (10 files); CURRENT (`6f3f3976bda8`, audit DELEGATED / PENDING) |
| `source-snapshot --check reports/product_t5_source_snapshot.json` | SAME (`cf6e4751…`, 247 files under `src`, `tests`, `pyproject.toml`, `uv.lock`); base commit `4f1f4d1`, which does not contain the code that ran. The T4 snapshot reports DIFFERENT, by design, and is not overwritten |

**Against the T4 baseline** (CI #19: 1278 passed, 12 skipped, 90.57 %):
- T5 adds 315 tests and removes none. No test function was added to or removed from an existing module.
- The local run's two extra skips are the symbolic-link tests (`test_evaluation_inputs.py:497`,
  `test_release_handover.py:134`). This Windows account cannot create links; they run on Linux CI.
- The other 12 skips are the gated real-model tests, the same as in CI.
- Locally, 1290 tests existed at T4 and 1605 exist now.
- **Intermediate runs:**
  - before the review: 1537 passed, 14 skipped, 90.82 %;
  - after the first review's fixes: 1571 passed, 14 skipped, 90.88 %;
  - after the post-fix review's fixes: 1586 passed, 14 skipped, 90.92 %.

## 13. Independent security review and fixes

**First review** (a fresh reviewer who did not write the code; read-only, with exploit scripts against
temporary stores): **no Critical or High issue**, three Medium and four Low issues, all confirmed and fixed
with adversarial tests:

| Finding | Fix | Regression test |
|---|---|---|
| **M1** A global audit sequence returned to tenants revealed other tenants' activity: with gaps between A's numbers, A counted B's changes | A per-tenant number (`tenant_seq`, unique per tenant) is the only one shown; the global one orders records internally only; paging by `before` | `test_m1_audit_numbers_do_not_count_another_tenants_changes`; per-tenant numbers from 1 in raw SQL |
| **M2** The store accepted a grant modified with `dataclasses.replace` (another tenant or a higher role) or built by hand. The command-line methods sat on the application's transaction. `record()` took an operator grant for any tenant | Grants are accepted only as the very objects the open transaction issued (identity). The command-line methods moved to `SqliteAdminTransaction`. `record()` takes a tenant grant only; operator actions audit themselves | `test_a_modified_grant_is_refused_review_finding_m2`, `test_a_grant_from_a_closed_transaction_is_void`, the extended forgery test |
| **M3** Any administrator could enrol any user of the platform without consent and probe user identifiers. Invisible characters allowed look-alike organisation names (shown by enrolling A's editor into a renamed B). `updated_by` showed member ids to viewers | Only the platform operator enrols (new operation), never an operator account. The tenant's `PUT …/members/{user}` changes roles of existing members only (404 otherwise, identical for every user). Invisible characters are refused in names. Identifiers are shown beside names. `updated_by` is removed from responses | `test_m3_*` (four tests, nine invisible characters), the store and concurrency tests of enrolment, the page test of the operator's form |
| **L1** A validation error repeated a client-sent JSON key (a markup string) | Error locations keep declared names only; a client's extra key becomes `body` | `test_l1_a_validation_error_never_echoes_a_field_name` |
| **L2** Bodies were parsed and validated before the off switch and before authentication | An ASGI gate decides first: portal on, token, limits, account. The route re-verifies the token | `test_l2_the_gate_answers_before_any_body_is_read` |
| **L3** Suspended administrators counted toward the last-administrator rule | Only active administrators count | `test_l3_a_suspended_administrator_does_not_count`; unit test |
| **L4** Role and status changes carried no value; seeded memberships and account suspensions on the command line were not audited; no paging | A closed-vocabulary `value` (schema CHECK); seed memberships and account changes audited (actor: the command line); `before` paging | `test_l4_account_changes_and_roles_are_audited_with_their_value` |
| Info: `INSERT OR REPLACE` could overwrite an audit row | A `BEFORE INSERT` trigger refuses it | raw-SQL cases in the schema test |

The first review also listed known limits, which are documented rather than fixed (D-044 item 4):
- no per-token revocation (a copied token is valid until it expires);
- no entropy check of the secret beyond its length;
- the operator flag is removed only by suspension.

**Post-fix review** (another fresh reviewer, read-only, with its own exploit scripts against temporary stores):
- **M1, M2, L1, L2, L3, L4 and the audit replacement: FIXED.**
- **M3: PARTLY FIXED.** Enrolment and probing are closed, but some invisible or blank characters still
  passed in names (U+034F, U+FE0F, U+180B, U+3164, U+2800, and non-ordinary spaces). Names are not unique.
- Its isolation sweep of every route of B with B's real identifiers, by A's three roles, the outsider and
  the operator, gave only 404, 403 or the same 422 as for a missing object, and B was unchanged.
- **No Critical, High or Medium finding.** Six new items, all fixed or documented after the review:

| Finding | Resolution | Test |
|---|---|---|
| **N4 (Low)** Opening a second organisation while the first was loading mixed the two on the page; a save then went to the second while the page showed the first | Every request names its organisation; an answer about an organisation no longer open is dropped; a change goes to the organisation shown | `test_page_portal.py::test_a_late_answer_never_mixes_two_organisations` (held route, released after the switch) |
| **N1 (Low)** Portal bodies had no time limit, so slow bodies could hold connections | The upload body deadline, extracted unchanged into `admission.receive_within`, is applied by the gate: 10 s, 408 `request_timeout` | `test_n1_a_portal_body_must_arrive_in_time`; the upload tests unchanged |
| **N2 (Low)** Integers too large for SQLite (`before`, `expected_version`) gave a 500 | Bounded at 2^31 − 1 in the request models, the query and the service: 422 | `test_n2_numbers_beyond_the_database_are_refused_not_failed` |
| **N3 (Low)** A refused enrolment tells the operator whether a user is already a member | Documented as the platform's own knowledge (D-044 item 4); the docstring corrected | — |
| **N5 (Info)** `record()` needed only view permission and accepted any field text | A grant records only the actions its role may take (`MEMBER_ACTIONS`), about known kinds of object with matching identifiers, naming known fields (`AUDIT_FIELDS`) | `test_an_audit_record_needs_its_actions_permission_and_closed_names` |
| **N6 (Info)** Under a `root_path`, the gate (and the portal body limit) compared the raw path and let the body be read first | Both compare the path the router matches (`api_errors.routed_path`) | `test_n6_a_root_path_does_not_carry_a_request_past_the_gate` |
| M2 residue (Info): the issued grant changed in place with `object.__setattr__` passed | The store compares the grant's fields with those it issued | `test_a_grant_changed_in_place_is_refused` |
| M3 residue: default-ignorable and blank-looking characters, odd and doubled spaces in names | Refused in names | nine more unit cases in `test_tenancy.py` |

Accepted and documented (D-044 item 4):
- an operator learns from a 422 that an id is an operator account;
- a caller without a token learns from a 503 that the portal is configured but its store is broken;
- names are not unique, because a uniqueness check would be an oracle between tenants.

**Focused check of those fixes** (a third fresh reviewer, read-only, with the page harness and probes):
- **FIXED:** N1 (a body that never ends gets 408 after 10.0 s through the whole application, with and without
  a length; upload behaviour unchanged), N2, N6, N5 as claimed, the M2 residue, and the names (all 17
  default-ignorable ranges match Unicode's list).
- **N4: PARTLY FIXED.** While B was still loading, the page went on showing A for a moment. A profile save
  or a member button in that moment went to B, using A's text and B's version.

Its findings, fixed with tests after it (**not reviewed again**):

| Finding | Resolution | Test |
|---|---|---|
| N4 window (Low–Medium): while B loads, A stays on the page and its forms send to B | Opening an organisation clears the page first. The organisation and its lists are applied together, once all have arrived. A form sent while nothing is open sends nothing | `test_nothing_of_the_last_organisation_can_be_acted_on_while_the_next_loads` (B's member list held, a profile form sent during the hold) |
| A failed load left a dead view (Low) | The organisation is not shown; the error is | `test_an_organisation_that_fails_to_load_is_not_shown` |
| A change finishing after a switch: its error shown under the other organisation, the other's draft fields cleared, the other's saves blocked until it ends (Low) | A change belongs to the view it was asked in. Its answer, error and busy state are dropped once that view is gone | the two tests above; the harness scenarios |
| Upload admission under a root path (Low, from Milestone 11, same class as N6) | The admission matches the routed path too | `test_uploads_keep_their_admission_under_a_root_path` |
| An answer from an earlier sign-in for the same organisation (Low) | A view is the organisation *and* the sign-in; answers of another sign-in are dropped | code; covered by the scenarios above only indirectly |
| `record()` checked the shape of the target, not its kind or tenant (Info) | Each action names its kind of object; an organisation record names its own organisation; values only on the actions that record one | mismatch cases in `test_an_audit_record_needs_its_actions_permission_and_closed_names` |
| Blank-rendering U+16FE4 and U+1D159 in names | Refused | two unit cases |

Accepted and documented:
- letters that look alike in different scripts (Cyrillic "о"), and runs of combining marks, are not refused
  in names;
- the page shows each organisation's identifier, and only the platform enrols members.

A timing flake was found in the final run: `test_each_client_is_limited` failed once when its requests
crossed a clock minute (the limiter counts per minute). It now starts early in a minute. This is not a
product change.

**Final browser check on the final code:** on a loopback service, with the synthetic administrator a member of both
organisations, opening Alpha and then Beta at once showed Beta with Beta's lists only; opening Alpha again
showed Alpha whole. Rounds three and four changed only script logic, not markup or styles, so the earlier
layout measurements stand.

## 14. Privacy and data minimisation

**What is stored:**
- for a user: an identifier, a display name, a status, a session generation and an operator flag; no
  e-mail address, password or contact data;
- for an organisation: what its administrators type.

**What the audit log holds:**
- field names, never business content;
- for membership, account and organisation changes, a role or status from a closed list.

**What is never written:**
- The request log carries the route template and error code, never a token, tenant identifier or body.
- Nothing about visitors, their photographs or their questions is stored or shown to a business.

**On the page:**
- The token is kept in memory only.
- After sign-out no organisation text stays in the page.
- Viewers do not see who edited an itinerary.

## 15. Research protections (unchanged)

**Statuses, carried unchanged:**
- Gate 3 NOT PASSED; AC-1 partly met; AC-4 not met;
- AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING;
- Gate B OPEN; Gate 2's independent evaluation OPEN;
- AC-15 PENDING (D-Q35); AC-16 NOT MET (D-Q31); AC-18 NOT MET; NFR-3 NOT MET;
- container BLOCKED / NOT VERIFIED; upstream model provenance NOT VERIFIED;
- Gate 4 NOT PASSED.

**Not changed or read beyond use:**
- the encoder, its weights and revision;
- thresholds, calibration and the recognition model;
- retrieval scoring, the corpus and its historical content;
- the evaluation manifests and frozen data;
- the preregistration, the ledger and the historical reports.

No test or holdout image was read; the browser check used no photograph. `gate3-report --check` and
`answer-audit-package --check` are CURRENT.

The M12, T1, T2, T3 and T4 snapshots are kept unchanged. After T5 they report DIFFERENT by design.

## 16. Blockers of T2 to T4 still open

| Item | Status |
|---|---|
| T2: answers in the visitor's language | BLOCKED (no licensed source) |
| T2: native-speaker question sets; human audit of 50 answers per language | NOT MET; DELEGATED / PENDING |
| T2: Recall@5 within tolerance | NOT MEASURED |
| T2: linguistic approval; public multilingual release | PENDING; NOT APPROVED |
| T3: screen-reader pass per language (PA-T3.3b) | DELEGATED / PENDING |
| T3: 4 MB photograph within AC-15 (PA-T3.4a); first interaction within 3 s on throttled 4G (PA-T3.4b) | PENDING (D-Q35); NOT MEASURED |
| T3: real devices and other browsers | NOT VERIFIED |
| T4: coordinates cross-checked (PA-T4.1); dated stop facts (PA-T4.2); a map (D-Q43) | BLOCKED; NOT MET; OPEN (D-043 Proposed) |
| T4: page limit of 176 KiB | provisional engineering threshold; performance acceptance PENDING |
| Checkpoints P1 and P2 | NOT PASSED |

## 17. T5 acceptance status

| ID | Status |
|---|---|
| PA-T5.1 Tenant isolation per endpoint and role | **MET on synthetic data in the development store** (§6). Not verified on a production database or a deployment |
| PA-T5.2 Authentication follows a reviewed design | **NOT MET**: a development identity only; D-Q42 and D-Q34 OPEN; production requirements in D-044 item 12 |
| PA-T5.3 Every change to business content audited | **MET on synthetic data** |
| PA-T5.4 Business content never reaches the corpus or answers | **MET** (import contract, architecture test, HTTP test) |
| PA-T5.5 No open high-severity issue after an independent review | **MET for the development scope, with no open High issue after the final review.** No Critical or High finding in the three reviews of §13. The final review found two High defects in the page's session handling; they were fixed with tests and confirmed by a fresh post-fix review (reports/product_t5_final_security_review.md). A code review, not a penetration test |

**T5 is NOT PASSED.** PA-T5.2 is not met, and no real business onboarding, production identity or
deployment exists (none was authorised). D-044 is Proposed; D-Q42 and D-Q34 are OPEN. T6 was not begun.

## 18. Git working tree

- `HEAD` is `4f1f4d1` on `main`, equal to `origin/main`.
- Nothing is staged, committed or pushed.
- The untracked root file `tone 4 end-to-end vertical slice…` is untouched (4,916 bytes).
- No amend, rebase, reset, force-push or tag.

## 19. What the owner decides

- D-044 (Proposed).
- D-Q42 and D-Q34: the production identity and tenancy.
- Whether a commit of this work is authorised.
- The fluent reviews of the portal catalogs.

**Not verified:**
- a screen reader;
- other browsers and real devices;
- a production database;
- any deployment beyond this machine.
