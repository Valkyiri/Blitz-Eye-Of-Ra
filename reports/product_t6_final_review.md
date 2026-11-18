# Tourism product T6: final privacy and security review and closeout

**Date:** 2026-11-18.

**Scope:** a narrowly scoped, independent final review of T6, before a restricted Git and CI closeout. T6 is
guest guides on a loopback-only preview, QR codes of their local address, and privacy-safe figures. The review
covered:
- the analytics privacy limit;
- consent and the browser's events;
- authorization and QR safety;
- retention;
- the mutation survivors.

T6 was not restarted, no feature was added, T7 was not begun, and nothing was deployed or published. No real
business, identity, guest or external service was used. Every organisation, person, guide and figure is
synthetic and fictional, and no figure describes a tourist.

**State:**
- **Reviews.** Two fresh reviewers looked at the analytics privacy, and at authorization, QR codes and consent
  (§2). A third fresh reviewer checked the fixes, and a fourth the last small changes.
- **Fixes.** The defects found were fixed narrowly, each with a regression test that fails without it (§6, §8).
- **Checks.** A Chromium smoke test in English and Arabic (§10), mutation runs (§8) and a full verification on
  the final tree (§11).
- **T6 is NOT PASSED** (§14). The small-count inference limit (F1) is documented, not solved: analytics stay
  synthetic and local, and public activation stays BLOCKED (§3).

This is a code review backed by probes and tests on synthetic data. It is not a penetration test, a legal
review, a production identity validation or an accessibility certification. Every number below comes from a
command or a browser measurement run in this session. The code that ran is recorded by
`reports/product_t6_source_snapshot_v2.json` (§12). The first T6 snapshot, `reports/product_t6_source_snapshot.json`,
records the tree before this review; it is kept unchanged and reports DIFFERENT by design.

## 1. Preflight

| Check | Result |
|---|---|
| Repository | `E:\Blitz Eye Of Ra`, branch `main`, remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git` |
| HEAD, `origin/main`, remote `main` (`git ls-remote`) | all `e28938a85a6c53ebcc68b32c256a6084d78ff0e0` |
| T5 CI | Run #20 (https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/44199976715): **Success**, `e28938a`, triggered by the push, 4 m 5 s (read on GitHub in the browser; the GitHub CLI is not signed in on this machine) |
| T6 snapshot | `source-snapshot --check reports/product_t6_source_snapshot.json` → **SAME** (`11165e72…`, 266 files) at the start |
| Earlier snapshots | `git diff --quiet HEAD -- reports` → no change to any tracked report or snapshot. `--check` against T5 v3 → DIFFERENT, 59 files, by design (the T6 changes) |
| Staged files, interrupted operations | none staged. No `MERGE_HEAD`, `rebase-merge`, `rebase-apply`, `CHERRY_PICK_HEAD`, `REVERT_HEAD` or `BISECT_LOG`. No stash; no branch other than `main`; no tag |
| Unrelated root file | `tone 4 end-to-end vertical slice…`, 4,916 bytes, 2026-11-09, untracked, untouched |

**Inventory reconciliation.** The T6 report counted 49 modified tracked files and 19 untracked entries, and
described 21 new files. Both counts are right:
- `git status` collapses `src/eye_of_ra/interfaces/static/locales/guide/` (four new catalogs) into one entry.
- So 21 new T6 files appear as 18 entries, and the unrelated root file is the 19th.
- `git status --untracked-files=all` lists 22 untracked files: the 21 T6 files and the root file.

The T6 inventory was therefore 70 files (49 + 21), kept apart from the root file. This review adds one tracked
file (`tests/unit/test_api_middlewares.py`) and two new reports (§13).

## 2. Independent final reviews

Four fresh reviewers, none of whom had written the code under review. Each was read-only on the repository,
with probes in a scratch folder, synthetic data and no network.

| Reviewer | Scope | Result |
|---|---|---|
| A: analytics privacy | the six inference vectors, retention and aggregate correctness (§3, §9) | F1 (known residual) confirmed; **F2 Medium**, **F3 Medium**, F4 Low, F5 Low/Info |
| B: authorization, QR, consent | ownership, approval, versions, anonymous access, loopback, QR content, publication, errors, the guest page, `segno` (§5) | no Critical, High or Medium; R-1 to R-3 Low, R-4 to R-7 Info |
| C: post-fix | the fixes of F2, F3, F4, R-1 and the mutation-review tests | no Critical, High or Medium; C-1 and C-2 Low, C-3 to C-7 Info |
| D: narrow | the last changes (C-2, C-6, the deletion sentence, the source link's touch target, two docstrings) | no blocking problem; D-F1, D-F2, D-F4, D-F5 Low, D-F3 and D-F6 Info |

### 2.1 Reviewer A: analytics privacy, retention, aggregates

**Method and baseline.** Synthetic worlds (`tests/portal_world.py`, `tests/guide_world.py`) with controlled
clocks. The scratch suite has 17 tests whose assertions encode the attacks, so a pass means the attack worked:
17 passed in 90.68 s. Baseline of the four guest suites: 107 passed.

| ID | Severity | Where | Finding | Disposition |
|---|---|---|---|---|
| F1 (known) | **High before any real use** (documented residual) | `domain/guest_guides.py`; `adapters/portal_store.py` `figures`; `application/guest.py` `count` | A member with the figures permission (an editor is enough) reads the guide's code from `GET …/guides` and sends nine events of their own to each figure. The next day, subtracting nine recovers every hidden count of that guide exactly, per day, event and place (`RECOVERED {'opened': 3, 'lm_great_sphinx': 1, 'lm_qaitbay_citadel': 0}`, equal to the truth). Where a place's figure is 1, it shows which places one guest opened. A guide that was not probed stayed hidden | **Not fixable narrowly** (§3) |
| F2 | **Medium** | `interfaces/guest_api.py` `GuestLimiter`, `interfaces/api.py`, `application/guest.py` | Cross-organisation inference and suppression through the one per-minute limit of all guides of all organisations (600 by default). A approves ten guides and sends 60 events to each late in a minute; the shortfall in A's own figures equals the events other organisations' guides received earlier that minute (`A's own shown openings=1196 of 1200 sent -> other tenants' events inferred: 4`). Sending first instead, A keeps B's events from being counted (`B's stored count before/after its 3 later guests: 4/4`) | **FIXED** (§6) |
| F3 | **Medium** (Low while data is synthetic) | `application/guest.py` `purge`, `interfaces/api.py`, `adapters/portal_store.py` `_purge_counts` | Retention was enforced lazily: expired rows were deleted only at start, on a counted event, on a valid report or by the seeder. A running service that only answered guide views, refused events or invalid or forbidden reports kept them (`rows still stored 150 days later: [('2026-01-05','opened',3,'2026-04-04')]`) | **FIXED** for a running service (§6, §9) |
| F4 | Low | `application/guest.py` `count` | Day-boundary race. The day was read before the wait for the write lock (up to the 5-second busy timeout), so an event that waited past midnight was written to a day that had ended. A report read just after midnight could then change, and a change from 9 to 10 would reveal a hidden 9 (`snapshot1: ()` then `snapshot2: (Figure(day='2026-03-10', … count=10),)`) | **FIXED** (§6) |
| F5 | Low/Info | `interfaces/cli_portal.py`, `adapters/portal_store.py` `seed_guest_counts` | The seeder reads `EYE_OF_RA_GUEST_RETENTION_DAYS` itself. Run with 366 while the service uses 90, it wrote days the service treats as expired. They are never shown, are `synthetic` only, and are deleted at the service's next purge. It does not check the guide's state | OPEN, documented; development seeding only |

### 2.2 Reviewer B: authorization, QR safety, guest consent

**Method and baseline.** TestClient on temporary stores. `guide.js` ran unmodified under a copy of the Node
harness that traps every storage and network API. Baseline of the eight T6 suites: 348 passed.

| ID | Severity | Where | Finding | Disposition |
|---|---|---|---|---|
| R-1 | Low | `interfaces/api_errors.py` `_host_name` (Milestone 11 code) | The Host guard ignored text after a loopback name: `localhost:8000@evil.example`, `[::1].evil.example` and `localhost:8000, evil.example` were answered 200 by an app built with the loopback names. A browser cannot send such a `Host` (it comes from the URL's authority), so the DNS-rebinding protection was not bypassed | **FIXED** (§6) |
| R-2 | Low | `adapters/portal_store.py` and `application/portal.py` `set_guide` | A re-approval overwrites the approved versions in `guides`, and an approval's audit record names the field `guide_status` only. So the log does not show which link and itinerary versions each approval covered | OPEN; for the approval and publication policy (D-045 item 10) |
| R-3 | Low | `static/guide.js`; `locales/guide/*.json` `counting.granted`, `counting.declined` | After agreeing, the page says the opening and places "are counted" even when an event got 500 or 429 or never arrived, and was refused with 410 (§4). After "Stop" it says "Nothing is counted", though an opening already in flight still completes | OPEN, text only: routed to the PA-T6.5 notice review. Nothing more is collected than stated |
| R-4 | Info | `adapters/portal_store.py` | A guide's code never changes. Withdrawing and approving again keeps it, and reactivating a suspended organisation shows its guides again without a new approval | OPEN; code rotation and an operator kill switch are listed as not built (D-045 item 10) |
| R-5 | Info | `application/portal.py` | Viewers and editors receive a guide's code (list and QR). Anyone with the code can send events, and editors may read figures | The F1 residual (§3) |
| R-6 | Info | `application/portal.py` | The organisation's name shown to guests is not bound by the approval; only an administrator can change it | OPEN; separation of duties holds |
| R-7 | Info | `interfaces/guest_api.py`, `application/guest.py` | Guide reads and refused events have no rate limit, and each opens a SQLite transaction. Local denial of service only: 300 unknown-code reads took 2.1 s | OPEN; edge rate limits are D-Q34 and D-045 item 10 |

### 2.3 Reviewer C: post-fix review

**Result.** All five fixes hold, with no regression: 368 tests passed and `openapi --check` CURRENT (28 paths,
contract unchanged).

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| C-1 | Low | The replay keys (`EventKeys`, 100,000, oldest forgotten first) are one store for every organisation. An organisation that has about 100,000 of its own events counted can learn, coarsely, whether others' counted events since one of its keys passed that number. The `GuestLimiter` docstring overclaimed ("its own figures tell it nothing about another's") | OPEN as a residual for D-Q45; docstrings corrected (`EventKeys`, `GuestLimiter`) |
| C-2 | Low | The regular deletion caught store errors only. Any other error ended it silently (retention stopped until a restart), and lifespan shutdown then failed (`exit raised RuntimeError`) | **FIXED**: any error of one turn is logged by its type and the next turn tries again. Test `test_the_regular_deletion_survives_an_unexpected_error` |
| C-3 | Info | Shutdown abandons an in-flight purge thread. It ends within the 5 s busy timeout; shutdown does not hang | none needed |
| C-4 | Info | "An hour at most" holds only while every deletion succeeds | wording corrected (`GUEST_PURGE_SECONDS`) |
| C-5 | Info | The regular deletion also runs when the portal was marked broken at start | harmless; none |
| C-6 | Info | `GuestGuide.limit_key` defaulted to `""`, so a future store that left it out would put every organisation on one limit (failing open) | **FIXED**: the field is required |
| C-7 | Info | The Host guard now refuses `localhost:` (empty port) and an unbracketed `::1` | accepted: browsers send neither, and an unbracketed IPv6 `Host` is not valid |

### 2.4 Reviewer D: the last changes

Scope: the last changes, each probed (203 tests of the guest, page and locale suites passed;
`check-locales` OK; `openapi --check` CURRENT; mypy and ruff clean on the changed modules). Verdicts:
- the regular deletion catching any error: **correct**. `CancelledError` is a `BaseException` and still ends
  the task; the log holds the error's type only.
- `limit_key` required: **correct**. One constructor, one `replace`, never in `GuestGuideOut`, a log or a
  `repr`.
- the deletion sentence: **the translations hold** (every CLDR plural form changed), **the claim needed a
  qualification** (D-F2, D-F3).
- the source link's class: **correct**. Set as a fixed class through `node()`; `guide.js` has no
  `innerHTML`, `insertAdjacentHTML`, `outerHTML` or `document.write`.
- the docstrings: **imprecise** (D-F4, D-F5).

| ID | Severity | Finding | Disposition |
|---|---|---|---|
| D-F1 | Low | `guest_purge_seconds` was not validated: at 0 a failing deletion spins (4,930 calls in 0.5 s in a probe). Only code sets it (default 3600) | **FIXED**: `create_app` refuses an interval that is not positive. Test `test_the_regular_deletion_needs_a_positive_interval` (0, −1, NaN) |
| D-F2 | Low | The start and hourly deletions run only when the portal is on: a service running with the portal off does not open the store and deletes nothing, so "while the service runs, or when it next starts" needs that qualification | **Documented** (RUNBOOK §6: the file of a stopped service, or of one running with the portal off, keeps expired figures until a service with the portal on starts). No figure can be read meanwhile. The page's wording goes to the PA-T6.5 notice review with R-3; the code was not changed to open the store when the portal is off |
| D-F3 | Info | "Within an hour" is the normal case; a failed turn waits another hour | the `GUEST_PURGE_SECONDS` docstring says so; the page's wording goes to the notice review |
| D-F4 | Low | The `EventKeys` docstring stated the replay-key residual imprecisely: an organisation needs no 100,000 events of its own. It resends one of its own keys and sees whether its own figure grows | **FIXED** (docstring) |
| D-F5 | Low | The `GuestLimiter` docstring said one organisation's events never decide whether another's are counted, which the shared replay keys contradict | **FIXED** (docstring: no per-minute limit is shared) |
| D-F6 | Info | Shutdown cancels the task at once; a deletion already in a worker thread finishes on its own (SQLite keeps it atomic) | none needed |

## 3. The small-count inference limit and its disposition

**What was reproduced.** Reviewer A tried every route an authorised viewer has.

| Vector | Result |
|---|---|
| (a) overlapping date ranges | **nothing recovered**. 670 queries; 10 hidden rows added at the same keys as shown ones; no answer changed; 1,676 nested pairs reconcile with shown figures only |
| (b) changing report filters | **nothing recovered**. Only `from` and `to` are read; eight other parameters are ignored and give identical answers |
| (c) generating controlled events | **exact recovery** (F1). Plus the cross-organisation variant through the shared limit (F2, fixed). The silent drop beyond the limits only makes the sender pace the events; replays add nothing |
| (d) sequential snapshots | **nothing recovered**, apart from the day-boundary race (F4, fixed). An ended day does not change; a purge removes a day's rows together; lowering and raising the retention brings nothing back |
| (e) combining guide and place totals | **nothing recovered**. No total includes a hidden row; the 2,000-row cap ignores hidden rows |
| (f) the same aggregate through other endpoints | **nothing recovered**. Organisation, guides, links, audit, QR, `/me`, the guest view and the CLI give no count |

**Disposition.**
- **The threshold of 10 is not a complete privacy guarantee.** Suppression hides small figures from a passive
  reader. It does not resist a member who sends events: anyone with a guide's code can send them, and the
  service cannot tell a guest from the organisation's own staff.
- **No narrow correction prevents this.** Resisting it needs events from verified guests only, or noise added
  before suppression. Both are product and legal choices for D-Q45, which stays OPEN; inventing either here
  would have meant inventing a policy.
- **The spec's wording ("counts below 10 suppressed in reports") is literally met.** The limit is recorded
  where it applies: D-045 item 9 (now stating this reproduction), `domain/guest_guides.py`, the guest notice
  ("someone who sends events … could still work out a smaller one"), RUNBOOK, PRODUCT_STATUS.md and here.
- **Constrained to synthetic and local use.** Figures are `synthetic` (the command line) or `local_preview`
  (this computer); guides answer only on the loopback origin. Public links, public QR codes, the embeddable
  view and any real analytics stay **BLOCKED** until D-Q45 decides.
- **No legal approval is claimed.** The retention value and the notice await counsel and fluent readers.

## 4. Consent and browser-network evidence

**Setup.**
- `eye-of-ra serve --port 8766` on loopback, with the portal on (`EYE_OF_RA_PORTAL_IDENTITY=fake`), a scratch
  store outside the repository, and the synthetic seed.
- A synthetic editor wrote an itinerary and a link; the synthetic administrator approved the guide over HTTP.
- The browser was the in-app Chromium.

The evidence comes from three places:
- the server's request log (`eye_of_ra.requests`, one line per request);
- the store's rows of origin `local_preview`, read with a read-only connection;
- the browser: Resource Timing (`responseStatus`) and the browser pane's network log.

**What was seen, in order:**

| Step | Browser | Server log | Store |
|---|---|---|---|
| Page opened (en) | guide, landmarks and catalog GETs; no POST; `document.cookie` empty; `localStorage` and `sessionStorage` empty | 1 `GET /v1/guest/guides/{code}` 200 | no `local_preview` row |
| "Allow counting", then "Show its sources" (Sphinx) | 2 POST, Resource Timing `responseStatus` 204 each (20 and 22 ms, empty body). The network log labels both `204 No Content [FAILED: net::ERR_ABORTED]` | 2 POST 204 | `opened` 1, `landmark_viewed lm_great_sphinx` 1 |
| Language switched to Arabic (`history.replaceState`, no navigation) | no new POST; agreement kept ("إيقاف الاحتساب" shown) | nothing new | unchanged |
| "Show its sources" (Qaitbay) and `location.reload()` in the same task | after the reload, the agreement is back to "ask"; no POST; no storage | 1 POST 204 (the event left before the reload) | `landmark_viewed lm_qaitbay_citadel` 1 |
| Guide withdrawn over HTTP by the synthetic administrator while the page is open; then "Allow counting" and a place | the page still says "Thank you. This opening and the places you open are counted…" | 2 POST **410** | unchanged: nothing counted |

**Why Chromium writes `net::ERR_ABORTED`.** Four probes were sent from the page itself, with the same options as
`guide.js` and one fixed event key. The first counts once; the replays count nothing.

| Probe | What the page does with the response | Network log | Resource Timing |
|---|---|---|---|
| B | reads the (empty) body | `204 No Content` | 204 |
| A | nothing, as `guide.js` does (`fetch(…).catch(() => {})`) | `204 No Content [FAILED: net::ERR_ABORTED]` | 204 |
| C | awaits the response, keeps a reference, never reads it | `204 … [FAILED: net::ERR_ABORTED]` | 204 |
| D | awaits the response, never reads it | `204 … [FAILED: net::ERR_ABORTED]` | 204 |

The server answered all four (4 POST 204), and the store counted exactly one (`opened` went from 1 to 2).

**Conclusion.**
- **The label is the browser's, not a cancelled request.** It appears whenever a response body is never read:
  the browser releases the unread, empty body and records that as a failure. The request completed: the fetch
  resolved with 204 and the server counted it once.
- **No duplicate and no retry.** `guide.js` sends each event once, with a fresh key, and never retries;
  reviewer B confirmed this under the Node harness, including after 500, 429 and an unreachable server.
- **The UI reports neither success nor failure of an event.** It does not wait for one.
- **No change was made.** The privacy semantics were not changed to remove a cosmetic log label.

**Navigation, closure, sign-out.**
- **No sign-out on the guide page.** It has no sign-in: guests are anonymous.
- **A reload or navigation ends the agreement.** It is held in memory only, so nothing is counted on the next
  page until the guest agrees again.
- **An event in flight at a reload is a race.** One that already left may arrive (it did here); one that had
  not may be lost. Lost events are not resent, so the result can undercount but never collects more.
- **A withdrawn or changed guide counts nothing** (410).

**Checked by the tests and by reviewer B**, and seen again in Chromium (§10):
- no event before explicit consent;
- exactly one opening per opening of the page and one view per place;
- no persistent guest identity;
- no cookie or local storage;
- no request to another origin;
- nothing counted after "Stop" or "Do not count";
- no event of one organisation's guide counted against another.

The finding that the page says "are counted" even when nothing was counted is R-3 (Low, routed to the notice
review).

## 5. QR, publication and authorization

Reviewer B's verdicts, each backed by a probe:

- **Ownership and decisions: pass.**
  - Approval by A's editor or viewer is 403. B's administrator, the outsider and the operator get 404, also with
    an operator membership row written straight into the file. No token is 401.
  - Missing versions are 422; a stale link or itinerary version is 409 `edited_since`. `published`, `public`,
    `draft`, `changed` or an extra `publish` field are 422.
  - A no-op itinerary save makes the guide `changed`: guests get 410 and the QR code 409.
  - The editor cannot withdraw (403) or delete an approved link (409 `guide_exists`).
  - Each decision is audited in its own organisation only.
- **Anonymous access: pass.**
  - The guest view holds only its nine documented fields: no `org_`, `lnk_`, `iti_` or `usr_` identifier, no
    cookie, no CORS header.
  - Events naming a place outside the guide, or with a `tenant_id` field or hostile values, are 422 with
    nothing echoed and no row added. A replayed key counts once. Counted rows land only in the guide's own
    organisation.
  - `Origin` and `Sec-Fetch-Site` checks: same-origin 204; another port, cross-site or `null` 403.
- **QR codes: pass.**
  - Read independently (`tests/qr_reader.py`), a code holds exactly the guest address (version 4, level M, 33
    modules). No secret, tenant, link, itinerary or user identifier, token or name is in it.
  - The code used as a bearer token or in a portal path gives 401. In Chromium, the portal's canvas decoded to
    exactly the guide's local address (§10).
- **No publication: pass.**
  - `GuideStatus` is `draft`, `preview`, `changed`, `disabled`; no route, permission or state publishes.
  - `FAKE`, `production`, a missing or 31-byte secret, or a missing store are refused.
  - With the portal off, every guest route is 404. `serve` refuses a non-loopback host.
  - A tenant administrator is not treated as a publisher.
- **Safe errors: pass.**
  - A 2 KiB body is 413; a chunked 2.5 KiB body without a length is 413; a slow body gets 408 after 10 s.
  - No hostile value is echoed; the log records exception types only.
- **The Host guard (R-1): fixed.** A `Host` header must be exactly one name, or one bracketed IPv6 address,
  with an optional port.
- **Dependency: pass.**
  - `segno` 1.6.6, BSD-3-Clause per its bundled licence and classifier.
  - `uv.lock` changed by +11/−0 lines, `segno` only (108 → 109 packages), with sdist and wheel hashes.
  - `uv lock --check` is current (§11).
  - The hashes were not compared with PyPI, which needs the network.

## 6. Tenant and privacy tests added by this review

Every fix has a regression test. Each test was shown to fail when its fix is undone, through a mutation on a
copy of the tree (§8):

| Test | Fix | Mutation that fails it |
|---|---|---|
| `test_guest_api.py::test_one_organisations_events_never_decide_whether_anothers_are_counted`: A uses up its 20 events of a minute over ten guides; its eleventh guide is not counted, B's event is | F2 | X1, X2, R9b, R10b |
| `test_guest_api.py::test_the_guest_limiter_counts_per_guide_and_per_organisation_per_window_of_its_clock` (rewritten for the new signature; organisation 2 keeps its own limit) | F2 | C5b |
| `test_guest_store.py::test_the_limit_key_names_an_organisation_inside_this_process_only`: one key per organisation, 32 hex characters, no identifier in it, not in the guide's `repr` | F2 | X2, X3 |
| `test_guest_store.py::test_expired_figures_are_deleted_while_the_service_runs_without_any_request` (no request is made; the expired row is gone) | F3 | X4 |
| `test_guest_store.py::test_the_regular_deletion_survives_an_unexpected_error` (a `RuntimeError` in one turn; the loop goes on; shutdown is clean) | C-2 | X7 |
| `test_guest_store.py::test_an_event_is_written_to_the_day_current_once_its_write_lock_is_held` (the clock passes midnight while the lock is awaited) | F4 | X5 |
| `test_api_middlewares.py::test_the_host_guard_answers_only_names_of_this_machine`, five cases added: each was accepted by the old parser (checked against `git show HEAD:…api_errors.py`) | R-1 | X6 |
| `test_guest_store.py::test_the_store_itself_refuses_an_editors_guide_decision` | A3, A3+A4 | A3, A3+A4 |
| `test_guest_store.py::test_the_service_refuses_an_editors_guide_decision_before_asking_the_store` | A4 | A4 |
| `test_guest_store.py::test_the_store_itself_never_returns_a_figure_below_ten` | F1 (mutation) | F1 |
| `test_guest_store.py::test_the_service_never_shows_a_figure_below_ten_that_a_store_returned` | F2 (mutation) | F2 |
| `test_page_guide.py::test_a_sources_link_on_its_own_line_is_a_touch_target` | the 44-pixel finding of §10 | X8 |
| `test_guest_store.py::test_the_regular_deletion_needs_a_positive_interval` | D-F1 | (a refusal: the test fails without it) |

**Tests updated, none weakened:**
- `test_page_guide.py` expects the reworded deletion sentence.
- `test_locales.py` expects the catalogs' new patch versions.
- `tests/js/page_harness.js` records the classes of a guide's links.
- The tenant matrix of `test_portal_api.py` (205 cases) and the guest suites run unchanged.

**The F2 design.**
- **The key.** The guest's transaction gives an opaque key of the guide's organisation:
  `GuestGuide.limit_key`, an HMAC-SHA256 of the tenant identifier under a random key drawn anew in every
  process. It is never in a response, a log or the value's `repr`, and it is required.
- **The limit.** `GuestLimiter.admit(guide, organisation)` keeps one count per guide and one per
  organisation.
- **No identifier leaves the guest's transaction.** D-045 item 1 holds: the key cannot be turned back into one
  or linked across restarts.

## 7. Real-model test-count reconciliation

| Run | Exact command | Result |
|---|---|---|
| T5 final review and closeout (2026-11-18) | `EYE_OF_RA_RUN_MODEL_TESTS=1 HF_HUB_OFFLINE=1 .venv/Scripts/python.exe -m pytest tests/integration/test_demo_real.py tests/integration/test_encoder_real.py tests/integration/test_gate3_cli.py tests/integration/test_pipeline_real.py tests/unit/test_settings.py -o addopts="-q" --no-cov -p no:cacheprovider` | 39 passed |
| T6 report (2026-11-18) | `EYE_OF_RA_RUN_MODEL_TESTS=1 HF_HUB_OFFLINE=1 .venv/Scripts/python.exe -X utf8 -m pytest -o addopts= -p no:cacheprovider -q tests/integration/test_demo_real.py tests/integration/test_encoder_real.py tests/integration/test_gate3_cli.py tests/integration/test_pipeline_real.py` | 30 passed |

**The nine tests that differ are the nine tests of `tests/unit/test_settings.py`,** which the T6 run left out.
Collected with the variable set: `test_demo_real` 6, `test_encoder_real` 1, `test_gate3_cli` 19,
`test_pipeline_real` 4, `test_settings` 9 (30 + 9 = 39).
- **They are not model tests.** They check the settings, among them that the gate variable is read, and they
  run, and passed, in every ordinary suite run (alone without the variable: 9 passed).
- **Nothing was removed, skipped or excluded.** The five files hold the same test functions as at `e28938a`.
  Their only change is the contract version `test_demo_real.py` expects, 1.4.0 → 1.5.0, which follows the
  contract's minor raise.

**The complete earlier selection (39) was run again:**
- before this review's changes: 39 passed in 133.95 s;
- on the final tree: **39 passed in 143.40 s**, with the same command.

## 8. Mutation survivors and the closeout mutations

**The T6 report's final round was 56 of 62 killed;** that result stands for that tree. The runner copies the
working tree, applies one mutation at a time to the copy, runs the tests that should catch it, and never
writes the working tree.

**The six survivors, examined:**

| ID | Invariant | Why it survived | Independent safeguard | Combined mutation | With this review's tests |
|---|---|---|---|---|---|
| A3 | The store refuses a guide decision from a grant without `manage_guides` (CLAUDE.md: the store re-checks every call) | the service's own `require(grant, MANAGE_GUIDES)` refused first; the audit record's permission check refuses too | service check (A4), audit permission (A10) | A3+A4+A10 killed (round 2) | **killed** by `test_the_store_itself_refuses_an_editors_guide_decision` |
| A4 | The service refuses before it asks the store | the store's check refused | store check (A3), audit permission (A10) | A3+A4+A10 killed | **killed** by `test_the_service_refuses_an_editors_guide_decision_before_asking_the_store` |
| A3+A4 | An editor never approves or withdraws | the audit record's permission check (`MEMBER_ACTIONS`) still refused | A10 | A3+A4+A10 killed | **killed** by the store test |
| F1 | No figure below 10 leaves the store | the service filtered again | service filter (F2), response model `ge=10`, page | F1+F2 killed (round 1) | **killed** by `test_the_store_itself_never_returns_a_figure_below_ten` |
| F2 | The service never shows a figure below 10 | the store never returned one | store filter (F1), response model | F1+F2 killed | **killed** by `test_the_service_never_shows_a_figure_below_ten_that_a_store_returned` |
| R2 | A figure past its last kept day is never read | the read runs in the same write transaction right after `_purge_counts`, which deletes `keep_until < today OR day < kept_from`; the read's `keep_until >= today` is that condition's complement | the purge (R3) | R2+R3 killed (round 2) | **survives: an equivalent mutant** under the current transaction (no observable behaviour). The read filter stays as a second layer |

None of the six is an untested security invariant now. The material ones were stated directly by four new
tests, and R2 is equivalent.

**Runs:**

| Run | Tree | Mutations | Result |
|---|---|---|---|
| The six survivors again | the T6 tree plus the four survivor tests | A3, A4, A3+A4, F1, F2, R2 | baseline 395 passed; **5 of 6 killed**; R2 survives (equivalent) |
| Closeout mutations | after the F2, F3, F4 and R-1 fixes | C5b, R9b, R10b (re-anchored), X1–X6 | baseline 442 passed; **9 of 9 killed** |
| Every mutation | the same tree | 62 earlier + 9 closeout = 71 | baseline 442 passed; **68 of 71 killed**; R2 survived (equivalent); C5 and R10 **not applicable** (the lines they mutate were rewritten by the F2 and F4 fixes; their re-anchored forms C5b and R10b are killed). R9's original form is killed only because it calls `admit()` without the new argument; R9b is its meaningful form, and is killed |
| Last changes | the final source | X7 (C-2), X8 (touch target), X1 and X4 again | **4 of 4 killed** |

**The result on record:**
- The T6 report's round: 56 of 62, unchanged.
- On the final code every applicable mutation is killed except R2, which is equivalent.
- Not every one of the 62 is caught: R2 is not, and C5 and R10 no longer exist in their original form.

## 9. Retention behaviour

- **The provisional 90-day limit is enforced, and was so before this review.**
  - A figure is written with its last kept day, the earliest any write gave it.
  - Reports refuse a period older than the retention, and read only kept rows.
  - A day is reportable through day + 89 and refused from day + 90 (reviewer A).
- **Deletion while the service runs (F3, fixed).** Expired figures are deleted:
  - at the service's start;
  - every hour while it runs, whatever requests arrive, by a task of the application's lifespan (it runs under
    `serve`: the log shows "Application startup complete"; any failure of one turn is logged by its type and
    the next turn tries again);
  - whenever figures are counted or read.

  They are deleted from the file (`secure_delete`), not hidden, so an expired figure stays in the file about an
  hour after its last kept day.
- **Limit, documented.** The file of a *stopped* service, or of one running with the portal off (which does not
  open the store), keeps expired figures until a service with the portal on starts (RUNBOOK §6, D-F2). No
  figure can be read meanwhile.
- **No alternate path brings them back.** After a restart at 30 days, nor at 90 again, nothing came back, and
  no marker bytes were left in the file. The guest transaction writes today only, and the seeder `synthetic`
  rows only (F5).
- **Ended UTC days only.** Every malformed or out-of-range period gives 422: reversed, today, future, 93 days,
  before the kept period, Feb 30, a trailing space, a leading `+`, full-width digits. In Chromium the date
  fields stop at yesterday, and asking for today is refused by the page (§10).
- **Counts reconcile.** Accepted 554 = stored 554 over 3 days, 2 organisations, replays, limit drops and
  invalid events; each report equals its organisation's stored rows of 10 or more.
- **Replays.** A key counts once. A key returns after a day or a restart (documented), and the keys are one
  store for every organisation (C-1).
- **No guest identifier.** The columns are tenant, link, day, event, place, origin, count and last kept day.
- **No cross-organisation reach.** 12 attempts across paths and parameters gave 404 or the caller's own data.
- **Enforcement is not approval.** The 90-day value is a provisional development value. **PA-T6.4 stays
  PARTLY MET** pending D-Q45's legal review.

**Wording.** The deletion sentence of the guest notice (`counting.kept`) and of the partner page
(`figures.kept`) said "the next time the service starts, counts or reports". It now reads "within an hour
while the service runs, or when it next starts", in all four languages:
- the French, Spanish and Arabic sentences are drafts;
- the guide catalogs are now 1.0.1 and the portal catalogs 1.1.1 (reworded texts raise the patch number,
  LOCALIZATION.md §1.2).

## 10. Browser and language results (final Chromium smoke test)

**Setup.** In-app Chromium against `eye-of-ra serve` on `127.0.0.1:8766`, with a fresh scratch store, the
synthetic seed and synthetic development tokens. The checks were run as DOM measurements.

| Check | Result |
|---|---|
| `/portal` sign-in (synthetic administrator A) | organisations, profile, members, itineraries, links, guide states, figures and audit shown |
| QR preview | "Show the QR code" opens the dialog, focus on its title; closing returns focus to the button. The canvas (328 px, 33 modules, scale 8, quiet zone 4), sampled module by module and read by `tests/qr_reader.py`, gives exactly `http://127.0.0.1:8766/guide?x=<code>` |
| PNG export | `guide-qr-giza-morning.png`, `image/png`, 5,048 bytes, 328 × 328, PNG signature checked, captured in the page through `URL.createObjectURL` and the anchor's `click` without saving a file. A first attempt restored the anchor too early (the blob takes about 1.1 s), so the page may have started a real download of that file; none was found in Downloads, Desktop, Documents, the app's folders or Temp |
| Approval and withdrawal confirmation | the page asks with `window.confirm`, which the in-app browser suppresses (it returns false), so the test replaced it. Cancel → still a draft. OK → "approved for guests on this computer (local preview). Not published." Withdraw (OK) → "withdrawn. Guests see that it is not available." The question texts were recorded |
| Changed state | an editor's no-op itinerary save over HTTP → guests 410, QR 409; the portal shows "changed since it was approved…" with no QR button; re-approval (confirmed) restores the preview |
| Disabled state on the guest page | "This guide is not available at the moment…", no counting question, no request |
| Consent controls (`/guide`, en) | nothing sent before a choice; "Allow counting" → exactly one POST (204), focus moves to "Stop counting"; after "Stop", opening a place sends nothing; no cookie, `localStorage` or `sessionStorage` |
| Figures date filter | the date fields stop at yesterday (UTC). The default shows 2026-10-21 to 2026-11-17: 25 figures, 298 openings shown. One day (2026-11-17): 2 figures, 36 openings. Asking for today is refused ("Give both days, the last one yesterday or earlier (UTC)…") |
| Organisation switching and a sign-in race | sign in as A, open A, sign out while A is still loading, sign in as B, open B: only "Synthetic Travel Beta (fictional)" and B's (empty) figures; nothing of A in the page |
| Reload | the page is signed out again; no storage, no cookie |
| No external requests | 0 requests to another origin on `/portal` and `/guide` (Resource Timing) |
| Mobile, 375 px | `/portal` en (B, 21 controls) and ar (A, 37 controls; 39 with the QR dialog open): **no overflow, no control under 44 px, none clipped**. `/guide` ar with both places' sources open (15 controls) and en (15): no overflow, none under 44 px, none clipped |
| Arabic | `dir="rtl"`, `lang="ar"`, Arabic-Indic digits in the guest notice; partner-page figures in Western digits and ISO dates (as documented) |

**Defect found and fixed: the source link was not a touch target.** On `/guide` with a place's sources
open, "Read the source" (a link on a line of its own) was 100 × 19 px. The earlier T6 browser pass measured the
guide with no sources open, so its statement "no control under 44 px" did not cover this state. The link now
takes the tourist page's existing rule for such links (`.inline-target`, 44 CSS pixels), and measures 100 × 44
px. Test: `test_a_sources_link_on_its_own_line_is_a_touch_target` (mutation X8).

**Page sizes (bytes on disk, measured as the size tests measure them):**

| Page | T6 report | Final | Change |
|---|---|---|---|
| Tourist page (`index.html`, `app.css`, `app.js`, `locales/en.json`) | 174,828 | **174,828** | none (budget 176 KiB) |
| Guide page (`guide.html`, `app.css`, `guide.css`, `guide.js`, `locales/guide/en.json`) | 62,225 | **62,273** | +48: the link's class (+28) and the longer deletion sentence (+20); budget 64 KiB |
| Partner page (`portal.html`, `app.css`, `portal.css`, `portal.js`, `locales/portal/en.json`) | — | 122,934 | not budgeted |

**Not verified:**
- Safari, Firefox, real phones and a screen reader;
- the native `confirm` dialog itself (it is suppressed in the in-app browser);
- an actual saved PNG file.

French, Spanish and Arabic stay unreviewed drafts.

## 11. Full verification on the final tree

Run on the final source (`reports/product_t6_source_snapshot_v2.json`), Windows 11, Python 3.13.9, CPU only.
Each command's output was written to a file and read back.

| Check | Command | Result |
|---|---|---|
| Lint | `ruff check .` | All checks passed |
| Formatting | `ruff format --check .` | 280 files already formatted |
| Types | `mypy` (strict, `src` and `tests`) | no issues in 239 source files |
| Architecture | `lint-imports` | 5 contracts kept, 0 broken (the import contract keeps the T6 modules from the corpus and the answer layer) |
| Tests and coverage | `pytest --cov --cov-report=term-missing` | **1828 passed, 14 skipped, coverage 91.3 %** (the 14 skips are 12 gated real-model tests and 2 symbolic-link tests that this Windows account cannot run). The T6 report had 1,812 passed, 14 skipped, 91.25 %: +16, exactly this review's tests (9 store, 1 API, 5 Host cases, 1 page) |
| Real-model tests | the T5 baseline's five files (§7) | **39 passed** in 143.40 s |
| Front end (Node.js) | in the suite: `test_page_guide.py`, `test_page_portal_guides.py`, `test_page_portal.py`, `test_demo_page_script.py`, `test_page_locales.py`, `test_page_mobile.py`, `test_page_discovery.py` | passed (part of the 1,828) |
| Tenant isolation, QR, privacy, consent | in the suite: `test_portal_api.py` (205 cases), `test_guest_api.py`, `test_guest_store.py`, `test_guest_concurrency.py`, `unit/test_guest_guides.py`, `architecture/test_portal_boundaries.py` | passed |
| API contract | `eye-of-ra openapi --check` | CURRENT, 28 paths (contract 1.5.0; this review changed no route, model or error code) |
| Languages | `eye-of-ra check-locales` | RESULT: OK (tourist catalogs 1.5.0, portal 1.1.1, guide 1.0.1; 342, 202 and 45 messages) |
| Registry, manifests, corpus | `validate-registry`; `validate-manifest` 0.2.0 and 0.1.0; `check-corpus --questions data/corpus/eval/questions-0.1.0.json` | RESULT: OK each |
| Gate 3 report | `gate3-report --check`; `--check-manifest reports/milestone_09_reproducibility.json` | CURRENT (`e5d25488958e`); CURRENT (10 files) |
| Answer audit package | `answer-audit-package --check` | CURRENT (`6f3f3976bda8`); audit DELEGATED / PENDING |
| Lock file | `uv lock --check` | 109 packages, current (`segno` the only addition of T6) |
| Dependency audit | `pip-audit` | No known vulnerabilities found (the project itself is not on PyPI and is skipped) |
| Secret scan | a pattern-based scan written for this closeout (no dedicated scanner is installed, and none was downloaded) over the 73 files, plus a search for the owner's e-mail, local paths, development tokens and this session's synthetic secret | 23 pattern hits, all benign: CI run addresses, the test `Host` value `localhost:8000@evil.example`, labelled synthetic test secrets present since T5, a constant's name, the base64 alphabet, `pw@example.invalid`. No token, key, personal address, local path or session secret |
| Source snapshot | `source-snapshot --check reports/product_t6_source_snapshot_v2.json` | **SAME** (`9b06c13e…`, 266 files). Against the first T6 snapshot: DIFFERENT, 22 files, by design (this review's changes) |

**Coverage of the modules this review changed:**
- `application/guest.py` 100 %;
- `domain/guest_guides.py` 100 %;
- `interfaces/api_errors.py` 99.7 %;
- `interfaces/guest_api.py` 95.8 %;
- `adapters/portal_store.py` 93.1 %;
- `adapters/qr_codes.py` 89.5 %.

**Run locally but not in CI (`.github/workflows/ci.yml`):**
- the real-model tests (gated; weights are not in CI);
- `gate3-report --check` and `--check-manifest`, and `answer-audit-package --check` (CI regenerates the
  Gate 3 figures and runs the suite, whose tests compare them);
- `validate-manifest` for slice 0.1.0;
- `uv lock --check` (CI installs with `uv sync --locked`, which fails on a stale lock);
- `source-snapshot --check`;
- the secret scan (no secret scanning is configured in CI);
- the browser checks and the mutation runs.

## 12. Research and snapshot integrity

- **Research data untouched.** No research data, test or holdout image, model weight, threshold, calibration,
  preregistration, ledger, evidence corpus, benchmark or landmark fact was touched. The test split and the
  holdout were not read.
- **Research checks current.** `gate3-report --check` and `--check-manifest` are CURRENT; `answer-audit-package
  --check` is CURRENT (§11).
- **This review's snapshot.** `reports/product_t6_source_snapshot_v2.json` records the final tree:
  source `9b06c13e0d5bb3d16543f9e31af454b6832c7ccf6d2a14e2052365759a43e5f2`, 266 files under `src`, `tests`, `pyproject.toml` and `uv.lock`; `--check` → **SAME**.
- **Earlier snapshots kept unchanged.** The first T6 snapshot reports DIFFERENT by design (this review's
  changes). T5 v3 and every earlier snapshot report DIFFERENT by design too, and none was overwritten.

## 13. Files

**This review changed, within the T6 inventory:**
- `src/eye_of_ra/interfaces/api.py` (the regular deletion: lifespan, any error retried; per-organisation
  limit), `api_errors.py` (R-1), `guest_api.py` (`GuestLimiter`), `src/eye_of_ra/application/guest.py`
  (the limit key, the day after the lock, docstrings), `src/eye_of_ra/domain/guest_guides.py`
  (`GuestGuide.limit_key`), `src/eye_of_ra/adapters/portal_store.py` (`_limit_key`),
  `src/eye_of_ra/config/settings.py` (a stale "then 429" corrected), `static/guide.js` (the link's class), and
  the eight guide and portal catalogs (the deletion sentence; versions).
- Tests: `tests/integration/test_guest_store.py`, `test_guest_api.py`, `test_page_guide.py`,
  `tests/unit/test_locales.py`, `tests/js/page_harness.js`, and `tests/unit/test_api_middlewares.py` (the one
  tracked file outside the earlier T6 inventory).
- Documents: `DECISIONS.md` (D-045 items 7, 8, 9; the closeout), `ARCHITECTURE.md`, `RUNBOOK.md` §6,
  `LOCALIZATION.md` §1.12, `PRODUCT_STATUS.md`, `IMPLEMENTATION_STATUS.md`, and a pointer in
  `reports/product_t6_guest_guides_analytics.md`.
- New: this report and `reports/product_t6_source_snapshot_v2.json`.

**Totals:** the T6 change is 50 modified tracked files and 23 new files, 73 in all. The unrelated root file is
excluded and untouched.

## 14. Acceptance, decisions and gates

| ID | Criterion | Status |
|---|---|---|
| PA-T6.1 | Before consent, no analytics request | **MET within the tested local scope** (Node.js scenarios, Chromium on loopback); other browsers and devices NOT VERIFIED |
| PA-T6.2 | Never stored: photographs, question text, precise locations, device identifiers | **MET within the tested local scope** (synthetic data); not verified on a deployment |
| PA-T6.3 | Counts below 10 suppressed in reports | **MET for the currently defined report outputs**, with the inference limitation recorded (§3, D-045 item 9): suppression is not a complete privacy guarantee |
| PA-T6.4 | Retention limited, enforced and tested | **PARTIAL**: enforced (now also while the service runs) and tested with a provisional 90-day value; the limit itself awaits D-Q45's legal review |
| PA-T6.5 | Privacy notice in four languages reviewed by a fluent reader | **NOT MET**: unreviewed drafts; fluent-reader and legal review PENDING |
| — | Scope: links, QR codes, embeddable view | links and QR codes for the **local preview only**; public links, publicly distributable QR codes and the embeddable view **BLOCKED** |

**Decisions and gates:**
- **Decisions.** D-044 and D-045 stay **Proposed**. D-Q34, D-Q42, D-Q43, D-Q44 and D-Q45 stay **OPEN**.
  D-Q4, D-Q14, D-Q20, D-Q30 and D-Q31 were not answered.
- **Product checkpoints.** P1 and P2 are **NOT PASSED**; P3 is **NOT REACHED**. **T6 is NOT PASSED;** T5 stays
  NOT PASSED.
- **Research gates, unchanged.** AC-1 partly met; AC-4 not met; AC-10, AC-11, AC-12 and AC-14 DELEGATED /
  PENDING; Gate B OPEN; Gate 2's independent evaluation OPEN; Gate 3 NOT PASSED.
- **Not an approval.** Model reviews do not replace external human or company approval. Nothing here is
  production approval.

## 15. Remaining release blockers and open findings

**T6:**
- the F1 residual (D-Q45: verified events or noise, or accept and disclose);
- the replay-key residual C-1;
- retention and notice approval (D-Q45, PA-T6.5);
- the stopped-service file;
- R-2 (approval versions not in the audit record);
- R-3 (the "are counted" text);
- R-4 (no code rotation or kill switch);
- R-6, R-7 and F5;
- public hosting and addresses (D-Q44, T7);
- the embeddable view (BLOCKED).

**Carried from T2–T5, all still open:**
- answers in the visitor's language;
- a screen-reader pass and real-device checks;
- a map and dated visiting facts (D-Q43);
- production authentication and identity (D-Q34, D-Q42);
- the SQLite direct-file-write trust boundary (a process with write access to the file can change
  authorization records; T6 does not solve this, and no database migration was made).

## 16. Closeout

The owner authorised a narrowly scoped final review and, only if every required check passed, a restricted
T6 commit, a normal push and the GitHub Actions verification. This covers no deployment, public publication,
real business, guest tracking, external service, T6 product acceptance or P1/P2, and T7 was not begun.

**The commit condition was met.**
- **Defects.** No Critical, High or material Medium engineering defect is unresolved: the two Medium findings
  (F2, F3) are fixed with tests. F1 is a documented design limit for the owner's D-Q45 decision, not an
  engineering defect a narrow change could fix; it keeps public use BLOCKED (§3).
- **Checks.** Every required regression and safety check passed (§11).

**Staging.** By explicit file names only, from a reviewed list of 73 files: the 70 of the T6 inventory,
`tests/unit/test_api_middlewares.py`, this report and `reports/product_t6_source_snapshot_v2.json`. That list
equals every changed or new file in the tree except the unrelated root file, which was not staged. Checked
before the commit:
- the staged list (73 files) and its diff statistics;
- `git diff --cached --check` (no whitespace error);
- line endings (no CRLF in any staged file);
- file types: Python, JSON, Markdown, JavaScript, CSS, HTML, `pyproject.toml`, `uv.lock` only;
- no SQLite store, log, screenshot, temporary browser file, image, weight, research dataset or `.env`;
- the dependency change (`segno` 1.6.6 only) and the lock (`uv lock --check` current);
- the source snapshots (v2 SAME);
- the secret scan (§11);
- only synthetic organisations, people and figures; no real business information or credential.

**Commit message:** `feat: add synthetic QR guest guides and privacy-safe analytics`, with the session's
attribution line. Pushed normally to `origin/main`: no amend, rebase, force-push or tag.

The commit's SHA, its parent (`e28938a`) and its GitHub Actions run are verified after the push and reported
outside the commit, as at T4 and T5.
