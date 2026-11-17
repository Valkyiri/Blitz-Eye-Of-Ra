# Tourism product T4: landmark discovery, the maps foundation and the itinerary

**Date:** 2026-11-17.

**Product milestone:** T4 of T1–T8 (PRODUCT_SPEC.md). Design: D-043, **Proposed**: the recommended restricted
development architecture, formal owner acceptance **PENDING**. D-Q43, the map provider, stays **OPEN**. No
interactive map exists.

**State:** implemented and tested on the working tree over `6a1fdac`, measured in a browser, reviewed by two
independent reviewers, then by a fresh reviewer after the fixes, then by another fresh reviewer before the
commit (§16). Committed on `6a1fdac` in the owner-authorized restricted T4 engineering closeout as
`feat: add offline landmark discovery and itinerary planning`, and pushed; the GitHub Actions run of that
commit is verified after the push and reported outside this file, which the commit contains. **T4 is not
complete** (§19), and checkpoint P2 is **NOT PASSED** (§20).

This is a product report. It creates no acceptance evidence for a research gate and moves no research status
(§17). Every number below comes from a command or a browser measurement run in this session. The code that ran
is the working tree, recorded by its source snapshot `reports/product_t4_source_snapshot.json`
(`4448ec84…`, 224 files); `6a1fdac` is only its base commit. Frontend tests and browser measurements are
product checks, not research validation.

## 1. Preflight

| Check | Result |
|---|---|
| Repository | `E:\Blitz Eye Of Ra`, branch `main`, remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git` |
| HEAD and `origin/main` | both `6a1fdac47c968ecfabe51efa8ebef0ec56ec63a6` (T3, `feat: build mobile-first multilingual tourist experience`, 2026-11-17 13:45 +0200) |
| T3 CI | GitHub Actions run #18 (https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/44076943031): success, all 16 steps; 1192 passed, 11 skipped, coverage 90.45 % on Linux. Verified in the job log at the T3 closeout; recorded now in PRODUCT_STATUS.md and IMPLEMENTATION_STATUS.md |
| Working tree at the start | clean apart from the unrelated untracked root file `tone 4 end-to-end vertical slice…` (4,916 bytes), which T4 leaves untouched |
| Baseline before T4 | local: 1190 passed, 13 skipped, 90.44 %; real-model tests: 38 passed |

## 2. The authoritative T4 requirements

PRODUCT_SPEC.md §3 (T4) takes precedence. Scope: a map of the supported landmarks and of the identified one;
curated itineraries; visiting information that is dated and sourced (D-Q27). Constraints: the map provider is
chosen by D-Q43; the device's location is never read without opt-in and never sent to a third party without
consent. Proposed criteria (confirmed by the owner at P2, not passed):

| ID | Criterion (PRODUCT_SPEC.md) |
|---|---|
| PA-T4.1 Coordinates | Each landmark has coordinates from a cited source, within 100 m of a second, independent source |
| PA-T4.2 Itineraries | Every stop's facts are cited and dated |
| PA-T4.3 Without location | The product works fully when location is refused |
| PA-T4.4 Consent | No third-party request is made before consent, checked from the browser's network log |
| PA-T4.5 Languages | The map works in the four languages and in right to left |

The owner's T4 brief restricts the milestone to local development: discovery and browsing, region and
category filters, search by stable ids and aliases with disambiguation, verified location metadata, a basic
itinerary (add, remove, reorder, duplicates prevented, reset), four languages, deterministic tests and a
development evaluation. Not authorised: external map APIs or SDKs, paid services, map tiles, unlicensed
geographic data, geolocation, location storage, trip-planning language models, travel times, live hours or
prices, real customer data, public deployment. No ROADMAP file exists; PRODUCT_SPEC.md §3 is the roadmap.

## 3. Discovery architecture (D-043, Proposed; owner acceptance PENDING)

D-043 is recorded as the recommended restricted development architecture: local landmark discovery and
region-based lists; no external map provider; no route generation; no geolocation collected; no downloaded
map tiles; single-source coordinates labelled approximate; D-Q43 OPEN. Formal owner acceptance is PENDING.

| Approach | Outcome |
|---|---|
| A. Offline discovery from verified coordinates with a local visualisation | **Adopted in part.** Discovery works on the catalogue the service already serves and needs no network once loaded; coordinates come from the cited corpus. No picture of positions is drawn: with one unchecked source per landmark, even a schematic plot would suggest a cartographic accuracy nobody has verified. The list is ordered by region from north to south by recorded latitude, and says so |
| B. A map-provider abstraction with a disabled or fake provider | **Not built.** D-016 (baseline first) admits no port without a second implementation, a test seam or an ablation, and there is no provider while D-Q43 is open. The contract's `location` block and the page's single reading of it (`locationOf`) are the seam a later map would use |
| C. An external map SDK | **Rejected for T4, not activated.** Not authorised (D-Q43), and it would need third-party requests, a wider content security policy and attribution |

```
corpus (committed)                     service                                  page (one script, same origin)
data/corpus/slice-0.2.0  ── read ──▶  domain/locations.py ─▶ catalogue ─▶ GET /v1/landmarks (location, 1.3.0)
  Wikidata coordinate sentence          (cited item document,                     │
  in the item's own document             admissible license,                      ▼
                                         builder's position, fail closed)    discovery: search, filters,
                                                                             regions north → south
                                                     GET /v1/landmarks/{id} ◀── sources, only when asked
                                                                             itinerary: in memory only
```

- **Service.** `domain/locations.py` (standard library and `domain/licensing.py`) reads the corpus builder's
  Wikidata coordinate sentence (`Wikidata records the coordinates of <label> (<Q-id>) as <lat>, <lon>.`) from
  the item's own document; `SlicePipeline._locations` passes it to `build_catalogue`; `interfaces/api.py`
  returns it as `location`. Nothing is geocoded and no data file is added.
- **Contract 1.3.0** (an addition only; `contracts/openapi-v1.json` `fd4e4173…` → `2af75721…`,
  `openapi --check` CURRENT, 9 paths).
- **Page.** Two sections after the evidence: "Explore the landmarks" (`#discover`) and "Your itinerary"
  (`#itinerary`), and a fourth journey link "Explore and plan". No framework, no new file, no external resource.

## 4. Coordinate availability and provenance

The landmark registry holds no coordinates. The committed corpus holds one coordinate statement per served
landmark; no second, independent source is in the repository.

| Landmark | Cited item | Recorded (5 decimals, builder's format) | Shown on the page | Scope | Source document (revision) | License | Retrieved | Independent sources | Validation |
|---|---|---|---|---|---|---|---|---|---|
| Great Sphinx of Giza | Q130958 | 29.97527, 31.13768 | 29.98° N, 31.14° E | monument | `wikidata:Q130958@2563567121` | CC0-1.0 | 2026-11-09 | 1 | `single_source` |
| Mortuary Temple of Hatshepsut | Q660692 | 25.73806, 32.60694 | 25.74° N, 32.61° E | monument | `wikidata:Q660692@2550115718` | CC0-1.0 | 2026-11-09 | 1 | `single_source` |
| Great Temple of Abu Simbel | Q134140 | 22.33694, 31.62556 | 22.34° N, 31.63° E | **site** (Abu Simbel) | `wikidata:Q134140@2566065082` | CC0-1.0 | 2026-11-09 | 1 | `single_source` |
| Citadel of Qaitbay | Q1938065 | 31.21300, 29.88520 | 31.21° N, 29.89° E | monument | `wikidata:Q1938065@2541791577` | CC0-1.0 | 2026-11-09 | 1 | `single_source` |

- **Precision.** The builder writes every coordinate with five decimals whatever the source's precision
  (Qaitbay's 31.213 becomes 31.21300). The contract says so: `format_decimals` 5 (a format) and
  `source_precision` `null` (not recorded). The page shows two decimals and the word "approximate".
- **Rules** (fail closed): only a Wikidata item document the catalogue cites for the landmark, with the scope
  `landmark` or `site` and an admissible license; the sentence names that document's own item and title and
  stands where the builder writes it (directly after the item's header, with no description closing after it);
  the monument's position is preferred to its site's; two values, two disagreeing documents, a value out of
  range or an untrusted document give no location. Text planted on Wikidata can therefore withhold a location
  but not supply one; structured coordinates in the corpus would close even that and need a corpus rebuild,
  outside T4.
- **Verified** on the composed service (`test_demo_real.py`, real-model run) and over HTTP from the committed
  corpus (`test_discovery_api.py`).

## 5. Map-provider decision status

D-Q43 is **OPEN** and annotated in DECISIONS.md: T4 shows no map and calls no provider. A map also needs the
second, independent source of coordinates PA-T4.1 asks for. D-043 is Proposed; it does not answer D-Q43 or
D-Q27.

## 6. Files

| Kind | Files |
|---|---|
| New source | `src/eye_of_ra/domain/locations.py` (175 lines) |
| Changed source | `application/pipeline.py`, `domain/catalogue.py`, `interfaces/api.py`, `interfaces/static/index.html`, `app.css`, `app.js`, `locales/{en,fr,es,ar}.json` |
| Contract | `contracts/openapi-v1.json` (regenerated, 1.3.0) |
| New tests | `tests/unit/test_locations.py` (41), `tests/integration/test_discovery_api.py` (7), `tests/integration/test_page_discovery.py` (38) |
| Changed tests | `tests/js/page_harness.js` (click, input and select steps; discovery and itinerary snapshots; `parentElement`; live-region write counts), `tests/api_world.py` (structured statements and sources), `test_demo_real.py` (one gated T4 test), `test_page_mobile.py` (asset budget, §12), `test_demo_ui.py` (the detail address), `test_locales.py` (`kind.` family), version pins in `test_api_service.py`, `test_openapi_contract.py`, `test_demo_page_script.py`, `test_multilingual_api.py` |
| Documents | DECISIONS.md (D-043, D-Q43 note), ARCHITECTURE.md, LOCALIZATION.md, README.md, CLAUDE.md, PRODUCT_STATUS.md, IMPLEMENTATION_STATUS.md |
| Evidence | this report; `reports/product_t4_source_snapshot.json` |

## 7. Search and filtering

- **What is searched:** each landmark's English and Arabic names, its aliases, the draft French and Spanish
  names, and the names of its site and region. Folded for case, accents, punctuation, Arabic short vowels,
  tatweel and letter variants (alef, ya, ta marbuta); every word of the query must appear. At most 80
  characters (the field's `maxlength` and the script's own limit).
- **Shared names are never matched silently.** When the query matches the own names of two or more landmarks
  ("temple"; "Abu Simbel" with both temples listed), all are shown and the page says "N landmarks match
  “query”: choose the one you mean". A match on a region or site only ("Nubia") lists both without that
  notice. Landmarks with identical names are told apart by their site in every control name and announcement.
- **Unsupported and unknown names** ("Karnak", "Eiffel Tower") list nothing and say that only the landmarks the
  service can recognise are listed; the registry's other candidates are never offered.
- **Filters:** region and kind of monument, offered only for the served landmarks; a value the list does not
  offer selects nothing. The two lists are refilled only for a new catalogue or language, so an open list is
  not closed by typing.
- **Spoken count:** the count is written to a separate status region once typing pauses (500 ms) or a filter
  changes, and only when it changed; redrawing for any other reason says nothing.

## 8. Itinerary workflow

- **Add** from a landmark's card ("Add to my itinerary"); the button then reads "Remove from my itinerary" and
  keeps the focus. A landmark is at most once in the itinerary. At most 20 stops: the Add button stays enabled
  and, when pressed, says the itinerary is full; a note says it on the page too.
- **Reorder** with "Move up" and "Move down" (keyboard or touch). The focus stays on the moved stop's button,
  or moves to its other button at an edge; the new position is announced. Verified in Chromium with Enter on a
  focused button.
- **Remove** from the stop (focus to the next stop, else the previous, else the heading) or from the card.
- **Clear** with "Clear the itinerary"; the focus moves to "Bring the stops back", which restores them until
  the itinerary changes again.
- **What a stop shows:** its number, name, site and region, its approximate location from one source (or "not
  available"), and "Opening hours, prices and access are not verified here. Check them before you travel."
- **Labelled** as "a planned sequence of visits in the order you choose. It is not a route: no directions,
  distances, travel times or opening hours are computed, and nothing is kept when you leave the page." The
  order is the visitor's; the page never reorders stops.

## 9. Geographic visualisation and fallbacks

- **No map, no tile, no geocoder, no router, no plot.** The page states it: "No map is shown. No map provider
  has been approved, and each location comes from one source that has not been checked against a second.
  Places are listed by region from north to south by their recorded latitude; no distance or route is
  computed."
- **Missing or unusable location:** "Location not available: the cited sources give no single, consistent
  location." Such a landmark follows those with a location. The page shows a location only with its named
  source, web address, cited item, retrieval date and the validation state it can word.
- **Without the catalogue:** "The landmarks could not be loaded, so none can be listed."; identification is
  unaffected.
- **Offline:** search, filters and the itinerary keep working on the loaded catalogue; a request for sources
  fails with "Try again" and works again once online. A request for sources ends after 20 s.

## 10. Four languages and Arabic right to left

- **66 keys added** to each catalog (1.3.0, 335 keys each); French, Spanish and Arabic are drafts made with an
  AI assistant and labelled as such; `check-locales` RESULT: OK.
- **Wording that does not overstate:** "approximate", "one source, not checked against a second", "planned
  sequence, not a route", "not verified here" in every language. French says "programme de visites" and
  "aucun guidage", not "itinéraire" (which map applications use for directions); Spanish says "indicaciones";
  Arabic uses الإحداثيات for coordinates and الخدمة for the service, never الموقع alone (also "the website").
- **Controls named from their visible label** ("Move up: Citadel of Qaitbay"; WCAG 2.5.3), checked in all
  four languages.
- **Arabic:** the page is right to left; names in Latin script are isolated and marked English; digits are
  Arabic-Indic with the hemisphere in words (٣١٫٢١° شمالًا، ٢٩٫٨٩° شرقًا); no-break spaces keep a coordinate
  on one line in every language.
- **Switching language during editing** keeps the query, the filters, the itinerary and opened sources;
  announcements are cleared (they belong to the language they were made in).

## 11. Privacy controls

- No device location: no geolocation call in the script (test), and the service's
  `Permissions-Policy: geolocation=()` is unchanged.
- No storage, cookie, analytics, beacon or tracking: the itinerary lives in memory and is gone when the page is
  left (tests check the script for every storage API).
- Same origin only: the browser's network log on the loopback service, read before the review fixes (which
  add no request), showed only `127.0.0.1:8765` (the page, its assets, the catalogs, `/v1/limits`,
  `/v1/version`, `/v1/landmarks` and the four landmark details asked for); `connect-src 'self'` is unchanged.
  The tests check that every request of every scenario starts with a single `/`. The query is never sent.
  The closeout smoke test (§12) read the log again on the final tree: only `127.0.0.1:8765`.
- Input limits: query 80 characters; at most 20 stops; the page lists at most 500 landmarks and 50 sources per
  landmark; ids must match `^lm_[a-z0-9_]{1,80}$` and be in the catalogue before a detail is requested; a
  detail for another id is refused; only http(s) addresses become links.
- Loopback only: `serve` unchanged.

## 12. Accessibility verification

**Browser:** Chromium (the in-app browser of the Claude desktop app; touch emulated below 768 px) on a
loopback `eye-of-ra serve` of the final tree, real encoder, offline. State: every landmark added to the
itinerary and every landmark's sources open (61 controls). Measured by `layoutProbe()`
(`tests/js/layout_probe.js`, pasted into the page).

| Width (CSS px) | Languages | Horizontal overflow | Controls | Under 44 × 44 | Clipped | Text checked | Under AA contrast |
|---|---|---|---|---|---|---|---|
| 320 | en, fr, es, ar | 0 | 61 | 0 | 0 | 271–384 | 0 |
| 375 | en, fr, es, ar | 0 | 61 | 0 | 0 | 271–384 | 0 |
| 430 | en, fr, es, ar | 0 | 61 | 0 | 0 | 271–384 | 0 |
| 768 | en, fr, es, ar | 0 | 61 | 0 | 0 | 273–386 | 0 |
| 1280 | en, fr, es, ar | 0 | 61 | 0 | 0 | 273–386 | 0 |

- Arabic was measured right to left in every row. Search states (a query naming two landmarks, no match, an
  80-character unbroken query) were measured at 320 px in English and Arabic before the review fixes: overflow
  0, no small or clipped control, no contrast failure.
- **Filter lists:** the longest option was measured against each list's box. A three-column row cut the
  Spanish "Templo excavado en la roca" (195 px in 170 px) at 1000 px, so the search now has its own row and the
  two lists sit side by side from 720 px; at 768 and 1000 px the longest options fit (195 px in 277 and 393 px).
- **Keyboard:** Enter on a focused "Move down" moved the stop, kept the focus on that button and announced the
  move (Arabic, before the review fixes); on the final tree, clearing moved the focus to "Bring the stops
  back" and undoing restored the four stops with the focus on the heading.
- **Tests:** focus after add, move, remove, clear, undo and while sources load; names that start with the
  visible label in four languages; live-region writes counted; reduced motion (no animation added).
- **Page weight.** Method: the uncompressed bytes of the four files the page loads before the first
  interaction (`index.html`, `app.css`, `app.js`, `locales/en.json`), read from disk with LF line endings,
  which `.gitattributes` (`* text=auto eol=lf`) fixes on every checkout, so CI measures the same bytes; the
  check is `test_the_assets_stay_small_enough_for_a_slow_connection` in `test_page_mobile.py`.

  | | Bytes |
  |---|---|
  | T3 (`6a1fdac`, measured with `git show`) | 132,559 |
  | T4 before the final review's fixes | 173,587 |
  | T4 (final tree) | 174,361 (`index.html` 20,018; `app.css` 30,487; `app.js` 99,550; `en.json` 24,306) |
  | Increase | 41,802, about 31.5 % |
  | Regression limit | 176 KiB = 180,224 (was 160 KiB); headroom 5,863 |

  The 176 KiB limit is a **provisional engineering threshold for the T4 candidate**, not a passed
  mobile-network performance requirement and not an approved product budget. **Performance acceptance:
  PENDING**; PA-T3.4b stays NOT MEASURED, and about 0.9 s of transfer at 1.6 Mbit/s is an estimate. No
  dependency or asset was added; minifying would need a build step (D-042).
- **Closeout smoke test** (final tree, Chromium, 320 × 740, English then Arabic): three stops added (each
  announced, focus kept on the card's button), one moved up (focus kept, "Now stop 2" announced), one
  removed (focus to the next stop's Remove), cleared (focus to "Bring the stops back") and restored (focus to
  the heading, "2 stops are back in the itinerary" / «عادت محطتان إلى خط السير»); a landmark's sources
  expanded in each language (focus on the labelled box «المصادر عن أبو الهول», five sources, English titles
  marked English, the result announced in the page's language); Abu Simbel shown as "Approximate location of
  its site" («الإحداثيات التقريبية للموقع الأثري أبو سمبل»); overflow 0, 43 controls, none under 44 px, no
  unsafe link; the network log held only `127.0.0.1:8765`.
- **Not verified:** a screen reader, other browsers, real devices.

## 13. Missing current travel information

Nothing about opening hours, prices, routes, schedules, access or safety is shown or computed by T4. Every
stop says that hours, prices and access are not verified. The corpus's dated visitor statements stay where
they were (answers under D-Q27, unconfirmed); T4 adds none. PA-T4.2 needs cited, dated facts per stop: not met.

## 14. Development evaluation

Each case of the brief is a scenario run through the unmodified page script (`test_page_discovery.py`,
34 tests), built on the committed corpus's coordinates; edits of responses are SYNTHETIC and labelled. It
measures the page's behaviour, not geographic accuracy: there is no route to be accurate about.

| Case | What is checked | Result |
|---|---|---|
| Valid discovery | 4 landmarks, regions north to south (Alexandria, Giza, Luxor West Bank, Nubia), filters from the catalogue, no request beyond T3's | pass |
| Missing coordinates | no location, a malformed or out-of-range one, one without publisher, address, item, date or with another validation state (11 cases): "not available", listed last, no link | pass |
| Ambiguous matches | "temple" and "Abu Simbel" list both and ask; "Nubia" lists both without asking; identical names told apart by site | pass |
| Region filtering | region, kind, both (nothing left), a value not offered | pass |
| Duplicate stops | a landmark once; a duplicated id listed once | pass |
| Reordering | up, down, edges disabled, focus and announcements | pass |
| Invalid ids | upper case, markup, path, query, empty, non-objects: never listed, never requested | pass |
| Language switching | en → ar → fr → es during editing: stops, query, filters kept | pass |
| Missing operating information | every stop says it is not verified; no hour, price, distance or travel time pattern | pass |
| Unknown landmarks | unsupported and unknown names list nothing; an unknown photograph names nothing and adds nothing | pass |
| Malicious metadata | markup in every field, `javascript:` and `data:` addresses, wrong types, non-object sources: no markup, no unsafe link, page keeps working | pass |
| No-map fallback | no image, canvas, iframe or style written; no map vocabulary in the page or script; the note in four languages | pass |
| Offline | list and itinerary work; sources fail, time out after 20 s, and can be tried again | pass |

A mutation check removed fifteen guards one at a time, on the final tree: the ten of the post-fix round
(focus restore, list refills, publisher, item, real-day date, own-name ambiguity, the source-title filter,
the loading announcement, source-link ids, the list-only cap) and five of the final review (itinerary focus
after a change of language, the guarded drawing of discovery, the location-link id, the longitude range, no
rolled-over date in the sources). **15 of 15 made the suite fail**; the unmutated control passed and the
script was restored byte for byte.

## 15. Tests, checks and coverage

| Check (final tree) | Result |
|---|---|
| `uv lock --check` | the lock file is current (108 packages); `pyproject.toml` and `uv.lock` unchanged by T4 |
| `uv run ruff check .` and `ruff format --check .` | All checks passed; 248 files already formatted (211 Python, 37 Markdown) |
| `uv run mypy` | no issues in 211 source files |
| `uv run lint-imports` | 4 contracts kept, 0 broken |
| `uv run pytest --cov --cov-report=term-missing` | **1276 passed, 14 skipped, coverage 90.56 %** (`locations.py` and `catalogue.py` 100 %); the Node.js page tests ran (Node.js v24) |
| `uv run pip-audit` | no known vulnerabilities (`eye-of-ra` itself is not on PyPI) |
| Permitted real-model tests (`EYE_OF_RA_RUN_MODEL_TESTS=1`, cached weights, offline) | **39 passed** (the 38 of T3 and the new T4 location test on the composed service) |
| `openapi --check` | CURRENT (9 paths) |
| `validate-registry`, `validate-manifest`, `check-corpus`, `check-locales` | RESULT: OK (the manifest's mixed-versions warning is unchanged from before) |
| `gate3-report --check`; `answer-audit-package --check` | CURRENT; CURRENT (audit DELEGATED / PENDING) |
| `source-snapshot --check reports/product_t4_source_snapshot.json` | SAME (`4448ec84…`; the snapshot was written again for the final tree: its first value, `d966f2e1…`, recorded the tree before the final review's fixes and was never committed) |
| M12, T1, T2 (`_v2`) and T3 snapshots | DIFFERENT, by design; not overwritten |

Intermediate runs: before the reviews 1244 passed, 13 skipped, 90.54 %; after the first fixes 1264 passed, 13
skipped, 90.55 %; before the final review 1271 passed, 14 skipped, 90.56 %. The 14th skip is the new gated
test; the last five are the final review's regression tests. Against the baseline: 86 new tests, all T2 and T3
tests unchanged except the version pins, the expected detail address and the asset budget (§12).

## 16. Independent reviews and fixes

Three reviewers, each read-only and without the others' conclusions: a security and privacy review and a
UX, accessibility and localisation review of the first implementation, then a fresh focused review of the
fixes.

**Security and privacy review**

| ID | Severity | Finding | Fix and test |
|---|---|---|---|
| S1 | Medium | A malformed source in a landmark's detail broke rendering for good | `readSources`: objects only, text fields, a title, at most 50 (`odd-sources`) |
| S2 | Low | A field of the wrong type marked the whole service unavailable | typed catalogue entries; discovery drawn outside the start-up `try` (`odd-fields`) |
| S3 | Low | The parser did not tie a statement to its document's own item | item document, Q-id, title, admissible license, fail closed; monument before site (unit and API tests) |
| S4 | Low | A coordinate could be shown without its source | location shown only with publisher, http(s) address, item, date and `single_source` (11 malformed cases) |
| S5 | Low | Sources could load forever and never be retried | 20 s abort, then "Try again" (`sources-timeout`) |
| S6 | Low | A huge catalogue could slow or crash discovery | list capped at 500; computed once per catalogue; region maxima by `reduce` (`crowd`) |
| S7 | Low | Tests proved less than claimed (incl. `//` addresses) | the scenarios above; requests must start with one `/` |
| S8 | Info | "No cited source records it" was not always true | reworded in four languages |
| S9 | Info | `recorded_decimals` invited false precision | `format_decimals` and `source_precision: null` |

**UX, accessibility and localisation review**

| ID | Severity | Finding | Fix and test |
|---|---|---|---|
| U1 | High | Focus dropped to the page when sources finished loading after the visitor moved on | focus path remembered and restored by id; cards focusable (`focus-during-sources`) |
| U2 | Medium | The count live region spoke on every keystroke and every itinerary change | separate status region, after a pause, only on change (`spoken`) |
| U3 | Medium | Accessible names did not contain the visible label | names start with the label, four languages (`u3` test) |
| U4 | Medium | French and Spanish read as navigation | "programme de visites", "aucun guidage", "prévue"; "indicaciones", "planificada" |
| U5 | Medium | Arabic الموقع meant website, location and site | الإحداثيات, الخدمة, الموقع الأثري |
| U6 | Low | Loading and failure of sources not announced; unnamed box and retry | announcements, labelled group, named retry (`sources`, `sources-timeout`) |
| U7 | Low | Ambiguity notice for any multiple result; identical names indistinguishable | own names only; site added to names (`twins`, `ambiguous`) |
| U8 | Low | Filter lists clipped between 720 and 900 px | search on its own row; measured (§12) |
| U9 | Low | Arabic move buttons read as "back to top" | انقل لأعلى / انقل لأسفل |
| U10 | Low | A full itinerary disabled Add without saying why | Add enabled, explains; note on the page (`full`) |
| U11 | Low | Clearing could not be undone | "Bring the stops back" (`plan`) |
| U12 | Low | A coordinate could wrap before N or E | no-break spaces |
| U13 | Info | Test gaps | addressed by the tests named above |

**Focused post-fix review.** Every claimed fix VERIFIED, U6 partly (loading not announced). Eight further Low
findings, all fixed with tests:

| ID | Finding | Fix and test |
|---|---|---|
| P1 | A Wikidata description imitating the sentence was accepted | the sentence must follow the item's header with no description closing after it (unit: four cases) |
| P2 | A broken site document cancelled the monument's own position | trust judged per scope (unit) |
| P3 | Mutations of three guards survived | tests per provenance condition, region-only query, untitled source; mutation check 10 of 10 (§14) |
| P4 | Loading not announced | announced (`sources`) |
| P5 | Focus on a source link jumped after another landmark's sources loaded | links have ids (`focus-on-link`) |
| P6 | The filter lists were refilled on every redraw | refilled only for a new catalogue or language (refill counts) |
| P7 | The 500 cap also cut the coverage list and counts | cap on the discovery list only (`crowd`) |
| P8 | A failure while drawing discovery skipped the control refresh | caught at start-up |

**Final focused review before the commit** (a fresh reviewer who did not write the fixes, on the final code):
P1 to P8 all FIXED; the twelve properties of the closeout brief (focus while sources load, focus after a
change of language, itinerary correctness, no stale information, no unknown-photograph leakage, shared names
and site positions, location validation, no unsafe links or markup, malformed records, no third-party
request or storage, Arabic right to left, time-out and offline) OK except F1. No Critical, High or Medium
finding:

| ID | Severity | Finding | Fix and test |
|---|---|---|---|
| F1 | Low | A focus inside the itinerary fell to the page when a change of language finished | the itinerary's focus path is kept across the redraw (`focus-language`) |
| F2 | Low | The start-up guard of P8 did not cover a change of language | discovery and the itinerary are drawn last and guarded in both paths (`broken-switch`, `broken-start`) |
| F3 | Info | Three guards untested (P8, the location-link id, the longitude range) | tests added (above, `focus-on-location-link`, two longitude cases) |
| F4 | Info | A malformed date could be shown as another real day in fr, es and ar | only a real calendar day is shown (one location and one source case) |
| F5 | Info | The API "conflict" case was refused as untrusted, not as a conflict | the case carries the builder's header |
| F6 | Info | The rules judge one chunk at a time | a test asserts each Wikidata item document of the corpus is one chunk |
| F7 | Info | The stray root file | not staged; left untouched |

The final fixes were checked by tests, the 15-mutation check, the closeout smoke test, the full suite and the
real-model run, **not by a further independent reviewer**.

## 17. Research protections (unchanged)

- Gate 3 NOT PASSED; AC-1 partly met; AC-4 not met; AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING; Gate B
  OPEN; Gate 2's independent evaluation OPEN; AC-15 PENDING (D-Q35); AC-16 NOT MET (D-Q31); AC-18 NOT MET;
  NFR-3 NOT MET; container BLOCKED / NOT VERIFIED; upstream model provenance NOT VERIFIED; Gate 4 NOT PASSED.
- Not changed or read beyond use: the encoder, weights and revision, thresholds, calibration, the recognition
  model, retrieval scoring, the corpus and its historical content, the evaluation manifests, frozen data, the
  preregistration, the ledger and the historical reports. No test or holdout image was read; the browser used
  no photograph. `gate3-report --check` and `answer-audit-package --check` are CURRENT.
- The M12, T1, T2 and T3 snapshots are kept unchanged; after T4 they report DIFFERENT by design.

## 18. T2 and T3 blockers still open

| Item | Status |
|---|---|
| T2: answers in the visitor's language | BLOCKED (no licensed source) |
| T2: native-speaker question sets; human audit of 50 answers per language | NOT MET; DELEGATED / PENDING |
| T2: Recall@5 within tolerance | NOT MEASURED |
| T2: linguistic approval; public multilingual release | PENDING; NOT APPROVED |
| T3: screen-reader pass per language (PA-T3.3b) | DELEGATED / PENDING |
| T3: 4 MB photograph within AC-15 (PA-T3.4a); first interaction within 3 s on throttled 4G (PA-T3.4b) | PENDING (D-Q35); NOT MEASURED |
| T3: real devices and other browsers | NOT VERIFIED |
| T3: the site-level caption | still documented and unchanged (T3 report §15, item 6): for a site-level match, a reference photograph's card still names the landmark; latent, because the service sends no site-level match with this dataset. T4 does not touch it |
| Checkpoint P1 | NOT PASSED |

## 19. T4 acceptance status

| ID | Status |
|---|---|
| PA-T4.1 Coordinates within 100 m of a second, independent source | **BLOCKED**: the second independent coordinate source is missing; one cited source per landmark (Wikidata) |
| PA-T4.2 Every stop's facts cited and dated | **NOT MET**: the required cited and dated stop information is incomplete; a stop's location is cited and dated, no visiting facts are shown (D-Q27) |
| PA-T4.3 Works fully when location is refused | **MET within the implemented offline scope**: no location is ever asked for; discovery and the itinerary never need it |
| PA-T4.4 No third-party request before consent | **MET in the tested browser configuration** (Chromium, loopback service, §11): no third-party request at all |
| PA-T4.5 The map in four languages and right to left | **NOT APPLICABLE** to the current no-map implementation; the map requirement remains outstanding (D-Q43). The discovery list and itinerary work in four languages and right to left (§10, §12) |
| Curated itineraries | **NOT BUILT**: the itinerary is the visitor's own list |

**T4 is not complete.** What the brief asked to build in this restricted milestone is built and verified. No
route accuracy, current travel time, opening hours, ticket price or curated itinerary is claimed.

## 20. Product checkpoint P2

**NOT PASSED.** P2 reviews mobile and maps, privacy of location and the T5 and T6 targets; there is no map,
PA-T4.1 is blocked, PA-T4.2 is not met, and P1 is not passed either.

## 21. Git working tree

- Before the closeout, `HEAD` was `6a1fdac` on `main`, equal to `origin/main`; nothing was staged.
- The T4 commit holds exactly 34 paths, staged by name: 28 modified (10 source files, the contract, 10 test
  files and 7 documents: DECISIONS.md, ARCHITECTURE.md, LOCALIZATION.md, README.md, CLAUDE.md,
  PRODUCT_STATUS.md, IMPLEMENTATION_STATUS.md) and 6 new (`src/eye_of_ra/domain/locations.py`, three test
  modules, this report and `reports/product_t4_source_snapshot.json`).
- The stray root file `tone 4 end-to-end vertical slice…` is not staged and stays untouched (4,916 bytes).
- No amend, rebase, force-push or tag.

## 22. Readiness for an independent T4 engineering review

Ready: the tree passes every check, its source is recorded (`4448ec84…`), and the open items are stated here.
For the owner: D-043 (Proposed, acceptance PENDING), D-Q43 (open), the second coordinate source for PA-T4.1,
D-Q27 for visiting facts, and the page limit of 176 KiB (provisional; performance acceptance PENDING, §12).
Not verified: a screen reader, other browsers, real devices, and an independent review of the final review's
fixes.
