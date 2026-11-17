# Tourism product T5: final tenant-isolation security review

**Date:** 2026-11-17 to 2026-11-18.

**Scope:** a narrowly scoped, independent review of T5's synthetic partner portal before any Git closeout:
cross-organisation isolation, the page's asynchronous behaviour, persistence-layer tenancy and authorization.
No feature was added, T6 was not begun, and no real business, identity or deployment was used.

**State:**
- **Reviews.** Two fresh reviewers (page; store and API) reviewed the portal. The fixes were then checked
  in turn by three more fresh reviewers (post-fix review, focused check, narrow check), and the last two
  small fixes by a sixth (§8).
- **Checks.** Every fix has a regression test that fails on the earlier code. Four rounds of mutations were
  run (§9), and two Chromium smoke tests in English and Arabic (§7); the second, on the final page, found
  and confirmed the fix of one more defect.
- **Committed and pushed in the owner-authorized restricted T5 engineering closeout (2026-11-18, parent
  `4f1f4d1`, §16); not deployed. T5 is NOT PASSED** (§12).

- This is a code review backed by probes and tests on synthetic data. It is not a penetration test, a
  production identity validation or an accessibility certification.
- Every number below comes from a command or a browser measurement run in this session.
- The code that ran is recorded by `reports/product_t5_source_snapshot_v3.json`, the committed tree (§16).
  `reports/product_t5_source_snapshot_v2.json` records the tree before the closeout's one added test. The
  first T5 snapshot, `reports/product_t5_source_snapshot.json`, is the tree before this review. Both are
  kept unchanged and report DIFFERENT by design.

## 1. Preflight

| Check | Result |
|---|---|
| Repository | `E:\Blitz Eye Of Ra`, branch `main`, remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git` |
| HEAD, `origin/main` | both `4f1f4d184b1cf1b69330d33c7cd60fa2b1577908` (`git rev-parse HEAD`, `git ls-remote origin refs/heads/main`) |
| T4 CI | run #19 (https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/44106511823): "Success", commit `4f1f4d1`, 2m 48s (read in the browser) |
| T5 snapshot at the start | `source-snapshot --check reports/product_t5_source_snapshot.json` → SAME (`cf6e4751…`) |
| T4 snapshot | `reports/product_t4_source_snapshot.json` unchanged in git (`git diff --stat` empty); its check reports DIFFERENT by design (T5 changed the tree) |
| Root file | `tone 4 end-to-end vertical slice…`, 4,916 bytes, untouched and unstaged |
| Staged | nothing (`git diff --cached --name-only` empty) |

The changed-file inventory at the start was the T5 inventory: 33 modified tracked files and 25 untracked
T5 files (`git status --porcelain=v1 -uall`: 59 lines, the root file included). §10 lists the files
this review changed and added.

## 2. Independent reviews

Two fresh reviewers ran in parallel. Neither had implemented the fixes they reviewed, and both were
read-only for the repository; their probes are under the session's scratch folder (`review5\page`,
`review5\store`).

**Page reviewer** (async isolation of `portal.js`, 63 deterministic hold-and-release scenarios through
`tests/js/page_harness.js`):

| ID | Severity | Finding |
|---|---|---|
| H1 | **High** | Signing in again without signing out kept the previous user's open organisation on the page (title, profile, members, itineraries, links, audit and admin controls); its writes then went out with the new user's token. After a refused token, the next sign-in brought the old organisation back |
| H2 | **High** | A late `/me` answer replaced the current identity and organisation list while the newer token was kept; a late refusal of an earlier attempt signed the current user out |
| M1 | Medium | Operator calls were not tied to a sign-in: success messages, cleared fields, a reload with the next user's token, and a late 401 signing the next user out |
| M2 | Medium | The busy flag survived sign-out: one user's pending change blocked the next user's operator actions, and the reverse |
| M3 | Medium | Re-opening the same organisation (A → B → A) let the older answer overwrite the newer one, including the role; a change ending into a re-opened organisation built one with no id |
| L1 | Low | `change()` sent its reload GET after its view was gone (with another user's token or `Bearer null`) |
| L2 | Low | An unknown role on reload kept the old role; a lowered role left the admin lists, hidden, in the page |
| N1 | Info | Not determinable in the harness: a profile form not refilled while focused could save stale values at a newer version |

It confirmed that the earlier fix holds for organisation switches within one sign-in: a late answer of A
never reached B, and every write went to the organisation shown, with its own identifiers and versions.

**Store and API reviewer** (eight probe files: store isolation, revocation, concurrency, tokens, raw SQL,
an HTTP matrix of 18 routes × 8 actors, the gate, edge cases): **no Critical, High or Medium finding.**

| ID | Severity | Finding |
|---|---|---|
| F1 | Low | `check()` did not detect dropped or planted triggers, views or indexes, and a schema changed after start-up was still served |
| F2 | Low | Sign-out is in the page only; a copied token stays valid until it expires (60 minutes by default) |
| F3 | Low | The same-origin guard read `Sec-Fetch-Site` only, not `Origin` |
| F4 | Info | An operator account with a membership planted by raw SQL could read the organisation's content |
| F5, F6 | Info | A grant is not re-checked inside its own transaction; a read snapshot lasts one request |
| F7, F8 | Info | Non-ASCII token text raised `UnicodeEncodeError`; three other base64 spellings of a signature were accepted |
| F9–F13 | Info | The store returns more operator fields than the API shows; global id uniqueness; a secret checked by length only; the command line can suspend an organisation's only administrator; the operator may enrol an account it controls (audited) |
| F14 | Info (inherent) | A process with write access to the SQLite file bypasses tenancy |

Its ten persistence verdicts (§5) and the HTTP verdicts (§7) were VERIFIED, with the qualifications F5
and F6.

## 3. Cross-organisation save-race evidence

- **Before the fixes** (page reviewer): within one sign-in, A → B with A's answers held. Every write kind (profile,
  member role, member removal, itinerary create, edit and delete, link create, edit and delete) went to
  the organisation shown, with its own version (PATCH to A with `expected_version` 3; to B with 7, link
  PUT 11, itinerary PUT 9); no write was sent while the next organisation loaded.
- **After the fixes** (new tests, `tests/integration/test_page_portal.py`):
  - `race-save-switch`: a profile save in A is held, B is opened and then changed. A's late answer shows
    nothing under B and asks nothing more about A. The two PATCH bodies are A's (`expected_version` 1) and
    B's (`expected_version` 7).
  - `race-aba`: A, B, A with answers held and released newest-first, then oldest. Only the newest answer
    of A is shown, B never appears, and A's lists are fetched once.
- **Chromium** (§7): the same two races against the real service.

## 4. Asynchronous response and session isolation

The fix makes every request belong to the sign-in it was made for, and every open organisation a *view*:
the organisation, this opening of it, and the sign-in.
- `api()` refuses to send a request for a sign-in that has ended, and marks its answer stale.
- A new sign-in, or signing out, clears everything of the last one at once (`endSession`).
- Each opening of an organisation has its own number, so an older answer about the same organisation is
  dropped.
- `change()` checks its view after the write and before the reload.
- Operator actions and their busy state belong to their sign-in.
- A role the page does not know grants nothing; a list the role may not see is emptied, not only hidden.
- A profile form is saved against the version it was filled from (N1: a conflict, never an overwrite).

Each scenario was added as a deterministic test (answers held and released in a chosen order, no timing):

| Scenario | Property | Fails on the code before this review |
|---|---|---|
| `race-aba` | rapid A → B → A; the newest answer of the open organisation only | yes |
| `race-save-switch` | a change in flight while switching | yes (a stray reload of A) |
| `race-out-loading`, `race-out-change` | sign-out with a load or a change in flight | `race-out-change` yes (a request with `Bearer null`) |
| `race-next-person` | the next person sees nothing of the last | no (documents correct behaviour) |
| `race-signin`, `race-signin-refused` | a late answer to an earlier sign-in | yes (both) |
| `race-resign` | signing in again without signing out (H1) | yes |
| `race-operator`, `race-operator-again` | an operator's change spanning sign-ins | yes (both) |
| `race-role`, `race-role-lowered`, `race-role-unknown` | controls wait for the new role; lower or unknown roles keep nothing | lowered and unknown: yes |

"Fails on the code before this review" was measured, not inferred: the new test file was run against a
copy of the tree taken before the fixes (9 tests failed there, plus `race-operator-again` added later,
which also fails there; all pass on the fixed code).

## 5. SQLite tenant isolation

Verdicts of the store reviewer (VERIFIED unless stated), each from a probe run:
1. Tenant A cannot read or change B's content through any store method (15 attacks refused; no slug
   oracle).
2. A forged tenant identifier grants nothing (`NotFoundError` for B's id, unknown, upper case, a trailing
   space, NUL, SQL-like, `org_%`, an int, `None`, the outsider and the operator).
3. Forged, copied, altered or reused grants fail (hand-built, `replace`, `copy`, `deepcopy`, a pickle
   round trip, a subclass, changed in place, from another or a closed transaction, a read grant used to
   write).
4. Revoked or suspended access cannot be reused (removed member, suspended user, reactivated user with an
   older generation, suspended organisation), with the qualifications F5 and F6.
5. Role changes apply on the next request (no cached role).
6. Cross-tenant itinerary links are rejected by the store (`InvalidInputError`) and by the composite
   foreign key in raw SQL.
7. Audit records reveal nothing about another tenant (A's numbers stay contiguous while B makes 7
   changes; `before` paging stays within A).
8. Atomicity under concurrency: 20 rounds of mutual demotion and removal never left an organisation
   without an active administrator. Of 16 concurrent edits at version 1, one succeeded and 15 conflicted,
   with one audit record. Failures injected into the audit write rolled the whole change back.
9. Invalid, expired, tampered or stale tokens cannot pass the membership check (36 cases, all 401 with
   identical bodies).
10. **Repository-level isolation is VERIFIED. Protection against a process with write access to the
    database file FAILS, as is inherent to SQLite.**
    - **Still refused** from a raw connection: deleting users or organisations, changing tenant
      identifiers, changing or deleting the audit log, roles outside the closed list.
    - **Cannot be prevented:** raising a role, planting a membership, forging an audit record, rolling a
      session generation back, dropping triggers, or planting a trigger that copies rows between
      organisations.

**SQLite has no row-level security.** This review does not claim otherwise. PostgreSQL row-level
security (FORCE, a non-owner role without BYPASSRLS) would add a server-enforced second boundary that a
compromised application role could not drop. It would still not stop superusers, owners without FORCE,
or anyone with the data directory or backups.

Fix F1: the store now compares the file's schema with the one it creates (every table, index, trigger and
view, with its statement) when it is checked. Before every transaction it reads SQLite's
`schema_version` and `user_version`, so a schema changed while the service runs closes the portal (503
`portal_unavailable`). It does not protect against a process that edits rows directly (F14); it makes a
tampered schema fail closed instead of running.

## 6. Membership and role tests

- **Existing** (re-run): `test_every_endpoint_and_role_on_tenant_a` (15 operations × 8 actors), the last
  administrator rule, suspensions, operator restrictions, cross-site refusals.
- **Added in this review:**
  - a tenant's link list and its link writes, through the other tenant's grant;
  - a link claiming another tenant;
  - an operator with a planted membership (F4);
  - a portal route mounted without the gate refusing a valid token;
  - the schema-tamper cases (five kinds, at `check()` and per transaction);
  - a schema changed while the service runs giving 503;
  - `Origin` refusals (F3), including an upload;
  - one spelling per token and ASCII only (F7, F8).

Each fails on the code before the fix (9 backend tests failed there).

## 7. Browser and API authorization

**API** (store reviewer): every write route matches the role table for 8 actors with no mismatch, and a
refused write leaves the database byte-identical. The operator gets 404 on every tenant route. No sign-in,
token or test-only authentication route exists in any mode. A missing, damaged or wrong-version store gives
503 and is never created. Errors carry no path, input or exception text. Status codes do not tell "another
tenant's" from "does not exist". Root paths, encodings and doubled or dotted segments do not bypass the
gate.

**Chromium smoke test** (in-app browser; `serve` on `127.0.0.1:8765` with a scratch store and secret
outside the repository; synthetic organisations Alpha and Beta; answers held in the page by a fetch wrapper
installed with the browser's script tool and released in a chosen order):

| Check | Result |
|---|---|
| A → B → A, answers released B, oldest A, newest A | B's answer and the older A answer dropped; A's lists fetched once; the page ended on Alpha whole (title, administrator role, "Alpha walking day", 3 members, 6 audit records), no Beta content |
| A's profile save held, B opened, then released | B stayed whole; no request after the release; no "saved" message under B |
| Sign-out with two of A's lists held, then released | no request after the release; no Alpha text or form value in the page; focus on the token field; "Signed out. The token is forgotten." |
| Administrator A has A open with its audit held; viewer A signs in on the same page without signing out, the check of the new sign-in held | while checking, no organisation, members or audit in the page; after both releases: viewer signed in, nothing of the administrator's, no request |
| Viewer opens A | preview buttons only; no profile form, members, audit, link form or new itinerary |
| An operator's status change held across a sign-out and an administrator's sign-in | the administrator's save went at once with their own token; the operator's late answer made no request and showed nothing |
| Arabic: `lang=ar`, `dir=rtl`; B opened while A's answer was held, then released | B stayed; no request after the release |
| All 64 requests of the session | same origin, `credentials: "omit"`, the token only on `/v1/portal/` routes, no other-origin resource, no cookie, no local or session storage, no token in the address |
| Layout at 375 px, Arabic and English | no overflow, no clipped control, every visible control at least 44 px (25 controls) |
| The tourist page | no portal request, no other-origin request, no cookie |

The status change held in the operator race reached the service and suspended the synthetic Beta in the
scratch store; it was reactivated through the operator route afterwards.

**Second Chromium smoke test, on the final page code** (2026-11-18). A fresh `serve` process ran from the
final tree with the same scratch store and fresh 60-minute tokens. The browser was confirmed to receive
the final `portal.js`.

| Check | Result |
|---|---|
| A → B → A, released B, oldest A, newest A | B's and the older A's answers dropped; A's lists fetched once; Alpha whole (3 members, 8 audit records), no Beta content. Focus on "Your organisations" after sign-in, on the organisation's title after opening |
| A's profile save held with the focus in A's form; B opened without moving the focus; B saved | **This check found a defect** (§8): B's profile form came up empty and B's save sent `display_name: ""` (refused, 422). After the fix: B's form filled from B; B's save sent only the new name at B's version (200). A's late answer: no request, nothing shown under B |
| Sign-out with two of A's lists held, then released | no request after it; no Alpha text or form value; focus on the token field |
| Two sign-ins in a row (administrator, then viewer), the first's check released last | the page stays the viewer's, with the viewer's one organisation; no request |
| A refused sign-in answered late (401), after a good one | still signed in as the administrator; focus on "Your organisations" |
| A real conflict: a colleague's change through the API, then the page's save | 409 at the old version; the form refilled with the colleague's description; "Someone changed this since you opened it. It has been reloaded; try again."; the retry saved at the new version (200) |
| N2 in Chromium: the re-read after a conflict held, a new name typed meanwhile | the typed name kept, the form not refilled. Sent again with the form's older description at the old version and refused (409), so the colleague's newer change was not overwritten. The next conflict refilled the form, and the next save succeeded |
| Arabic: `lang=ar`, `dir=rtl`; B opened while A's answer was held | B stayed; no request after the release |
| Layout at 375 px, Arabic and English | no overflow, no clipped control, every visible control at least 44 px (25 controls) |
| All 82 requests of the session | same origin, `credentials: "omit"`, the token only on `/v1/portal/` routes, no other-origin resource, no cookie or storage, no token in the address |

Clicks were made with the elements' `click()`, which does not move the focus, and text was set on the
fields directly. These are the browser's own events and focus handling, not a person's input.

Not checked: a screen reader, other browsers, real devices.

## 8. Fixes and post-fix review

Fixes (all with tests that fail without them, §4 and §6):
- **Page** (`static/portal.js`): H1, H2, M1, M2, M3, L1, L2 and N1, as described in §4.
- **Store** (`adapters/portal_store.py`): F1 (the schema compared at `check()`, its version read before every
  transaction); F4 (an operator account is never granted or listed as a member, whatever the file says).
- **Tokens** (`domain/dev_tokens.py`): F7 (ASCII only, refused as unauthenticated); F8 (one spelling per
  value).
- **Guard** (`interfaces/api_errors.py`): F3. A POST, PUT, PATCH or DELETE whose `Origin` is not this
  request's own `Host` (or is `null`) is refused with 403 `cross_site_request`, as `Sec-Fetch-Site`
  already was. No `Origin` (a script) is still accepted; reading still needs the token.

Documented, not changed (development-only portal):
- **F2:** no server-side sign-out. The page forgets the token, and a suspension voids every token of a
  user. Production identity must revoke sessions on the server (D-044 item 12).
- **F5, F6:** bounded to one request, and not reachable over HTTP.
- **F9–F13:** by design or unreachable.
- **F14:** inherent to SQLite (§5).

**Post-fix review** (a third fresh reviewer, read-only): **12 of the 13 claimed fixes FIXED, F1 PARTLY
FIXED; no Critical, High or Medium finding.**
- Its page probe ran 58 scenarios with 571 checks passing.
- Its mutations: every fix was killed by at least one test, except where two layers of checks back each
  other up (removing both is killed).
- It re-ran both earlier reviewers' probes on the fixed code, with the same verdicts. The only BROKEN
  lines are raw-SQL writes, the documented F14 class.
- Regression checks:
  - normal administrator and operator flows work;
  - no portal request is sent without a token;
  - a same-origin change and an upload pass;
  - a valid store is accepted;
  - 8 threads × 150 transactions are safe;
  - the per-transaction check costs well under a few milliseconds.

| ID | Severity | Finding | Resolution |
|---|---|---|---|
| PF-1 | Low | F1's per-transaction check trusted SQLite's `schema_version`. A process writing the file can set it back after DDL, or edit `sqlite_master` with `writable_schema`, and the running service then used the edited schema | **Fixed:** the schema is compared in full before every transaction (the reviewer measured about 1.7 ms per read transaction for a full comparison, against 0.75 ms with the counter) and `user_version` is checked. Test: `test_a_schema_changed_behind_sqlites_count_of_changes_still_closes_the_store` (fails on the earlier code) |
| PF-2 | Low (fails safe) | After a profile conflict only the lists were reloaded, so every retry sent the same version and was refused again, while the message said "It has been reloaded" | **Fixed:** a conflict reads the organisation again and refills the profile form. Test: `test_a_profile_conflict_reads_the_organisation_again_so_that_trying_again_works` (fails on the earlier code) |
| PF-3 | Low (public data) | A late catalogue answer of an ended sign-in emptied the current one's landmark list | **Fixed:** the catalogue belongs to its sign-in. Test: `test_a_late_catalogue_of_an_ended_sign_in_changes_nothing` (fails on the earlier code) |
| PF-4 | Info (test gap) | N1 had no test; the harness did not model a form's fields being inside it | **Fixed:** the harness now reads each form's fields from the page, and `test_a_profile_form_filled_from_an_older_version_is_saved_against_it` covers N1 (the tourist page's harness tests still pass) |
| PF-5 | Info (test gap) | The busy reset when an organisation is opened had no test | **Fixed:** `test_the_next_organisation_can_be_saved_while_the_last_ones_save_is_on_its_way` |
| PF-6 | Info (UX) | After a change, the focus moves to its target even if the person has moved into the profile form; the next drawing refills the form and drops unsaved typing | Documented; older behaviour, no cross-organisation effect |
| PF-7 | Info (UX) | No sign-out button while a sign-in is being checked; signing in again ends it | Documented |
| PF-8 | Info | When an operator action succeeds but its list reload fails, the success message replaces the reload error | Documented |
| PF-9 | Info | With two `Origin` headers the guard reads the last one; a browser never sends two | Documented |

**Focused check of those fixes** (a fourth fresh reviewer, read-only):
- **Verdicts:** PF-2 and PF-3 FIXED. PF-1 PARTLY FIXED: the counter reset and `writable_schema` edits of
  portal-named objects are refused, but see N1. The harness change works and does not affect the tourist
  page (its 115 tests pass with and without it).
- **Maintenance still works.** None of these closes the store: VACUUM, ANALYZE, `PRAGMA optimize`,
  REINDEX, `journal_mode` changes, a checkpoint, an online backup. A dump reloaded with `iterdump()` loses
  `user_version` and is refused, which is fail-closed.
- **Cost.** The comparison costs about 0.05 ms; the full check adds about 0.06–0.17 ms to a realistic read
  transaction of about 4 ms.

| ID | Severity | Finding | Resolution |
|---|---|---|---|
| N1 | **Medium** | The comparison left out every object named `sqlite_…`. A trigger written into `sqlite_master` under such a name (`sqlite_copy`, `SQLITE_copy`, `sqlite_stat9`) ran inside the service and copied A's text into B | **Fixed:** every row is compared except the tables SQLite itself adds (`sqlite_sequence`, `sqlite_stat1`–`4`), and those only as tables named after themselves. Tests: `test_a_trigger_written_into_the_schema_table_closes_the_store` (4 names; the three `sqlite_` names fail on the earlier code) and `test_ordinary_maintenance_keeps_the_store_open` |
| N2 | Low | Text typed while the organisation was read again after a conflict was overwritten | **Fixed:** the form is refilled only if its fields still hold what was sent. Test: `test_text_typed_while_a_conflict_is_read_again_is_kept` (fails on the earlier code) |
| N3 | Low | A conflict on an itinerary or a link also refilled the profile form | **Fixed:** only a conflict of the profile refills it. Test: `test_a_conflict_elsewhere_leaves_the_profile_form_alone` (fails on the earlier code) |
| N4 | Low (older, fails safe) | Retrying an itinerary or link edit after a conflict sends the draft's old version again, so it is refused again; nothing is overwritten | **Open, documented.** A functional defect: the message says "It has been reloaded; try again", but the open draft keeps its version. The reloaded list holds the new version, so editing the item again starts from it (code reading, not tested) |
| N5 | Info (test gap) | The PF-2 test did not put the focus in the form, so it did not guard the refill flag | **Fixed:** the scenario now focuses the form first; mutation LN5 (the flag dropped) is killed |
| N6 | Info (test gap) | No test for a `writable_schema` edit or a `sqlite_` name | **Fixed** with N1's test |
| N7 | Info | A refused sign-in while reading again after a conflict was swallowed | **Fixed:** it signs the page out. Test: `test_a_refused_sign_in_while_a_conflict_is_read_again_signs_out` |
| N8 | Info | The refill flag stayed set for a role without the profile permission | **Fixed:** reset when the form is hidden, and set only for profile conflicts |
| N9 | Info (older) | No sign-out button while a sign-in's catalogue or operator list is still loading (also PF-7) | Documented; a new sign-in ends it |
| N10 | Info (harness) | In the harness, a field inside a hidden form still counts as focused | Documented |
| N11 | Info | The docstring overstated the cost | Corrected |

**Narrow check of the last fixes** (a fifth fresh reviewer, read-only):
- **Verdicts:** N1, N3, N7 and N8 FIXED; N2 PARTLY FIXED (R1).
- **N1 plants refused.** Every planted object closed the store with nothing run, among them:
  - triggers named `sqlite_stat1`, `SQLITE_STAT1`, `sqlite_sequence`, `sqlite_master`, `sqlite_schema` and
    `sqlite_temp_master`;
  - views and indexes under those names, and tables `SQLITE_STAT1` and `sqlite_copy`.
- **Maintenance kept the store open** in 13 more cases, among them `VACUUM INTO`, a backup restored into
  the live file, and a paged backup while the service writes.
- **Cost:** the comparison costs about 0.1 ms (25 rows), on read transactions of about 4.5 ms.

| ID | Severity | Finding | Resolution |
|---|---|---|---|
| R1 | Low | Save pressed while a change or its re-read was still running was ignored, but it had already recorded the form as "sent", so the refill could overwrite the text | **Fixed:** an ignored save records nothing. Test: `test_a_save_pressed_while_the_page_is_busy_does_not_lose_the_text`; mutation R1m killed |
| R2 | Low (test gap) | The "only as tables" part of the exclusion was untested: without it, a trigger named `sqlite_stat1` or `sqlite_sequence` would run | **Fixed:** both names added to `test_a_trigger_written_into_the_schema_table_closes_the_store`; mutation R2m killed |
| R3 | Info (test gap) | N8's reset has no test; the reviewer could show its effect only through R4 | Documented |
| R4 | Low (older) | If the role is lowered and raised while the focus stays on a field of the hidden profile form, the form comes back empty, and saving it could erase the description | The reviewer saw it only in the harness. **The final Chromium check showed the same class in a real browser** (focus left in A's form while B is opened), so it was **fixed**: a form holding no version of the open organisation is always filled. Test below |
| R5 | Info (older) | After a conflict, a re-read that fails with 403, 404 or 500 is swallowed, and "It has been reloaded; try again." stays | Documented |
| R6 | Info | The SQL of SQLite's own statistics tables is not compared. Odd planted definitions ran nothing; some make `check()` refuse or a write fail | Documented (the F14 class) |
| R7 | Info (harness) | A field of a hidden static form still counts as focused in the harness | Documented |

**Found by the final Chromium smoke test** (§7): R4 is not limited to the harness.
- **Symptom.** Chromium keeps the focus in a field of a hidden form. With the focus left in A's profile
  form while B was opened, B's profile form came up empty, because the form is refilled only when the
  focus is outside it.
- **Risk.** A new name saved from that empty form sends an empty description and website at B's current
  version, which would erase them. In the observed case nothing was erased: the name was empty too, and
  the service refused the save (422).
- **Fix.** A form that holds no version of the open organisation is always filled
  (`state.profileFrom === null`).
- **Test.** `test_the_next_organisations_form_is_filled_even_with_the_focus_in_it`, which fails on the
  earlier code. It uses a new harness step, "tap": a click that leaves the focus where it was, as on Safari.
- **Confirmed** in Chromium after the fix.

**Independent check of the last two changes** (a sixth fresh reviewer, read-only): the R1 guard and the
refill condition.
- **R1 FIXED, R4 FIXED.** Each new test fails without exactly its own change.
- **No regression.** N1, N2 and PF-2 hold: a form with no version (`profileFrom === null`) never coexists
  with a visible form of the open organisation. 35 scenarios pass on the final code.
- **Wider effect.** The condition also fixes reopening after a failed load and signing in again, which had
  the same root cause.

| ID | Severity | Finding | Resolution |
|---|---|---|---|
| G-1 | Low (older) | Text typed while one's own profile save is still running is overwritten when that save succeeds (the form is filled from the saved organisation); the status says "The profile is saved." | **Open, documented.** Same class as PF-6; no cross-organisation effect |
| G-2 | Info | A save ignored while the page is busy says nothing; the typed text is kept (the earlier behaviour was also silent) | Accepted for development |
| G-3 | Info (N2 design) | Text kept through a re-read is sent against the older version, so it conflicts by construction; only `expected_version` stops it from reverting a colleague's change | Design note (that is the intended protection) |
| G-4 | Info (harness) | The harness does not blur a field of a hidden form, so it cannot model a browser that does | Documented |
| G-5 | Info | `saveProfile` does not check the profile permission itself; a submit from a hidden form is refused by the service's role table (not exercised against the real service by that reviewer) | Documented |

N4, an itinerary or link edit retried after a conflict, stays open (fails safe).

## 9. Regression mutation results

**Method.**
- **Copies.** A scratch copy of the tree (code, tests and small data; no images, weights or `.git`) was
  made for each round, and `PYTHONPATH` pointed at it. The run refused to start unless `eye_of_ra` was
  imported from the copy. The working tree was never mutated.
- **One mutation at a time.** Each mutation replaced one exact piece of code (a few replaced two or three
  pieces together) and ran the tests that should catch it: the seven portal test files for the store,
  roles, tokens, gate and guard, and `test_page_portal.py` for the page.
- **Outcomes.** *Killed* means at least one test failed; *survived* means all passed. Each round first
  checked that the unmutated copy passes.

| Round | Code | Killed | Survived |
|---|---|---|---|
| 1 | before this review | 28 of 36 | S3, S6, S9, A1, P2, P3, P5, P6 |
| 2 | after the first fixes and their tests | 52 of 58, then P6 killed by one more test step: 53 of 58 | S3, P2, P5, P10, P14 |
| 3 | after the post-fix review's fixes | 58 of 63 | S3, P2, P5, P10, P14 |
| 4 | after the focused check's fixes | 62 of 68 | S3, P2, P5, P10, P14, LN3 |
| 4b | after the one-line R1 guard and the R2 test cases | R1m and R2m: 2 of 2 | — |
| — | **final code** (after the refill-condition fix of the final Chromium check) | not re-run by this runner; the sixth reviewer's mutants of the two last changes each make exactly their own test fail (§8) | — |

Round 1's survivors that were test gaps were closed:
- S6 and S9: a tenant's link list and a link claiming another tenant, in the store;
- A1: a route mounted without the gate;
- P3: a late answer of an ended sign-in;
- P6: a link form submitted while the next organisation loads.

The six that survive round 4 each remove one layer of a check that a second layer still enforces,
so no test can tell them apart from the real code:
- **LN3** (any conflict, not only the profile's, may refill the profile form): the form is still refilled
  only if its fields hold what was last sent. Typing is never overwritten, which is the property N3 is
  about; the refill it allows happens only when nothing was typed.
- **S3** (the issued grants not cleared when a transaction closes): the closed flag still refuses those
  grants. Removing both is killed (S3b).
- **P2** (the sign-in left out of a view): every end of a sign-in also renumbers the opening, which the
  view still checks.
- **P5** (an organisation that fails to load keeps its identifier): the organisation is never set before
  all its lists have arrived.
- **P10** (a request sent for an ended sign-in): every caller checks its view or sign-in before sending.
- **P14** (the operator action's own sign-in checks removed): the check before every request and the
  operator list's own check still stop it.

The representative mutations killed in round 3 include:
- **Store:**
  - grants accepted by equality, or every grant accepted;
  - each tenant filter removed (itineraries, a single itinerary, links, audit);
  - audit numbers counted across tenants;
  - a link or an itinerary naming another tenant;
  - membership taken from any tenant;
  - suspensions and session generations ignored;
  - a silent operator grant, or an operator's planted membership granted or listed;
  - the schema check skipped, not compared, without its version, or compared once only.
- **Roles:** a viewer editing, an editor managing members or reading the audit log, the last-administrator
  rule removed, a suspended administrator counted.
- **Tokens:** signature, audience, expiry, ASCII or one-spelling check removed.
- **Gate and limits:**
  - the gate's caller not required, the gate not checking the account;
  - the cross-site guard, the `Origin` check, or any origin accepted;
  - writes not limited separately; the limiter's window never ending.
- **Page:**
  - every answer applied, or older openings' answers applied;
  - the session not counted when a sign-in ends, or a new sign-in keeping the last page;
  - the next organisation not cleared while it loads;
  - a change aimed at the organisation being opened;
  - closed sections keeping their text;
  - credentials sent, or the token stored;
  - late identity checks or refusals applied;
  - the reload after a change's view is gone;
  - the operator's busy state kept across a sign-in;
  - an unknown or lower role keeping the higher one's controls or lists;
  - N1, PF-2, PF-3 and PF-5 each reverted;
  - the last check's fixes reverted: `sqlite_` names left out of the schema comparison (LN1), typing
    overwritten after a conflict (LN2), the refill flag dropped (LN5), a refused sign-in swallowed (LN7).

Each round's result file is under the session's scratch folder (`mutation\results_round{1,2,3,4}.json`).

**The rate-limit test** used to sleep until the start of a real minute. Two tests replace it, both on a
clock the test moves by hand:
- `test_the_limiter_counts_per_window_of_its_clock` checks the window boundary at exactly 120 s, the wait
  it reports, and per-user and per-write counting.
- `test_each_client_is_limited` drives the service through the limiter's existing `clock` parameter; it
  checks the last second of a window (`Retry-After: 1`) and the next window.

No real time passes in either, so neither can cross a window by accident. Mutation L1 (the window never
ends) is killed.

## 10. Files

**Changed by this review:** all of these are within the T5 inventory. The only new files are this report
and the new snapshot.
- Code (4): `src/eye_of_ra/interfaces/static/portal.js`, `src/eye_of_ra/adapters/portal_store.py`,
  `src/eye_of_ra/domain/dev_tokens.py`, `src/eye_of_ra/interfaces/api_errors.py`.
- Tests and harness (5): `tests/integration/test_page_portal.py`, `test_portal_api.py`,
  `test_portal_store.py`, `tests/unit/test_dev_tokens.py`, `tests/js/page_harness.js`.
  - The harness now models a form's fields as inside it, and has a "tap" step (a click that leaves the
    focus).
  - The tourist page's 115 harness tests pass unchanged.
- Documents: `reports/product_t5_business_portal.md`, `PRODUCT_STATUS.md`, `IMPLEMENTATION_STATUS.md`,
  `DECISIONS.md`, `README.md` (the 403 row), `ARCHITECTURE.md` (the portal paragraph).
- New: this report and `reports/product_t5_source_snapshot_v2.json`.

**The nine code, test and harness files** above are exactly the nine files that
`source-snapshot --check reports/product_t5_source_snapshot.json` reports as changed.

**Inventory at the end** (`git status --porcelain=v1 -uall`):
- the same 33 modified tracked files as at the start;
- 27 untracked T5 files (the 25 of T5 plus this report and snapshot v2);
- the untouched root file `tone 4 end-to-end vertical slice…` (4,916 bytes).

Nothing is staged. HEAD and `origin/main` are both `4f1f4d1`. No contract, route, setting or dependency
changed: `openapi --check` is CURRENT, and `uv lock --check` is current.

The rate-limit test no longer waits for the start of a real minute. The service's limiter reads a clock
the test moves by hand, through the limiter's existing `clock` parameter, so no product code changed.
Windows are checked to end at exactly 60 s (`test_the_limiter_counts_per_window_of_its_clock`), and the
HTTP test crosses a window on purpose.

## 11. Full verification

On the tree recorded by snapshot v2 (2026-11-18), before the closeout added one regression test. The run
again over the committed tree is in §16:

| Check | Result |
|---|---|
| `pytest --cov --cov-report=term-missing` (the project's command) | **1631 passed, 14 skipped, coverage 91.01 %**; the Node.js page tests ran |
| Permitted real-model tests: `EYE_OF_RA_RUN_MODEL_TESTS=1`, offline, cached weights. Files: `test_demo_real.py`, `test_encoder_real.py`, `test_gate3_cli.py`, `test_pipeline_real.py`, `tests/unit/test_settings.py` (the baseline's set) | **39 passed** |
| `ruff check .`; `ruff format --check .` | All checks passed; 266 files already formatted |
| `mypy` (strict) | no issues in 227 source files |
| `lint-imports` | 5 contracts kept, 0 broken |
| `openapi --check` | CURRENT (22 paths, contract 1.4.0, unchanged) |
| `check-locales` (en, fr, es, ar) | RESULT: OK |
| `validate-registry`; `validate-manifest` for slice-0.2.0 and slice-0.1.0; `check-corpus --questions …` | RESULT: OK each (the known `MAN-MIXED-VERSIONS` warning on 0.2.0) |
| `gate3-report --check`; `--check-manifest reports/milestone_09_reproducibility.json`; `answer-audit-package --check` | CURRENT (`e5d25488958e`); CURRENT (10 files); CURRENT (`6f3f3976bda8`, audit DELEGATED / PENDING) |
| `uv lock --check` | 108 packages, current |
| `pip-audit` | No known vulnerabilities found (`eye-of-ra` itself is not on PyPI) |
| `source-snapshot --check reports/product_t5_source_snapshot_v2.json` | **SAME**: `fcf1715bb2d10257edb2f75453d4f49483c28597097f9ae82e4f615be9bd5529`, 247 files under `src`, `tests`, `pyproject.toml`, `uv.lock`. The base commit `4f1f4d1` does not contain the code that ran |
| `source-snapshot --check reports/product_t5_source_snapshot.json` (the first T5 snapshot) | DIFFERENT by design: the 9 files of §10. The file itself is unchanged since 2026-11-17 19:00 |
| Historical snapshots and reports | `git diff --stat HEAD -- 'reports/*snapshot*'` is empty: no tracked snapshot or report changed |

**Against the reported baseline** (1591 passed, 14 skipped, 90.94 %):
- **+40 tests, none removed:**
  - `test_page_portal.py` 20 → 42;
  - `test_portal_store.py` 15 → 29;
  - `test_portal_api.py` 170 → 173;
  - `test_dev_tokens.py` 23 → 24.
- **The rate-limit test** keeps its name and was rewritten to use a clock the test moves.
- **The 14 skips** are as before: the 12 gated real-model tests, plus 2 symbolic-link tests this Windows
  account cannot run (`tests/unit/test_evaluation_inputs.py:497`, `tests/unit/test_release_handover.py:134`;
  they run on Linux CI).
- **Intermediate full runs:**
  - after the first fixes: 1614 passed, 14 skipped (coverage not measured);
  - after the post-fix review's fixes: 1619 passed, 14 skipped, 91.01 %;
  - after the narrow check's fixes: 1630 passed, 14 skipped, 91.01 %.
- **The real-model count.** A four-file run without `test_settings.py` gave 30 passed. The baseline's
  five-file set gives 39.

## 12. T5 acceptance criteria

| ID | Status after this review |
|---|---|
| PA-T5.1 Tenant isolation per endpoint and role | **MET on synthetic data in the development store**. The store and API verdicts and the HTTP matrix were re-verified by an independent reviewer (§5, §7). The page's isolation across organisations and sign-ins was fixed and tested (§4). Not verified on a production database or a deployment. Not proof against a process with write access to the SQLite file (§14.1) |
| PA-T5.2 Authentication follows a reviewed design | **NOT MET**: a development identity only; D-Q42 and D-Q34 OPEN |
| PA-T5.3 Every change to business content audited | **MET on synthetic data** (unchanged; per-tenant numbering re-verified) |
| PA-T5.4 Business content kept from the corpus and answers | **MET** (unchanged; the import contract is kept) |
| PA-T5.5 No open high-severity issue after an independent review | **MET for the development scope after this review's fixes.** It found two **High** defects (H1, H2) that three earlier reviews had missed, three Medium and, later, one more Medium (N1). All were fixed with tests and confirmed by fresh reviewers. Open findings are Low or Info only (§14). A code review, not a penetration test |

**T5 is NOT PASSED** (PA-T5.2).

## 13. Decisions and gates

- D-044 stays **PROPOSED**, pending owner acceptance.
- D-Q34, D-Q42 and D-Q43 stay **OPEN**.
- D-043 stays a restricted recommendation (Proposed), and the T4 page-size threshold stays provisional.
- PA-T5.2 is **NOT MET**. P1 and P2 are **NOT PASSED**.
- Research statuses are unchanged:
  - AC-1 partly met; AC-4 not met; AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING;
  - Gate B OPEN; Gate 2's independent evaluation OPEN; Gate 3 NOT PASSED;
  - AC-15 PENDING (D-Q35); AC-16 NOT MET (D-Q31); AC-18 NOT MET; NFR-3 NOT MET;
  - container BLOCKED / NOT VERIFIED; upstream model provenance NOT VERIFIED; Gate 4 NOT PASSED.
- No frozen research data was read. No model weight, threshold, calibration, dataset, corpus,
  preregistration, ledger or historical snapshot was changed. Strelitzia was not touched.

## 14. Unresolved security risks

### 14.1 The SQLite direct-file-write trust boundary (F14, PF-1, N1, R6)

The portal's tenancy is enforced by the store's code, and checked by its schema, for **every access that
goes through the service**. It is **not** enforced against a process that can write the database file
(`portal.sqlite3`, its `-wal` and `-shm` files, or a backup restored over it).

**SQLite has no row-level security**, and this review does not claim otherwise.

| A process with write access to the file… | Result |
|---|---|
| changes or adds a trigger, view, index or table (any name, `sqlite_` names included; through DDL or `writable_schema`; with or without setting SQLite's change counter back) | **Detected:** the next transaction (and `check()`) refuses the store, so the portal answers 503 until the file is repaired (PF-1, N1) |
| deletes a user or an organisation, changes a tenant identifier, edits or deletes an audit record, writes a role outside the closed list (through ordinary SQL, triggers in place) | **Refused** by the schema's triggers and constraints |
| raises a role, plants a membership, forges an audit record, rolls a session generation back (reviving old tokens), or copies one tenant's rows into another's | **Not detected and not preventable** in SQLite: these are row edits that the schema allows |
| writes odd definitions of SQLite's own statistics tables (`sqlite_stat1`–`4`, `sqlite_sequence`), whose SQL is not compared (R6) | ran nothing in any probe; some make `check()` refuse or a write fail |

What this means for the development portal:
- The store file must be readable and writable by the service's account only.
- Keep it outside the repository, as the settings already require.
- Serve on loopback only.

The file's operating-system permissions were **not checked** in this review.

What production requires (D-044 item 12):
- PostgreSQL row-level security with `FORCE`, under an application role that does not own the tables and
  lacks `BYPASSRLS`, so that the application cannot drop its own policies or triggers;
- migrations and backups;
- audit retention and tamper evidence beyond database triggers.

Row-level security still does not protect against superusers, owners without `FORCE`, or anyone holding
the data directory or the backups.

### 14.2 The exact status of N2: PARTLY FIXED

N2 was the finding that text typed while the organisation is read again after a profile conflict was
overwritten.

**Fixed, with evidence:**
- **The focus stays in the profile form.** The re-read does not refill the form, and the typed text is
  kept. On the next save it is sent against the version the form was filled from, so the service answers
  with a conflict rather than overwriting a colleague's change. Evidence:
  - test `test_text_typed_while_a_conflict_is_read_again_is_kept`, which fails on the earlier code;
  - mutation LN2, killed;
  - the narrow check;
  - the final Chromium check, with a real 409 from the service: typed text kept, then refused at the old
    version, then refilled, then saved.
- **Save is pressed again while the re-read is running** (R1). The ignored save no longer marks the text
  as sent, so the refill does not overwrite it. Evidence: test
  `test_a_save_pressed_while_the_page_is_busy_does_not_lose_the_text`, mutation R1m killed, and the
  independent check.

**Not fixed:**
- **The focus leaves the profile form before the re-read returns** (narrow check, probe p4). The page
  fills the profile form whenever the focus is outside it, so the typed text is replaced by the re-read
  organisation. This is the older focus-based refill rule (PF-6, G-1). It loses unsaved typing in the
  same organisation. It does not overwrite anything on the server or reach another organisation.
- **By design, typing does not survive a second conflict.** Text kept through a re-read is sent at the
  older version and conflicts again (G-3). The second conflict refills the form, so the typing is
  replaced then.

N2 is therefore **not closed**. Closing it would need a refill rule based on whether the person has typed
since the form was filled, not on where the focus is. That would also close PF-6 and G-1.

### 14.3 Other open findings (all Low or Info; none Critical, High or Medium)

- **Low:**
  - F2: no server-side sign-out; a copied token lives until it expires (60 min by default, at most 480).
  - F3: residual. A request with no `Origin` and no `Sec-Fetch-Site` (a script, not a browser) is
    accepted; a browser cannot attach the bearer token without a CORS preflight, which is refused.
  - N4: an itinerary or link edit retried after a conflict is refused again (fails safe).
  - G-1 and PF-6: typing replaced by a refill of the same organisation.
  - The N2 residue above.
- **Info:** F5, F6, F9–F13, PF-7/N9, PF-8, PF-9, R3, R5, R6, R7, G-2–G-5, N10.

**Not verified:**
- other browsers (Safari's focus behaviour is modelled in the harness, not observed), a screen reader and
  real devices;
- a production database, file permissions, several processes (the limiter lives in one process's memory),
  timing side channels;
- any deployment beyond this machine.

## 15. Readiness for a restricted T5 Git and CI closeout

**Engineering verdict: ready for a restricted closeout** (authorised by the owner on 2026-11-18, §16).
"Restricted" means a synthetic, development-only foundation, not product acceptance.
- Every check passes on the committed tree, recorded by snapshot v3 (§16).
- No Critical, High or Medium finding is open.
- Every fix has a regression test that fails without it.
- The final mutation rounds kill every mutant except six. Each of the six is a redundant layer or an
  equivalent mutant, as the closeout examination shows (§16).
- Two Chromium smoke tests in English and Arabic pass; the second found one more defect, which was fixed
  and confirmed.

**What a closeout would have to carry, unchanged:**
- **Status:** T5 NOT PASSED (PA-T5.2 NOT MET); D-044 Proposed; D-Q34, D-Q42 and D-Q43 OPEN; P1 and P2
  NOT PASSED; the research gates as in §13.
- **Trust boundary and N2:** the SQLite boundary (§14.1) and N2 PARTLY FIXED (§14.2).
- **Open Low and Info findings:** as listed in §14.3.
- **Not reviewed by a person:** the French, Spanish and Arabic portal texts (draft).
- **Not yet run on Linux CI:** this review's changes. The two symbolic-link tests run only there.
- **Not done:** a deployment, T6, real authentication or onboarding. The commit and push are the owner's
  restricted closeout (§16).

## 16. Closeout (2026-11-18)

The owner authorised a restricted T5 engineering commit and push, conditional on final checks. It covers no
production authentication, real business onboarding, public deployment, T5 product acceptance or P1/P2, and
T6 was not begun.

**The six surviving mutations, examined on the final code.** Each was run again with the layer that backs
it removed as well:

| Survivor | What it removes | Backing layer | Verdict |
|---|---|---|---|
| S3 | the issued-grants list cleared on close | a closed transaction refuses every grant | Removing both (S3b) is killed by `test_a_grant_from_a_closed_transaction_is_void`: **redundant layer** |
| P2 | the sign-in in a view | every end of a sign-in, and every opening, renumbers the view | Removing the sign-in check and the renumbering at sign-in end (C-P2) **still survives**: the renumbering of each opening also separates sign-ins. Removing all three (C-P2-all) is killed by the A → B → A test and by a new direct test (below). **Redundant, now also stated directly** |
| P5 | clearing the identifier of an organisation that fails to load | none needed | The identifier is read only by the view check, and nothing is applied for a failed view afterwards. **Equivalent mutant** (no observable behaviour) |
| P10 | refusing to send a request for an ended sign-in | every caller checks its view or sign-in before sending | Removing it with the operator's own checks (C-P10-P14) is killed by `test_the_operators_late_change_never_reaches_the_next_sign_in`: **redundant layer** |
| P14 | the operator action's own sign-in checks | the refusal before sending and the stale-answer check | The same C-P10-P14 is killed: **redundant layer** |
| LN3 | "profile conflicts only" for the refill | "only if nothing was typed since it was sent" | Removing both (C-LN3) is killed by `test_text_typed_while_a_conflict_is_read_again_is_kept`: **redundant layer** |

None of the six is an untested security invariant.

**C-P2 led to one added regression test.** The invariant "an earlier sign-in's answer never reaches a
later sign-in" was guarded three ways but not stated in a test of its own. The scenario
`closeout-same-org-next-sign-in` now states it directly, through
`test_an_earlier_sign_ins_answer_about_the_same_organisation_is_dropped`:
- the administrator's held answer about A arrives after a viewer signed in and opened A;
- the viewer keeps the viewer's role, sees no member list or audit log, and nothing more is requested.

Removing all three layers makes it fail, together with the A → B → A test. Adding it changed one test
file, so the verification was run again over the final tree (§11 and below), recorded by snapshot v3.

**Verification of the committed tree** (2026-11-18, after the added test and the closeout's document
updates):

| Check | Result |
|---|---|
| `pytest --cov --cov-report=term-missing` | **1632 passed, 14 skipped, coverage 91.01 %**. +1 against §11: the added test. The 14 skips are the same 12 gated real-model and 2 symbolic-link tests |
| Permitted real-model tests (the baseline's five files) | **39 passed** |
| `ruff check .`, `ruff format --check .`, `mypy`, `lint-imports` | all pass; 266 files formatted; 227 source files; 5 contracts kept |
| `openapi --check`; `check-locales` | CURRENT (22 paths, 1.4.0); RESULT: OK |
| `validate-registry`; `validate-manifest` 0.2.0 and 0.1.0; `check-corpus --questions …` | RESULT: OK each |
| `gate3-report --check`, `--check-manifest …`; `answer-audit-package --check` | CURRENT; CURRENT (10 files); CURRENT (`6f3f3976bda8`) |
| `uv lock --check`; `pip-audit` | current (108 packages); no known vulnerabilities |
| `source-snapshot --check reports/product_t5_source_snapshot_v3.json` | **SAME**: `d32f84853ba02ae729fb10ca02d04119fda6113e63d3f1c4d7e8d7a5c748947f` (247 files) |
| `source-snapshot --check` against v2 / the first T5 snapshot | DIFFERENT by design: v2 by `tests/integration/test_page_portal.py` only; the first by the 9 files of §10 |

The GitHub Actions run of the commit is verified after the push and reported outside the commit, as at T4.
