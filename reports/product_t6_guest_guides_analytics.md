# Tourism product T6: guest guides, QR codes and privacy-safe figures

**Date:** 2026-11-18.

**Product milestone:** T6 of T1–T8 (PRODUCT_SPEC.md, "Distribution and privacy-safe analytics"). Design:
D-045, **Proposed**: a restricted synthetic and offline development design; formal owner acceptance
**PENDING**. D-Q45 (analytics consent and retention), D-Q42 (tenancy), D-Q34 (authentication), D-Q43 (map
provider) and D-Q44 (hosting) stay **OPEN**; D-044 stays **Proposed**. T6 used the owner's provisional
engineering assumptions and answers none of them.

**State:** implemented and tested on the working tree over `e28938a`, checked in a browser (§13), reviewed by
two independent reviewers (backend and pages), fixed, and reviewed again by a fresh post-fix reviewer (§14).
**Not committed, not pushed, not deployed. Nothing is published. T6 is NOT PASSED** (§20).

**Later (2026-11-18): the final privacy and security review,** [reports/product_t6_final_review.md](product_t6_final_review.md), reproduced the small-count inference limit (§9.4; not fixable narrowly, public use BLOCKED) and fixed a cross-organisation limit (F2), retention while the service runs (F3), an event's day at midnight (F4), the Host guard (R-1), the regular deletion's error handling (C-2) and a touch target on the guide page. Where this report and that one differ (the limits of §9.1, the deletion of §9.4, the browser check of §13, the mutation results of §16, the counts of §17), that report describes the final tree.

This is a product report. It creates no acceptance evidence for a research gate and moves no research status
(§18).
- Every number below comes from a command or a browser measurement run in this session.
- Every organisation, person, itinerary, link, guide and figure is synthetic and fictional. No figure
  describes a tourist.
- The code that ran is the working tree, recorded by its source snapshot
  `reports/product_t6_source_snapshot.json` (source `11165e72a10b25e164ae4846739b6313a8b56ab123952312c8b34d766a36d942`,
  266 files under `src`, `tests`, `pyproject.toml` and `uv.lock`; `--check` → SAME); `e28938a` is only its base
  commit.

## 1. Preflight

| Check | Result |
|---|---|
| Repository | `E:\Blitz Eye Of Ra`, branch `main`, remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git` |
| HEAD, `origin/main`, remote `main` | all `e28938a85a6c53ebcc68b32c256a6084d78ff0e0` |
| T5 CI | GitHub Actions run #20 (https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/44199976715) succeeded: every step, 1634 passed, 12 skipped, coverage 91.02 %. Now recorded in PRODUCT_STATUS.md, IMPLEMENTATION_STATUS.md and DECISIONS.md |
| Working tree at the start | only the unrelated untracked root file `tone 4 end-to-end vertical slice…` (4,916 bytes), untouched |
| T5 snapshot v3 | `source-snapshot --check reports/product_t5_source_snapshot_v3.json` → SAME at the start |
| Portal | off by default (`portal_identity=off`); the guest routes are off with it |
| Research gates | unchanged (§18) |

## 2. The authoritative T6 requirements

PRODUCT_SPEC.md §3, T6. **Scope:** links, QR codes and an embeddable view; consented, aggregate analytics
with a retention limit (D-Q45). **Proposed criteria** (numeric targets after T1 are proposals the owner
confirms at the preceding checkpoint, P2, which is not passed). The identifiers PA-T6.1 to PA-T6.5 label the
spec's five bullets in order; they add no criterion.

| ID | Criterion (PRODUCT_SPEC.md) | Classification |
|---|---|---|
| PA-T6.1 | Before consent: no analytics request | Implemented and tested (Node.js scenarios, Chromium network log) |
| PA-T6.2 | Never stored: photographs, question text, precise locations and device identifiers | Implemented and tested (the stored columns; nothing else is written) |
| PA-T6.3 | Reports: counts below 10 suppressed | Implemented and tested; a limit recorded (§9.4) |
| PA-T6.4 | Retention: limited, and enforced and tested | Mechanism implemented and tested; the limit itself is **externally blocked** (D-Q45: fixed after a legal review) |
| PA-T6.5 | Privacy notice in the four languages, reviewed by a fluent reader | Partly implementable: written in four languages (drafts); **human validation** DELEGATED / PENDING, legal review PENDING (D-Q45) |

| Scope item | Classification |
|---|---|
| Links | Implemented on the local preview only (`/guide?x=<code>` on a loopback address); public links **externally blocked** (hosting D-Q44, T7; publication policy D-Q45) |
| QR codes | Implemented for the local preview address, decoded by an independent reader (§6); a QR code a phone could use **externally blocked** (a loopback address resolves to the phone itself) |
| Embeddable view | **Not built; externally blocked**: it needs partner origins allowed to frame the page (`frame-ancestors`), public hosting (D-Q44, T7) and a clickjacking review. The pages keep `frame-ancestors 'none'` and `X-Frame-Options: DENY` (tested) |
| Consented, aggregate analytics with a retention limit | Implemented under the provisional assumptions (D-045); D-Q45 OPEN |

## 3. Design (D-045, Proposed)

Restricted engineering assumptions of the owner's brief: reuse the fictional tenant architecture; tenant
ownership of every partner-controlled experience; development-only authentication; loopback-only previews;
no public publishing; no real customer-facing QR deployment; no external identity or map provider.

- **A guest guide is a T5 branded link** approved by an administrator for the local preview. No second
  concept beside links; T5's grants, composite keys and audit log apply unchanged.
- **Configuration and visibility are separate decisions.** Editors write links and itineraries
  (`edit_content`); only an administrator approves or withdraws a guide (`manage_guides`, a new permission
  given to no other role). An approval names the versions of the link and of its itinerary the administrator
  saw; any later edit takes the guide out of the preview until it is approved again.
- **Publication does not exist.** No route, permission or state publishes anything; the guide address is
  built from a validated loopback origin (`serve` passes its own; anything else is refused when the service
  is built).
- **A separate guest page, `/guide`.** The tourist page was at 174.8 KB of its provisional 176 KiB budget;
  putting the guide in it would have broken the budget and mixed business content into its tests. The guide
  page has its own script and catalogs and links to the tourist page for recognition. The tourist page's
  script and markup are unchanged; its catalogs gained one error sentence.
- **QR encoding on the server** with `segno` (§6); the partner page draws the modules on a canvas.
- **Figures are numbers only** (§9). An event is sent only with the guest's agreement and carries a random key
  made for it alone; the store keeps one number per guide, day, event, place and origin.
- **No new infrastructure.** SQLite (schema version 2, two new tables), no new service, no external request.
  One new dependency (§6).

## 4. Data model (schema version 2)

Version 2 adds two tables and alters none of version 1's. `eye-of-ra portal-init` upgrades a version 1 file
only if it holds exactly version 1's schema; the service refuses a version 1 file (fail closed).

| Table | Columns | Keys and rules |
|---|---|---|
| `guides` | `tenant_id`, `link_id`, `code`, `state` (`preview` or `disabled`), `link_version`, `itinerary_id`, `itinerary_version` (the approved versions), `version`, `approved_by`, `approved_at`, `updated_at` | primary key `(tenant_id, link_id)`; foreign key to `branded_links (tenant_id, link_id)` ON DELETE CASCADE; `code` UNIQUE, 26 characters of `[a-z2-7]`; trigger: `tenant_id`, `link_id` and `code` immutable |
| `guest_counts` | `tenant_id`, `link_id`, `day`, `event` (`opened` or `landmark_viewed`), `landmark_id` (`''` for an opening), `source` (`synthetic` or `local_preview`), `count` (1 to 100,000), `keep_until` (the last day kept, ≥ `day`) | primary key `(tenant_id, link_id, day, event, landmark_id, source)`; foreign key to `guides` ON DELETE CASCADE; `WITHOUT ROWID`; index on `day` |

**The code.** 128 random bits (`secrets.token_bytes(16)`) in lower-case base32 without padding. It holds no
tenant, link, itinerary, user or database identifier and no secret, and grants nothing but the guide's public
view. It is made at the first approval and never changes (no rotation: a known limit, §14).

**Status of a guide** (derived, never stored as such): `draft` (never approved: no code); `preview` (approved,
the link and its itinerary at the approved versions, the organisation active); `changed` (edited since its
approval: guests see nothing); `disabled` (withdrawn).

## 5. Lifecycle

| Transition | Who | Rule |
|---|---|---|
| draft → preview | administrator | names `link_version` and `itinerary_version`; `edited_since` if either moved; `no_itinerary` if the link opens none; the code is made |
| preview → changed | anyone who edits the link or its itinerary | automatic; guests get 410 at once |
| changed or disabled → preview | administrator | approval of the current versions; the same code |
| preview or changed → disabled | administrator | `not_approved` if never approved |
| any → (deleted) | administrator only, if a guide exists (T6 review F3) | the guide, its code and its figures are deleted with the link; the audit record lists `guide_status`; an editor gets 409 `guide_exists` |
| organisation suspended | platform operator | every guide of it gives 410 to guests |

Each approval and withdrawal is audited (`guide.preview_approved`, `guide.withdrawn`, object the link, field
`guide_status`); the code is never written to the audit log. Counting is not audited (it changes no business
content).

## 6. QR generation and decoding

- **Encoder:** `segno` 1.6.6, BSD-3-Clause (license file read), pure Python, no dependency of its own on
  Python 3.12, pinned in `uv.lock` with the hashes of its wheel
  (`28c7d081ed0cf935e0411293a465efd4d500704072cdb039778a2ab8736190c7`) and sdist; the lock file changed by
  this entry only. Byte mode, error correction level M, the smallest version that holds the text, segno's
  mask choice, no Micro QR: the same text gives the same code. A guide address (about 56 characters) is
  version 4 (33 × 33 modules).
- **What a code holds:** `http://<loopback host>:<port>/guide?x=<code>` and nothing else. The origin is
  validated (`http`, host `127.0.0.1`, `localhost` or `::1`, a port 1–65535, no path, query, fragment or
  credentials); the Host header is never used. A QR code is made only for a guide in the preview
  (`not_in_preview` otherwise).
- **Decoding:** `tests/qr_reader.py` is a reader written apart from segno. It checks:
  - the BCH format information (both copies);
  - the timing, finder, separator and alignment patterns;
  - the unmasking and the zigzag order;
  - the de-interleaving and a Reed–Solomon syndrome check of every block;
  - byte mode, terminator and padding.

  It read 285 segno codes back (200 guide addresses on four origins, and all four levels up to version 10). It
  refused every single-module change except the 7 remainder bits of version 4, which carry no data. The tests
  read back every code the API returns. **In Chromium**, the canvas the partner page drew was read pixel by
  pixel and decoded to the guide's address (§13).
- **One segno detail, recorded:** when the terminator ends on a codeword boundary, segno 1.6.6 adds one whole
  zero codeword before the pad codewords. Readers ignore what follows the terminator; the test reader accepts
  that codeword and nothing else.
- **Export:** the partner page saves the canvas as a PNG (`guide-qr-<slug>.png`, eight pixels a module, a
  quiet zone of four modules). No third-party service and no image file in the repository.
- **Limit:** a loopback address in a QR code opens only on the computer that runs the service; a phone that
  scans it reaches itself. Codes for printing or phones need public hosting: blocked (§2).

## 7. The guest page (`/guide?x=<code>`)

- **No account.** It reads the code from its address (refused before any request unless it is 26 characters
  of `[a-z2-7]`), asks `GET /v1/guest/guides/{code}` and the public catalogue, and shows:
  - "A guide from <organisation>", with the link's label, the itinerary's title and note. These are the
    organisation's words, isolated as text and labelled "Written by the organisation. It is not a cited
    source…";
  - the places in the organisation's order, named in the page's language, with their site and region;
  - each place's cited sources on request;
  - that the order is not a route, and that no distance, direction, opening hours or price is given;
  - a link to the tourist page to identify a landmark.
- **Unavailable states**, worded in four languages:
  - not valid (unknown or malformed code, 404);
  - not available ("withdrawn or being updated", 410; which one is not said);
  - cannot be opened on this server (503 and network errors).
- **Consent.** The counting section says what would be counted, what is never collected, the threshold and
  the retention, and that the notice is an unreviewed development draft. It is shown only if those texts
  loaded (T6 page review 1).
  - **Choices:** "Allow counting" and "Do not count" are equally prominent. After a choice, "Stop counting"
    or "Allow counting again" is offered.
  - **Before any choice, after "Do not count" and after "Stop counting":** no counting request.
  - **After agreeing:** one `opened` per opening of the page, and one `landmark_viewed` per place whose
    sources are opened (once per place). Each carries `{event, landmark_id, key, consent: "granted"}` only,
    with `credentials: "omit"` and no retry.
  - **Keys:** made with `crypto.getRandomValues`, 16 bytes. Without it, nothing is sent.
- **Nothing on the device:** no cookie, storage, service worker, beacon, user agent, screen or location API;
  `<meta name="referrer" content="no-referrer">` and the service's `Referrer-Policy: no-referrer`.
- **Languages:** English, French, Spanish and Arabic (right to left, Arabic-Indic digits, Arabic landmark
  names); the language stays in the address with the code (`?x=…&lang=…`).
- **Offline and caching** (measured from the code and headers, not a promise):
  - **Cached:** nothing for offline use; there is no service worker. HTML, scripts, styles and catalogs are
    served with `Cache-Control: no-cache` (revalidated), the API with `no-store`.
  - **Needs the local server:** everything (the page, its catalogs, the guide, the catalogue, the sources and
    every event).
  - **Without connectivity to the server:** the guide does not open; the browser shows its own error. A guide
    already open stays on screen with what it loaded, but its sources and counting fail quietly.
  - **A QR scan without network** gives only the address; it does not make the page available offline.
- **Size:** HTML, `app.css`, `guide.css`, `guide.js` and the English catalog are 62,225 bytes, under a
  provisional 64 KiB engineering budget (a test). The tourist page's own files total 174,828 bytes, under T4's
  provisional 176 KiB budget: `index.html` and `app.js` are unchanged, and the English catalog gained 75
  bytes.

## 8. Local preview versus publication

- **The preview:** a guide in the preview answers only on the service's loopback address. Under `serve`, the
  host guard refuses any other `Host` (400) and any change marked as cross-site or of another `Origin` (403),
  guest events included. The guest routes answer only while the portal is on.
- **Publication** is not possible: there is no route, permission (`publish`/`public` appear in no path,
  permission or action; tested) or state for it. Every guide response says `"publication": "not_available"`
  and `"development_preview": true`.
- **A tenant administrator is not a publisher:** approval is for the local preview only. What real
  publication would need is listed in D-045: a reviewed approval policy, hosting, public addresses, the
  D-Q45 legal review, a privacy notice reviewed by fluent readers and by counsel, and an operator kill switch
  beyond organisation suspension.
- **Revocation:** a withdrawal, an edit, a link or itinerary deletion, or an organisation's suspension refuses
  the next guest request at once (410 or 404) and every event after it. A guide page already open keeps what
  it loaded until it is reloaded. Nothing is cached outside the page.

## 9. Privacy-safe figures

### 9.1 Events (what a guest's page may send)

| Event | When | Fields | Stored as |
|---|---|---|---|
| `opened` | once per opening of the page, after agreement | `event`, `landmark_id: null`, `key`, `consent: "granted"` | +1 to (guide, today, `opened`, `''`, `local_preview`) |
| `landmark_viewed` | once per place whose sources are opened, after agreement | `event`, `landmark_id` (one of the guide's places the service can show), `key`, `consent` | +1 to (guide, today, `landmark_viewed`, place, `local_preview`) |

Refused (422): no or other consent, another event, an opening with a place, a place outside the guide or the
catalogue, a malformed key, any other field (device, location, question…). Bodies above 1 KiB: 413. A body
must arrive within 10 seconds. An unknown code: 404; a guide not shown now: 410.

Beyond the per-minute limits a valid event is **not counted, and the answer is the same empty 204** as for a
counted one (no 429, no `Retry-After`): the answer tells no sender how many events arrived that minute
(post-fix finding N1). Order of the work for one event: the key is claimed; the guide is read in a read-only
transaction and the event checked against it; only then is the limit asked; only then is the figure written
in a write transaction (post-fix finding N2). A refused or dropped event releases its key.

### 9.2 Metrics (what an organisation sees)

`GET /v1/portal/organisations/{t}/analytics?from=&to=`. Administrators and editors (`view_figures`) only;
viewers 403; everyone else, the operator included, the same 404 as an unknown address.
- **What is returned:** day-level cells only (guide, day, event, place, origin) with counts of at least 10,
  the shown openings and the guides with shown openings (sums of the cells shown), `complete`, `kept_days`
  and `kind: "synthetic_and_local_preview"`.
- **Periods:** whole days that have ended. Both bounds or neither (default: the last 28 ended days). Every
  day must be a real day, `to` at most yesterday, `from` no older than kept, and a period at most 92 days.
- **Bounded:** at most 2,000 cells (`complete: false` beyond).
- **Never compared or combined:** figures of different organisations or origins.

### 9.3 What is stored and what is not

The eight columns of `guest_counts` (§4), nothing else. No photograph, question, location, IP address, user
agent, device or session identifier, cookie, time of day or guest identifier. Event keys are kept in the
process's memory only (at most 100,000, at most a day), never with the figures. The service has no access log
(`serve` turns it off). The request log records the route template, not the code (checked in the browser
session's log).

### 9.4 Limits (stated, not hidden)

- **Suppression does not resist an insider who sends events** (T6 review F1, open; D-Q45). Anyone with a
  guide's code can send events. A member who sends k events to a guide and compares the reports can work out
  a figure below 10 of that guide, and whether it was 0.
  - **What closes it:** events from verified guests only, or noise added before suppression. Both are
    product and legal decisions for D-Q45, not made here.
  - **Recorded in:** the domain, the API descriptions and the contract say so.
- **Timing is closed:** reports cover ended days only. Re-reading a report no longer shows when events
  arrive (fixed, F1).
- **Counts openings, not people.** Two openings of the page are two openings; no unique visitors are claimed.
- **Inflation is bounded, not prevented:**
  - **Bounds:** 60 counted events a minute per guide and 600 in all by default, charged only for valid events
    of guides guests may open, after a read-only check (F4, post-fix N2); beyond them an event is dropped with
    the same 204 (post-fix N1); and 100,000 per figure and day.
  - **Dropped silently means unseen:** a guest's page cannot tell that an event over the limit was not
    counted, and nothing reports how many were dropped (a known limit of the development design).
  - **Replays:** an exact replay is counted once. Restarts or more than 100,000 events in a day let an old key
    be counted again.
- **Retention is a provisional 90 days** (`EYE_OF_RA_GUEST_RETENTION_DAYS`, 2–366). D-Q45 fixes it after a
  legal review. `portal-seed-guest-counts` writes at most `min(92, retention − 1)` ended days, all still kept
  (post-fix N4).
  - **Each figure's last day is fixed when it is first written** and only ever brought forward. A longer
    retention set later brings nothing back; a shorter one deletes sooner.
  - **When deletion happens:** at the service's start, and whenever figures are counted or read. Between
    those moments, an expired figure stays in the file but is never shown.
  - **In the file:** `secure_delete` overwrites deleted rows; the write-ahead log keeps them until its next
    checkpoint.
- **Every figure is synthetic or of the local preview.** No figure describes tourists.

## 10. Tenant isolation and permissions (tests)

- **The T5 matrix now covers T6:** the per-endpoint, per-role matrix of `test_portal_api.py` covers the four
  new tenant routes (guides, guide decision, QR code, figures) for eight actors: A's administrator, editor and
  viewer; B's three; an outsider; the operator. The role's answer goes to A's members and the same 404 to
  everyone else, with B's audit unchanged: 32 cases more than T5 (173 → 205 tests in that file).
- **Attacked in `test_guest_api.py`, `test_guest_store.py` and `test_guest_concurrency.py`:**
  - forged tenant ids, link ids and codes (B's link under A, A's link under B, malformed, traversal, SQL
    text, direction controls);
  - approvals by editors, viewers, B's people, the outsider and the operator;
  - stale versions and invalid statuses (`published`, `public`, `draft`, `changed`);
  - extra fields;
  - figures across organisations;
  - small-count and empty-set disclosure;
  - invalid and future periods;
  - unauthorised QR codes;
  - replays and repeated openings;
  - withdrawn and suspended guides;
  - membership revocation;
  - concurrent approval and edit, withdrawal and counting, and the same event from many threads;
  - SQL constraint violations written straight into the file;
  - the v1 upgrade;
  - a guest transaction that has no tenant method at all.

## 11. The partner page (`/portal`)

- **The T5 page, extended:** guide status per link, administrator-only "Approve for guests on this computer"
  and "Withdraw from guests", each after a confirmation that says what it does; while another change runs,
  nothing is asked or sent and the page says so (T6 page review 2).
  - **The approval names the versions shown.**
  - **Focus:** after a decision, the focus returns to the link's item (review 3).
- **The QR block:**
  - **What it shows:** the code drawn on a canvas, the address as text, "Download as PNG", "Close" and a note
    that it opens on this computer only.
  - **Before drawing:** the answer's address must be the guide's own loopback address, and the modules must
    be a QR matrix.
  - **When it goes:** with its guide's preview, the organisation or the sign-in.
- **The figures block** (administrators and editors):
  - **Controls:** first and last day, with loading, done, empty, error and "give both days" messages.
  - **Each cell:** link label, day, event and place, origin, count.
  - **Totals:** of shown figures only.
  - **Defensive:** it never shows a cell below 10 or a malformed one, even if one were sent.
  - **When it goes:** with the role, the organisation or the sign-in.
- **T5's protections apply unchanged:** every T6 request belongs to its view (organisation, opening and
  sign-in), and an answer about a view that is gone is dropped. The scenarios include a QR code and figures
  arriving after another organisation was opened, and a sign-out with a QR code open.

## 12. Languages

| Catalog | Version | Messages | Review |
|---|---|---|---|
| Tourist (`locales/{en,fr,es,ar}.json`) | 1.4.0 → 1.5.0 | 342 (one error sentence added: `guide_unavailable`) | en source; fr, es, ar draft |
| Portal (`locales/portal/*.json`) | 1.0.0 → 1.1.0 | 202 (154 + 48: guide decisions, QR codes, figures) | en source; fr, es, ar draft |
| Guide (`locales/guide/*.json`, new) | 1.0.0 | 45 | en source; fr, es, ar draft |

`check-locales` → RESULT: OK (placeholders, plural categories per language, no markup or direction controls,
NFC; French no-break spaces before `:` and `;`, typographic apostrophes). The privacy notice exists in four
languages; **no fluent reader or lawyer has reviewed it** (PA-T6.5, DELEGATED / PENDING). Accessible names
start with their visible words in every language (tested). The partner page shows figures, their days and
totals as the service sends them (Western digits, ISO dates), as T5's values are; the guest page uses the
language's digits.

## 13. Browser and mobile check (Chromium, the in-app browser)

A loopback `serve` on port 8765 over a scratch store outside the repository. Synthetic seed; a guide approved
over HTTP; synthetic figures from `portal-seed-guest-counts`; synthetic development tokens of the scratch store.
Two passes: one before the review fixes (the rows without a mark) and one on the final code, with a new store
(the rows marked **final**).

| Check | Result |
|---|---|
| Guide page before any choice | 7 same-origin requests (page, two stylesheets, script, catalog, guide, catalogue); **no counting request** |
| A place's sources opened before choosing | no counting request; the store then held no view of that place |
| "Allow counting", then another place | exactly two POSTs (`opened`, then `landmark_viewed` of the second place); the store held exactly those two figures of `local_preview`, value 1 |
| 375 px, English and Arabic | horizontal overflow 0; no visible control under 44 × 44 px; Arabic `dir="rtl"`, Arabic-Indic digits, Arabic names (`lang="ar" dir="rtl"`) |
| Device | no cookie, no `localStorage` or `sessionStorage` entry |
| Partner page, administrator | guide states per link; Approve, Withdraw and QR buttons whose names start with their visible words; the guest address shown |
| QR code in Chromium | the canvas (328 × 328 pixels, shown at 256 CSS pixels) read pixel by pixel to a 33 × 33 matrix, which `tests/qr_reader.py` decoded to the guide's address; the quiet zone has no dark pixel; focus on the QR title |
| Figures | 25 cells, none below 10; the local preview's figures of 1 not shown; totals of shown figures |
| Partner page in Arabic at 375 px, QR open | overflow 0, no small control, the canvas 256 px wide inside the panel |
| Server log | the route template only, never the code; no client address; one Windows connection-reset message (benign) |
| **final** Guide page at 375 px, English | before any choice: no counting request; overflow 0; no visible control under 44 × 44 px; no cookie and no storage entry; the two consent buttons have the same classes; the notice says that reports never show a total below 10 and that someone who also sends events could still work out a smaller one, and when a figure stops being shown and is deleted; the source buttons are named "Show its sources: <place>" |
| **final** "Allow counting", then the Qaitbay citadel's sources | exactly two POSTs to the guide's events, both answered 204, none before the choice. Chromium's network log marks both `net::ERR_ABORTED` after the 204 (the page never reads the empty answer; not investigated further). The server log records the two POSTs answered 204, and the store held exactly two `local_preview` figures of 1 (`opened`; `landmark_viewed` of `lm_qaitbay_citadel`), each kept until 2027-02-15 |
| **final** Partner page, QR code | the canvas (328 × 328 pixels) sampled at module centres to a 33 × 33 matrix, which `tests/qr_reader.py` decoded to exactly the guide's address |
| **final** Figures | on 2026-11-18 both date inputs end at 2026-11-17 (`max`, yesterday in UTC). The default report covers 2026-10-21 to 2026-11-17: 25 cells from 10 to 37. The 15 synthetic cells of 1 to 9 in that period and the day's two local-preview figures are not in the answer. Shown openings 298, the sum of the shown opening cells |
| **final** Partner page in Arabic at 375 px | `dir="rtl"`; overflow 0; no visible control under 44 px; no cookie or storage entry; the QR button's name starts with its visible words |
| **final** Server log | one GET of the guide (200) and two event POSTs (204), recorded by route template, never by code; three 404s without a route (no path is logged); one Windows connection-reset message when the browser closed a connection |

**Not verified:** Safari, Firefox, real phones, a screen reader, and the native confirmation dialogs in the
browser (exercised in the Node.js harness only).

## 14. Independent reviews and fixes

Two independent reviewers who did not write T6 (backend and pages), then a fresh post-fix reviewer. Reviews
of code, not a penetration test; model reviews do not replace external human or company approval.

| ID | Severity | Finding | Status |
|---|---|---|---|
| F1 | Medium | A member can work out a figure below 10 by sending events and comparing; reports including today revealed timing | **PARTLY FIXED**: reports cover ended days only (timing closed); the insider limit is documented and left to D-Q45 (§9.4) |
| F2 | Low | Retention enforced only on access; a longer setting brought data back; deleted rows left in free pages | **FIXED**: a last kept day per figure; purge at start-up; `secure_delete` |
| F3 | Low | An editor's link deletion destroyed an approved guide and its figures | **FIXED**: administrator only (409 `guide_exists`); audited with `guide_status` |
| F4 | Low | The event limiter was charged before validation, by made-up codes | **FIXED**: charged only for valid events of available guides, after a read-only check (post-fix N2) |
| P1 | Medium | Without its catalog, the guide page asked for consent with raw keys and counted | **FIXED**: the question is asked only when it can be worded |
| P2 | Medium | A confirmed approve or withdraw was dropped silently while another change ran | **FIXED**: refused before asking, and said |
| P3 | Medium | Focus lost after approve or withdraw (an `<li>` without tabindex); the harness focused anything | **FIXED**: tabindex on link and member items; the harness focuses only what a browser would |
| P4 | Medium | The guide's source buttons failed WCAG 2.5.3 (label in name) | **FIXED** in four languages |
| P5 | Low | Retention wording overstated | **FIXED**: "no longer shown after N days, deleted at the next start, count or report" |
| P6 | Low | Unequal prominence of the consent choices | **FIXED** |
| P7 | Low | The consent status was rewritten at every redraw | **FIXED**: once per choice |
| I1–I6, P8–P12 | Info | Organisation name not pinned by the approval; approval survives the approver's demotion; no code rotation; keys stop exact replays only; no limit on guide reads; `\d` in the day pattern; QR download and kept state after withdrawal; harness notes | I6 and the QR/state items **FIXED**; the others recorded (§14.1) |

**Post-fix review.** A fresh reviewer who had not reviewed T6 read the fixed code, ran its own probes (HTTP,
event floods, cross-organisation requests, the write-ahead log, the command line) and its own mutations. **No
finding of Medium or higher.** Five Low findings, each fixed with a test:

| ID | Severity | Finding | Status |
|---|---|---|---|
| N1 | Low | Beyond the per-minute limit an event got 429 with `Retry-After`: a sender learnt how many events had arrived that minute, a timing signal beside F1 | **FIXED**: dropped with the same empty 204 and no `Retry-After`; not counted (`test_guest_events_are_limited_per_guide_and_minute`) |
| N2 | Low | A made-up event (a place outside the guide) took the write lock before it was refused | **FIXED**: the guide is read in a read-only transaction and the event checked before the limit and any write (`test_refused_events_use_up_no_limit`; mutations R9, N2) |
| N3 | Low | The partner page could send a last day that had not ended, and its hint did not say so | **FIXED**: the date inputs end at yesterday (UTC); the page refuses a later day, says why and sends nothing (`test_a_last_day_that_has_not_ended_is_refused_by_the_page`; mutation N3) |
| N4 | Low | `portal-seed-guest-counts` accepted more days than the retention keeps | **FIXED**: at most `min(92, retention − 1)` ended days (`test_synthetic_guest_figures_are_written_for_an_approved_guide_only`; mutation N4) |
| N5 | Low | The consent notice said the organisation "never sees a total below 10", which F1's residual contradicts | **FIXED** in four languages: reports never show a total below 10; someone who also sends events could still work out a smaller one (`test_the_page_says_what_counting_keeps_before_asking`) |

It also named untested paths, now tested: an approval asked while a withdrawal runs, the focus after a
member's role change, the Arabic retry button's name, equal classes of the two consent buttons, and a last day
that has not ended.

### 14.1 Open after the reviews (Low and Info only, plus F1's documented limit)

- **F1 (residual):** the insider-injection limit of threshold suppression (§9.4), for D-Q45.
- **Approvals:** the organisation's display name is shown to guests without re-approval (only administrators
  can change it). An approval stays valid after the approving administrator is demoted or removed.
- **Codes:** they never rotate. Deleting the link is the way to end a leaked code; approving a withdrawn guide
  again revives its printed codes.
- **Guide reads:** no per-client limit on `GET /v1/guest/guides/{code}` (codes are not guessable; limits at
  the edge belong to T7, D-Q34).
- **An open guide page** keeps what it loaded after a withdrawal until it is reloaded. The browser's own
  history keeps the `?x=` address.
- **Retention:** an expired figure stays in the file while nothing starts, counts or reads (never shown); the
  write-ahead log keeps deleted rows until its next checkpoint.
- **SQLite trust boundary (T5, unchanged):** no row-level security. A process with write access to the file
  can change rows, guides and figures; a changed schema closes the portal and the guest routes.
- **Day boundaries:** the period checks use UTC days. An organisation east of UTC sees its "yesterday" end at
  local morning hours.

## 15. Security regression tests

Every fix of §14 has a regression test that fails without it (§16):
- `test_report_periods_cover_ended_days_only`, `test_figure_period_order_length_and_default` (F1);
- `test_expired_figures_are_deleted_at_start_and_a_longer_retention_brings_nothing_back`,
  `test_the_service_deletes_expired_figures_when_it_starts`, `test_a_later_write_never_extends_the_last_kept_day`,
  `test_deleted_rows_are_overwritten_in_the_file` and the constraint cases of `keep_until` (F2);
- `test_deleting_the_itinerary_or_the_link_ends_the_guide` (F3);
- `test_refused_events_use_up_no_limit` (F4);
- `test_without_its_texts_the_page_asks_nothing_and_counts_nothing` (P1);
- `test_a_decision_asked_while_another_change_runs_is_refused_and_said_so` (P2);
- `test_the_focus_returns_to_the_link_after_a_decision` (P3);
- `test_each_control_name_starts_with_its_visible_words` (P4);
- `test_the_choice_is_announced_once` (P7);
- `test_guest_events_are_limited_per_guide_and_minute` (N1: the same 204, no `Retry-After`);
- `test_refused_events_use_up_no_limit` (N2);
- `test_a_last_day_that_has_not_ended_is_refused_by_the_page` (N3);
- `test_synthetic_guest_figures_are_written_for_an_approved_guide_only` (N4);
- `test_the_page_says_what_counting_keeps_before_asking` (N5);
- `test_an_approval_asked_while_a_withdrawal_runs_is_refused_and_said_so`,
  `test_the_focus_returns_to_the_member_after_a_role_change`,
  `test_the_retry_button_is_named_by_its_visible_words_in_arabic`, `test_the_two_consent_choices_look_the_same`
  (the post-fix reviewer's untested paths).

## 16. Mutation testing

Each mutation removes one claimed protection in a copy of the tree (the working tree is never written) and
runs the tests that should catch it.

| Round | Code | Caught | Survived |
|---|---|---|---|
| 1 | before the review fixes | **38 of 44** | A3, A4, A3+A4 (an editor approving: store, then service, then both), F1, F2 (figures below 10: store, then service), J2 (an opening counted again after "allow, stop, allow") |
| 2 | after the fixes (44 + 15 for the fixes) | **53 of 59** | A3, A4, A3+A4, F1, F2, R2 (the read filter on the last kept day) |
| 3 | the final code (round 2's 59, and N2, N3, N4 for the post-fix fixes) | **56 of 62** | the same six: A3, A4, A3+A4, F1, F2, R2 |

**What the survivors are:**
- **A3, A4 and A3+A4** are redundant layers: the audit record of an approval also requires `manage_guides`.
  Removing all three layers (A3+A4+A10) is caught, and also by the HTTP test alone
  (`test_only_an_administrator_approves_and_only_in_their_organisation`).
- **F1 and F2** are redundant layers too: the response model refuses a count below 10. F1+F2 is caught.
- **R2** is redundant with the purge that runs first in the same transaction. R2+R3 is caught.
- **J2 was a real gap of round 1**, closed by `test_allowing_again_counts_the_opening_once` and caught in
  round 2.

Round 3 ran on the final code after a baseline of 391 passing tests in the copy. None of the six survivors
of rounds 2 and 3 is an untested invariant. N1 (a 429 instead of the silent 204) was not run as a mutation;
its test asserts the 204, the empty body and the missing `Retry-After`.

## 17. Tests and checks

All on the final tree:

| Check | Command | Result |
|---|---|---|
| Lint and format | `uv run ruff check`, `uv run ruff format --check` | All checks passed; 279 files already formatted |
| Types (strict) | `uv run mypy` | Success: no issues found in 239 source files |
| Import contracts | `uv run lint-imports` | 5 kept, 0 broken (including "Business content never reaches the evidence corpus or the answer layer") |
| Tests and coverage (Windows) | `uv run pytest` | **1,812 passed, 14 skipped** in 234.58 s; coverage **91.25 %** (required 80 %) |
| Real-model tests | `EYE_OF_RA_RUN_MODEL_TESTS=1` on `test_demo_real.py`, `test_encoder_real.py`, `test_gate3_cli.py`, `test_pipeline_real.py` | **30 passed** in 124.44 s |
| Dependencies | `uv run pip-audit` | No known vulnerabilities found (the project itself is not on PyPI and is skipped); `uv lock` resolved 109 packages, unchanged |
| Contract | `eye-of-ra openapi --check` | CURRENT: `contracts/openapi-v1.json` matches the application (28 paths) |
| Catalogs | `eye-of-ra check-locales` | RESULT: OK (tourist 1.5.0: 342 messages; portal 1.1.0: 202; guide 1.0.0: 45; fr, es, ar drafts) |
| Registry, manifests 0.2.0 and 0.1.0, corpus | the slice checks of README.md | RESULT: OK each (the known warning `MAN-MIXED-VERSIONS` on 0.2.0) |
| Gate 3 | `gate3-report --check`, `--check-manifest reports/milestone_09_reproducibility.json` | CURRENT (`milestone_09_gate3_eval.json` sha256 `e5d25488958e`; 10 files) |
| Answer audit | `answer-audit-package --check` | CURRENT (`6f3f3976bda8`); the audit DELEGATED / PENDING |
| Source snapshot | `source-snapshot --out reports/product_t6_source_snapshot.json`, then `--check` | `11165e72…6d942`, 266 files; SAME |
| Mutations | §16 | 56 of 62 caught on the final code |

The static checks and the full suite ran after the last change to `src/` or `tests/`; the real-model tests,
`pip-audit` and the snapshot were run again at the end of the session on the same files.

**Against T5** (CI on Linux: 1,634 passed, 12 skipped, 91.02 %; T5's own run on this Windows machine: 1,632
passed, 14 skipped, 91.01 %): 180 more passing tests on the same machine, the same 14 skipped, and coverage up
0.24 points. Of the 180: 139 in the six new test files, 32 in the T5 matrix of `test_portal_api.py` and 9 in
extended T5 tests. The Linux CI count of T6 is not known: nothing was pushed.

**Existing tests changed** (none weakened):
- **Version pins:** the contract (1.4.0 → 1.5.0) and the catalog versions, as T4 and T5 did.
- **Exact lists that now include T6:** the shipped page files, the locale folders, the editor's permissions
  (`view_figures`), the forbidden-module list of the import contract, and the operations of the contract.
- **A tamper case:** `PRAGMA user_version = 2` is now the current version, so it was replaced by versions 1
  and 3.
- **Routes and matrix:** the portal page's synthetic routes gained `/guides`, which the page now requests;
  the T5 matrix gained the four T6 routes.
- **The harness:** `focus()` now behaves like a browser. It broke none of the T1–T5 page tests.

## 18. Research protections and snapshots (unchanged)

- **Research assets untouched:** no research data, test or holdout image, model weight, threshold,
  calibration, preregistration, ledger, evidence corpus, benchmark or landmark fact was read for change or
  changed.
- **Research checks current:** `gate3-report --check`, `--check-manifest` and `answer-audit-package --check`
  are CURRENT (§17).
- **Statuses unchanged:** AC-1 partly met; AC-4 not met; AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING;
  Gate B OPEN; Gate 2's independent evaluation OPEN; Gate 3 NOT PASSED; AC-15 PENDING (D-Q35); AC-16 NOT MET
  (D-Q31); AC-18 NOT MET; NFR-3 NOT MET; Gate 4 NOT PASSED.
- **Tourism snapshots:** no T1–T5 snapshot file changed. The T5 v3 snapshot now reports DIFFERENT by design
  (T6 changed the source); it is kept, not regenerated. T6's own snapshot is
  `reports/product_t6_source_snapshot.json`.

## 19. Blockers of T2 to T5 still open

- **T2:** answers in the visitor's language blocked (no licensed fr, es, ar source; D-Q39, D-Q41);
  native-speaker sets and the human answer audit not done.
- **T3:** screen-reader pass DELEGATED / PENDING; speed targets PENDING (D-Q35) and NOT MEASURED; real devices
  and other browsers NOT VERIFIED.
- **T4:**
  - no map (D-Q43);
  - one coordinate source (PA-T4.1 BLOCKED);
  - no dated visiting facts (PA-T4.2 NOT MET, D-Q27).
- **T5:** no reviewed production authentication (PA-T5.2 NOT MET; D-Q42, D-Q34); D-044 Proposed; the SQLite
  direct-file-write boundary; N2 partly fixed.

## 20. T6 acceptance status

| ID | Status |
|---|---|
| PA-T6.1 Before consent, no analytics request | **MET in the tested configurations** (Node.js harness, Chromium network log, loopback). Not verified in other browsers or on devices |
| PA-T6.2 Never stored: photographs, question text, precise locations, device identifiers | **MET on synthetic data** (the stored columns, refused fields, no access log). Not verified on any deployment |
| PA-T6.3 Counts below 10 suppressed | **MET for reports** (store, service, response model and page, tested). Limit: suppression alone does not resist a member who sends events (§9.4, D-Q45) |
| PA-T6.4 Retention limited, enforced and tested | **PARTLY MET**: enforced and tested with a provisional 90-day value; the limit itself is **BLOCKED** on D-Q45's legal review |
| PA-T6.5 Privacy notice in four languages, reviewed by a fluent reader | **NOT MET**: written in four languages as unreviewed drafts; the fluent-reader review is DELEGATED / PENDING and the legal review PENDING |
| Embeddable view (scope) | **NOT BUILT, BLOCKED** (§2) |
| Public links and QR codes (scope) | **BLOCKED** (hosting, publication policy) |

**T6 is NOT PASSED.** Checkpoint P3 (after T6) is NOT REACHED: T5 is not passed, and P1 and P2 are not
passed.

## 21. Decisions and product gates

- **D-045:** Proposed (this milestone).
- **Unchanged:** D-044 Proposed; D-043 Proposed.
- **Open:** D-Q34, D-Q42, D-Q43, D-Q44 and D-Q45. D-Q4, D-Q14, D-Q20, D-Q30, D-Q31 and D-Q38 to D-Q41 were not
  answered.
- **Checkpoints:** P1 NOT PASSED, P2 NOT PASSED, P3 NOT REACHED, P4 NOT REACHED.

## 22. Files

**New (21 files, untracked):**
- Domain, application, adapters, interfaces: `src/eye_of_ra/domain/guest_guides.py`,
  `src/eye_of_ra/application/guest.py`, `src/eye_of_ra/adapters/qr_codes.py`,
  `src/eye_of_ra/interfaces/guest_api.py`.
- The guest page: `src/eye_of_ra/interfaces/static/guide.html`, `guide.css`, `guide.js`, and
  `static/locales/guide/{en,fr,es,ar}.json`.
- Tests: `tests/guide_world.py`, `tests/qr_reader.py`, `tests/unit/test_guest_guides.py`,
  `tests/integration/test_guest_api.py`, `test_guest_store.py`, `test_guest_concurrency.py`,
  `test_page_guide.py`, `test_page_portal_guides.py`.
- Reports: this report and `reports/product_t6_source_snapshot.json`.

**Modified (49 tracked files):**
- Source (23): `adapters/portal_store.py`, `application/portal.py`, `config/settings.py`,
  `domain/portal_ports.py`, `domain/tenancy.py`, `interfaces/api.py`, `api_errors.py`, `cli_multilingual.py`,
  `cli_portal.py`, `cli_slice.py`, `portal_api.py`, `web_ui.py`, `static/portal.{html,css,js}`, the four tourist
  catalogs and the four portal catalogs.
- Tests (15): `architecture/test_portal_boundaries.py`; `integration/test_api_service.py`,
  `test_demo_page_script.py`, `test_demo_real.py`, `test_demo_ui.py`, `test_discovery_api.py`,
  `test_multilingual_api.py`, `test_openapi_contract.py`, `test_page_portal.py`, `test_portal_api.py`,
  `test_portal_cli.py`, `test_portal_store.py`; `js/page_harness.js`; `unit/test_locales.py`,
  `unit/test_tenancy.py`.
- Build: `pyproject.toml` (`segno`, package data of `locales/guide`, the import contract), `uv.lock` (`segno`
  1.6.6 only).
- Contract: `contracts/openapi-v1.json` (regenerated, 1.5.0, 28 paths).
- Documents (8): `ARCHITECTURE.md`, `CLAUDE.md` (repository map), `DECISIONS.md` (D-045, the D-Q45 note, the
  T6 outcome, T5 CI #20), `IMPLEMENTATION_STATUS.md`, `LOCALIZATION.md` (§1.12), `PRODUCT_STATUS.md` (§4e),
  `README.md`, `RUNBOOK.md`.

**Not touched:** research data, the test split and the holdout, model weights, thresholds, calibration, the
preregistration and the ledger, the evidence corpus, benchmarks, landmark facts, every earlier report and
snapshot, and the unrelated root file.

## 23. Git working tree

- Branch `main`; HEAD `e28938a85a6c53ebcc68b32c256a6084d78ff0e0`, the same as `origin/main` at the preflight.
- **Nothing staged, nothing committed, nothing pushed, nothing deployed.**
- `git status`: 49 modified tracked files (`git diff --stat`: 3,469 insertions, 259 deletions, before this
  section was written) and 19 untracked entries: 18 of T6 (the 21 new files above; `static/locales/guide/` is
  one entry) and the unrelated root file `tone 4 end-to-end vertical slice…` (4,916 bytes, dated 2026-11-09),
  untouched.
- No image, weight, store, cache, `.env` or screenshot is in the working tree. The browser stores, the
  synthetic tokens, the mutation copies and the logs are in the session's scratch folder outside the
  repository.
- No branch, tag, stash or remote was created or changed.

## 24. Readiness for an independent T6 review

**Ready for an independent T6 review of the working tree; not ready for acceptance.**
- **What a reviewer gets:** this report, D-045 (Proposed), PRODUCT_STATUS.md §4e, the source snapshot (`--check`
  must say SAME on the tree reviewed), and the commands of §17 to run again.
- **Where to look first:**
  - F1's residual: an insider who sends events can work out a small figure (§9.4, D-045 item 9);
  - the silent drop beyond the limits (§9.1);
  - the SQLite trust boundary (§14.1);
  - the consent and privacy texts, which are unreviewed drafts;
  - the six mutation survivors (§16).
- **Still open, outside this milestone:**
  - D-Q45 (retention, consent, processor; the F1 choice);
  - the fluent-reader review of the guide's texts and its privacy notice (PA-T6.5, DELEGATED / PENDING);
  - hosting and public links (D-Q44, T7);
  - production authentication (D-Q34, D-Q42);
  - the embeddable view (BLOCKED);
  - Linux CI on a pushed commit, which needs the owner's decision to commit.
- **T6 is NOT PASSED.** No research status moved. T7 was not started.
