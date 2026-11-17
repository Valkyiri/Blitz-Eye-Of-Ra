# Tourism product T3: the tourist's phone

**Date:** 2026-11-17.

**Product milestone:** T3 of T1–T8 (PRODUCT_SPEC.md). Design: D-042, accepted by the owner at the T3 Git
closeout with restrictions, for development only (§20).

**State:** implemented and tested on the working tree over `d84c9e9`, measured in a browser and reviewed by
two independent reviewers (§15). Committed on `d84c9e9` in the owner-authorized T3 Git closeout as
`feat: build mobile-first multilingual tourist experience`, and pushed. The GitHub Actions run of that commit
is verified after the push and reported outside this file, which the commit contains. **T3 is not complete**
(§18).

This is a product report. It creates no acceptance evidence for a research gate and moves no research status
(§16). Every number below comes from a command or a browser measurement run in this session. The code that ran
is the working tree, recorded by its source snapshot `reports/product_t3_source_snapshot.json` (§14);
`d84c9e9` is only its base commit. Frontend tests and browser measurements are product checks, not research
recognition validation.

## 1. Preflight

| Check | Result |
|---|---|
| Repository | `E:\Blitz Eye Of Ra`, branch `main`, remote `Valkyiri/Blitz-Eye-Of-Ra` |
| HEAD, `origin/main`, remote `main` | all `d84c9e993e5b9b5bd3e50a3df5c20bc906ff436d` (T2) |
| T2 CI | run #17 (https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/43633948491): success, every step, verified in the job log at the T2 closeout; recorded in PRODUCT_STATUS.md and IMPLEMENTATION_STATUS.md |
| Working tree | clean apart from the unrelated untracked root file `tone 4 end-to-end vertical slice…` (4,916 bytes), which T3 leaves untouched; nothing staged; no Git operation in progress |
| API, page and research assets | present and unchanged at the start (`openapi --check` CURRENT) |

## 2. The authoritative T3 criteria

PRODUCT_SPEC.md §3 (T3) takes precedence over the brief. Scope: a phone-first layout, camera capture through
the file input, touch and screen-reader use, slow networks. Its criteria are **proposed targets** that the
owner confirms at checkpoint P1, which is not passed.

| ID | Criterion (PRODUCT_SPEC.md) | How it is measured here |
|---|---|---|
| PA-T3.1 | No horizontal scrolling and no clipped control at 320, 375 and 430 CSS pixels, in all four languages, both directions, measured in a browser | `layoutProbe()` in Chromium (§6) |
| PA-T3.2 | Tap targets at least 44 × 44 CSS pixels | `layoutProbe()`; stylesheet rules (test) |
| PA-T3.3 | WCAG 2.2 AA text contrast; a recorded screen-reader pass (NVDA or VoiceOver) per language | `layoutProbe()`; the pass needs a person |
| PA-T3.4 | A 4 MB phone photograph within the AC-15 budget on the reference hardware (D-Q35); first interaction within 3 s on a throttled 4G profile | needs D-Q35 and a throttled browser |

The brief adds a visitor journey, retry and cancel, offline and time-out handling, a landmark profile, focus
and announcement rules, privacy and storage rules, the T2 tooling issue and CI checks. Each is covered below.

## 3. Interface architecture and design

**No framework (D-042, alternative A).** The page stays one HTML document, one stylesheet and one script, with
no build step and no dependency. Nothing in T3 needs a framework: the page already renders every service text
as text, and the Node.js harness runs the unmodified script. A framework would add a build chain, dependencies
to audit and a second rendering path for untrusted text.

**Separation.** The page only displays. Recognition, question reading, retrieval, evidence grounding,
evaluation and data management stay in the service, which T3 does not change: the API contract is still 1.2.0
and `openapi --check` reports CURRENT.

**Design system** (`app.css`, rebuilt phone first):

- one column from 320 CSS pixels; two at 1000 pixels; side gutters that also clear a phone's notch;
- `--tap: 2.75rem` (44 pixels) as the minimum height and width of every control: buttons, chips, citation
  buttons, the "Show the full passage" toggles, the disclosure toggles, the language list, links on a line of
  their own, the step links and the skip link;
- fields at 16 pixels, so that a phone does not zoom in on focus; zoom is never disabled;
- the dark navy, sand and gold palette of the page, with a 3-pixel focus ring; the current step marked by a
  border and `aria-current`, not by colour alone;
- logical properties only, apart from the one documented exception of T1; the meter fills from the start of the
  line in both directions;
- `prefers-reduced-motion` stops the spinner and the transitions;
- on a touch screen the drop zone says "Choose a photograph from your device", since nothing can be dropped.

## 4. Files

**Changed.**

- **Page:** `src/eye_of_ra/interfaces/static/index.html`, `app.css`, `app.js`.
- **Catalogs:** the four catalogs, 1.2.0, 269 keys each (24 new).
- **Tooling:** `src/eye_of_ra/interfaces/cli_provenance.py` (product evaluations related by their own
  identifiers), `src/eye_of_ra/interfaces/cli_multilingual.py` (`check-locales`), `.github/workflows/ci.yml`
  (three steps).
- **Tests:**
  - `tests/js/page_harness.js`: timers, online and offline events, the focused element and new steps; after
    the review, also aborts, refused clicks on disabled or hidden controls, and the browser's focus fix-up
    (with an option to run without it);
  - `tests/integration/test_page_locales.py`: one expectation, the focus after identifying;
  - `tests/unit/test_evaluation_inputs.py`: product relation and malformed reports;
  - `tests/unit/test_locales.py`: `check-locales`, and no Arabic separator beside a number.
- **Documents:** `DECISIONS.md` (D-042), `PRODUCT_STATUS.md`, `IMPLEMENTATION_STATUS.md`, `LOCALIZATION.md`,
  `ARCHITECTURE.md`, `README.md`, `CLAUDE.md`.

**New.**

- `tests/integration/test_page_mobile.py`: the phone behaviour under Node.js, and static checks.
- `tests/js/layout_probe.js`: the browser measurement (not run by the suite).
- This report and `reports/product_t3_source_snapshot.json`.

**Not changed:** the API and its contract, the service, recognition, thresholds, calibration, the gallery, the
corpus, retrieval scoring, the question interpreter and its lexicon, every dataset file and every historical
report and snapshot.

## 5. The visitor's journey

1. **Opening.** The page opens in the language of the address or the browser, with a selector. Three step
   links (photograph, result, questions) show where the visitor is.
2. **Language.** As in T1: switching redraws everything from what the service returned and sends no `/v1`
   request.
3. **Welcome and photograph.** "Take a photograph" (the camera) and a drop zone that is also the file chooser,
   with the accepted types and size from `/v1/limits`, and the privacy sentence.
4. **Photograph chosen.** A preview (an object address, released when the photograph changes) and Identify.
5. **Processing.** The result panel shows "Looking at your photograph…" with Cancel. The focus moves from
   Identify, now disabled, to Cancel.
6. **Result.** An identified landmark: name in the page's language, other names, site and region, three next
   steps, what the service holds about it, the match score with its explanation, the coverage note and,
   collapsed, its identifiers. An unknown photograph: "Unknown", why, and "Identify another photograph" only.
   The focus moves to the result's heading.
7. **Landmark information.** "What the sources say" asks for the overview: cited statements quoted from English
   sources, with their checks.
8. **Evidence.** Reference photographs and source passages with license, attribution and source link; a
   citation button takes the visitor to its card.
9. **Question.** Typed or chosen from the examples, in the page's language (T2).
10. **Answer or limitation.** A cited answer, or a localized explanation when the question was not understood,
    asked two things, or the sources do not answer.
11. **Another photograph.** "Identify another photograph" or "Use another photograph" clears everything and
    returns the focus to the file chooser. Choosing a new photograph during a request cancels that request.
    Identifying the same photograph again starts the result over: the previous answer and its citations go.

The visitor never needs to know about scores, embeddings or retrieval. The score stays visible and explained
("a similarity score, not a probability"), because PRODUCT_SPEC.md §2.1 asks for it and hiding uncertainty is
not allowed.

## 6. Responsive results (browser)

**Environment.** The in-app browser of the Claude desktop app (Chromium) on Windows 11, against one loopback
`eye-of-ra serve` on this tree (offline, the real encoder). Viewport set by emulation; below 768 pixels the
emulation is a touch phone (coarse pointer, no hover). The pane was hidden, so no screenshot was taken: every
result was read from the live page by `layoutProbe()` (`tests/js/layout_probe.js`).

**States measured.**

- **Opening:** before a photograph, service ready.
- **Full:** an identified landmark (a 256-pixel reduced copy of a calibration-split photograph of the Great
  Sphinx, SHA-256 `4a57eabb…`, checked in the page), its overview answer with five statements and 13 citation
  buttons, three source passages and five reference photographs.
- **Full, sections open:** the same with every collapsible section open.
- **Unknown:** a synthetic picture drawn in the page.
- **Offline:** the offline note shown.

| Width (CSS px) | Languages | State | Horizontal overflow | Controls | Under 44 × 44 | Clipped | Text checked | Under AA contrast |
|---|---|---|---|---|---|---|---|---|
| 375 | en, fr, es, ar | opening | 0 | 16 | 0 | 0 | 92–104 | 0 |
| 320 | en, fr, es, ar | full | 0 | 50 | 0 | 0 | 278–323 | 0 |
| 375 | en, fr, es, ar | full | 0 | 50 | 0 | 0 | 278–323 | 0 |
| 390 | en, fr, es, ar | full | 0 | 50 | 0 | 0 | 278–323 | 0 |
| 430 | en, fr, es, ar | full | 0 | 50 | 0 | 0 | 278–323 | 0 |
| 768 | en, fr, es, ar | full | 0 | 50 | 0 | 0 | 280–325 | 0 |
| 1280 | en, fr, es, ar | full | 0 | 50 | 0 | 0 | 280–325 | 0 |
| 320 | en, fr, es, ar | full, sections open | 0 | 50 | 0 | 0 | 278–323 | 0 |
| 320 | en, fr, es, ar | unknown | 0 | — | 0 | 0 | — | 0 |
| 320 | en, ar | offline note | 0 | — | 0 | 0 | — | 0 |

**What the numbers mean.**

- Arabic was measured right to left (`dir="rtl"`) in every row.
- At 768 and 1280 pixels the content area is 753 and 1265 pixels, inside the scroll bar.
- Text of a disabled control is exempt from contrast (WCAG 1.4.3) and counted apart: 7 elements at the opening.
- Chromium lays out the content of a closed `<details>`, so collapsed content was measured in every row; the
  counts are conservative.

**After the review fixes** (§15) the page was measured again on the final tree. The state was the full one:
the same photograph, verified by its SHA-256 in the page, its identification and its overview answer (five
statements, 13 citation buttons). At 320, 375 and 430 pixels, in en, fr, es and ar:

- overflow 0;
- 50 controls, none under 44 × 44 pixels and none clipped;
- 278–323 text elements checked, none under AA contrast;
- the Arabic step labels ("١. الصورة", "٢. النتيجة", "٣. الأسئلة") at 92 × 44 pixels at 320 pixels.

**Smoke check of the commit candidate** (the closeout tree, on a fresh loopback server, Chromium, 375 pixels,
touch emulated):

- Arabic opens right to left with no overflow, every control at least 44 pixels and the step labels
  "١. الصورة", "٢. النتيجة", "٣. الأسئلة";
- the camera input has `capture="environment"` and the service's types;
- after a choice both file inputs are empty;
- a synthetic picture is "غير معروف", with "تعرّف على صورة أخرى" as the only action, and the focus on the result
  heading;
- switching to fr, es, en and ar sent no `/v1` request and left no overflow;
- the offline note is shown in Arabic; the reduced-motion rule is present;
- every request stayed on the same origin.

**Other browser observations (same session).**

- **Requests:** every request went to the same origin (`127.0.0.1:8000`) apart from the preview's `blob:`
  address. Twelve language switches sent no `/v1` request; each catalog was fetched once.
- **Console:** empty.
- **Local timing** (no throttling): DOM interactive at 99 ms, load at 260 ms. The identification of the
  reduced photograph took 410 ms, end to end in the page.

## 7. Camera and upload

- **Camera.** A second file input, `#camera-input`, with `capture="environment"` and the same `accept` list as
  the chooser (taken from `/v1/limits`). On a phone it opens the camera application. On a computer it opens
  the file chooser, as the page's note says.
- **No camera API.** The page never calls `getUserMedia`. The service's `Permissions-Policy: camera=(),
  microphone=(), geolocation=()` is unchanged, and a test checks both.
- **Server validation stays the source of truth.** Before sending, the page refuses only what the service
  would refuse anyway: an empty file, a HEIC file, a type outside the list, or a file over the size limit.
  Decoding, pixel limits, memory and concurrency are the service's, unchanged.
- **The upload itself.** The photograph is sent as `photograph`; its name stays on the device. It is not kept
  in browser storage. The preview's object address is released when the photograph changes or the page is
  reset.
- **Cancel.** Cancel stops waiting. An answer that arrives after Cancel, after a time-out or for an earlier
  photograph is never shown. The service may finish the work it started; it keeps nothing.
- **Try again.** "Try again" is offered for a connection failure, a time-out, a busy service (`overloaded`),
  `processing_timeout`, `request_timeout`, an internal error or an unreadable answer. Each panel keeps the
  request whose failure it shows and sends it again: the same photograph, question and language. A refused file
  or question is not offered again; the message says why.
- **Time-out.** A request still unanswered after 150 s ends as a time-out that can be tried again. That is beyond
  the service's own default bounds (30 s waiting for a slot, 30 s for the upload, 60 s of processing); a service
  configured with longer bounds needs a longer timer (review L4).
- **Offline.** The `online` and `offline` events show and hide a note in a live region. Requests are still
  allowed: one that fails becomes a connection error with "Try again".
- **A 4 MB phone photograph** (informative, not PA-T3.4a). The only photographs this check may use are
  `val` and `calib`, stored at most 1,280 pixels wide (1.46 MB at most). A 4,032 × 3,024 JPEG of 4,111,201 bytes
  was therefore made from a calibration photograph of the Great Sphinx (`img_c80c92a6e422b406`), upscaled with
  added noise, in the scratchpad outside the repository. Over loopback it was accepted and identified as
  `lm_great_sphinx`: `/v1/identify` took 0.19–0.21 s and `/v1/ask` 0.19–0.22 s (three and two requests). This
  is the development machine, not the reference hardware, and includes no network transfer.

## 8. The landmark result as a profile

**What it shows.**

- **Identity.** The stable landmark id is collapsed under "Technical details", isolated as Latin text, the
  same in every language. The name is the localized display name: registry English or Arabic, French and
  Spanish drafts from the names file.
- **What the service holds.** Reference photographs and text sources (counts from `/v1/landmarks`), and whether
  the labels were audited. For the Sphinx: 55, 5, and "not yet audited independently".
- **History.** No historical sentence is written by the page. The overview and every fact come from the cited
  sources, in English, labelled as English.
- **No invented facts.** No coordinates, hours, prices or opening conditions appear unless quoted from a
  source with its date.
- **Uncertainty.** The weak-match and site-level callouts stay. The score is shown under "How close is the
  match?" with its explanation.

**Next steps.** "What the sources say", "Ask a question" and "Identify another photograph". For an unknown
photograph, only the last one. Nothing is named outside the collapsed list of candidates, in any language
(tested in Node.js, and measured in the browser in four languages).

## 9. Four languages

- **Catalogs.** 24 new keys per catalog, version 1.2.0, 269 keys each. `check_catalogs` reports 0 issues
  (placeholders, plurals, markup, direction controls, Unicode form), and so does `eye-of-ra check-locales`.
- **Draft status.** French, Spanish and Arabic stay `draft`, made with an AI assistant and labelled as such on
  the page. No historical statement is in a catalog.
- **English text.** The research notice and the research statuses stay in English, word for word. Answers and
  passages stay English quotations, labelled.
- **Every new state is redrawn in the new language,** with no request: a stopped request, a time-out, the
  offline note and the profile. These are tested in Arabic and French.
- **No English leaks.** Apart from the labelled English quotations, the research notice and the identifiers
  under "Technical details", every text of the new interface comes from a catalog. The key-use test fails on a
  key used without a text, or a text no key uses.

## 10. Arabic right to left

- **Direction.** `lang="ar"` and `dir="rtl"` on the document; the layout mirrors through logical properties.
- **Isolation.** Mixed text stays isolated as in T1: English quotations marked `lang="en" dir="ltr"`, service
  values in `<bdi>`.
- **Digits.** Arabic-Indic digits in the counts, the score and the step links.
- **Typeface and spacing.** The Arabic typeface stack, with no letter spacing or capitals on Arabic text.
- **Measured** at 320, 375, 390, 430, 768 and 1280 pixels in the browser (§6), with the same result as the other
  languages.
- **Focus and tab order** follow the document, which reads from the right in Arabic: skip link, language, the
  three step links, camera, file chooser, Identify, Use another photograph, the result's actions, the
  technical details, question, Ask, examples.
- **Not done:** a fluent reader's review of the layout and wording (PA-T1.9, D-Q38).

## 11. Accessibility

**Implemented.**

- Semantic controls: buttons, labels for both file inputs, a labelled language list, a form with a labelled
  field.
- Headings in order: one `h1`, then `h2` per section, `h3` and `h4` within (tested).
- A visible 3-pixel focus ring; the focus is never left on a disabled or hidden control and is never taken from
  where the visitor moved it (tested; seen in the browser: Identify → Cancel → result heading; overview →
  Cancel → answer heading).
- Announcements: loading in `role="status"`, errors in `role="alert"`, results and answers in `aria-live`
  regions, the offline note in a live region.
- `aria-current="step"` on the step links.
- Alt text on the preview and on every reference photograph; decorative icons `aria-hidden`.
- `lang` on the document and on every quotation; reduced motion; 44-pixel targets; text contrast measured.

**Automated evidence.** The Node.js scenarios (§14), the stylesheet rules (test) and `layoutProbe()` in the
browser (§6).

**Not done, and not claimed:**

- a screen-reader pass with NVDA or VoiceOver in each language (PA-T3.3b, DELEGATED / PENDING);
- real phones (iOS Safari, Android Chrome) and other browsers (Firefox, Safari): NOT VERIFIED;
- a formal WCAG 2.2 AA conformance evaluation. Automated checks are not a certification.

## 12. Privacy and performance

**Privacy.**

- No `localStorage`, `sessionStorage`, cookie, IndexedDB, cache or service worker, beacon, WebSocket,
  notification, location or camera API. A test checks the script, and the security headers are unchanged.
- The language lives in the address.
- The photograph's file name stays on the device; the photograph is not stored.
- No analytics and no third-party request (§6).

**Size.** No asset was added: no font, no image, no library. Uncompressed bytes as served:

| Asset | Bytes |
|---|---|
| HTML | 16,691 |
| CSS | 27,237 |
| JS | 65,938 |
| English catalog | 19,605 |
| French catalog | 23,386 |
| Spanish catalog | 20,638 |
| Arabic catalog | 28,199 |
| Names file | 1,593 |

About 110 kB (HTML, stylesheet, script) precede the first interaction. A test keeps those three and the
English catalog under 160 kB.

**Throttled 4G.** NOT MEASURED: the available browser cannot throttle. An estimate, not a measurement, uses
Lighthouse's throttled 4G profile (150 ms round trip, 1.6 Mbit/s):

- connection about 0.15 s;
- HTML about 0.25 s;
- stylesheet and script together about 0.65 s;
- English catalog about 0.25 s;
- three small `/v1` reads about 0.3 s;
- total about 1.6 s to a ready page; about 1.9 s in Arabic, which loads a second catalog.

Compression and caching belong to the production infrastructure (T7, D-Q44).

**Memory and repeated uploads.**

- A new photograph cancels the request in flight and releases the previous preview address.
- The preview image is the browser's decoded copy of the chosen file; nothing else is kept.
- Requests that are interrupted, timed out or overtaken by a new photograph or a language change never draw.
  Tested: "new photograph during a request", "cancel", "time-out", and the T1 and T2 switching tests.

**Loopback.** `serve` is unchanged: loopback only, the same limits.

## 13. The T2 tooling issue and the checks CI runs

**The issue.** `evaluation-inputs --evaluation reports/product_t2_multilingual_eval_v2.json` printed
`consistent: False`. Its input fingerprint, source snapshot, encoder and slice all matched. The relation
compared rows that only a research evaluation records: per-variant policy metadata and a calibration time. A
product report records neither, so those rows were compared with nothing.

**The correction**, a small tooling change.

- A report with `cases` and `lexicon` records (each with a SHA-256) is a **tourism product evaluation**. It is
  related by what it records:
  - the evaluation-input fingerprint in its provenance;
  - its question cases and its lexicon, by hash;
  - the encoder and the slice.
- The relation is marked `"kind": "tourism product evaluation"`.
- A **research evaluation** is related exactly as before: the same five rows and no `kind`.
- No report was rewritten, and research acceptance is untouched.

**Result.**

| Command | Result |
|---|---|
| `evaluation-inputs --cases data/corpus/eval/multilingual-0.2.0.json --evaluation reports/product_t2_multilingual_eval_v2.json` | `consistent: True` |
| The same without `--cases` | `consistent: False`, and the reason is now the first row: the fingerprint was taken with another case file |
| `evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` | SAME |

**Tests.** `test_a_malformed_product_report_is_compared_never_trusted` and
`test_a_link_that_leads_out_of_the_repository_is_not_followed` (a symbolic link: skipped on this Windows
account, run by CI on Linux; a directory junction checked by hand here was refused as well) cover malformed
and escaping reports. `tests/unit/test_evaluation_inputs.py::test_a_product_evaluation_is_related_by_what_a_product_evaluation_records`
covers:

- matching inputs;
- another case file;
- an edited lexicon;
- a missing lexicon;
- a research report that keeps its rows.

**CI checks.**

| Check | Assessment | Done |
|---|---|---|
| Catalogs, localized names, question lexicon | Covered by tests, but invisible as a step; a dedicated command also helps the operator | New `eye-of-ra check-locales` (exit 1 on any issue) and a CI step |
| Dataset manifest | Committed data that no CI step validated by name | CI step `validate-manifest data/manifests/slice-0.2.0/manifest.jsonl` |
| Text corpus | As the manifest | CI step `check-corpus --questions data/corpus/eval/questions-0.1.0.json` |
| Package data | Already checked by `test_demo_ui.py` (page and catalogs in the package patterns); a wheel build in CI would download the build backend | No change |
| Product snapshot | Not an invariant: every source change makes a milestone snapshot DIFFERENT by design | Not a CI check; each milestone records its own (§14) |

All three new steps were run locally (§14). They run in CI only once the work is committed and pushed.

## 14. Tests, checks and coverage

Run on the final tree, which is recorded by its source snapshot. The commands are those of CI (`uv run`, as in
`.github/workflows/ci.yml`, including its three new steps), with `HF_HUB_OFFLINE=1`.

| Check | Result |
|---|---|
| Full suite with coverage (`pytest --cov`) | **1190 passed, 13 skipped; coverage 90.44 %** (T2 closeout: 1156 passed, 12 skipped, 90.41 %). The 13th skip is the new symbolic-link test, which this Windows account cannot run (CI on Linux runs it) |
| Where the 35 new tests are | 30 in `test_page_mobile.py` (phone behaviour, review regressions, static checks), 3 in `test_evaluation_inputs.py`, 2 in `test_locales.py` |
| Permitted real-model tests (`EYE_OF_RA_RUN_MODEL_TESTS=1`, cached weights, offline) | **38 passed**, on the final closeout tree as before it (the five model modules in full: real encoder, real pipeline, the real demonstration, the Gate 3 command, settings) |
| ruff, `ruff format --check` | clean; 243 files formatted |
| mypy strict | no issues in 207 source files |
| Import contracts (`lint-imports`) | 4 kept, 0 broken |
| `openapi --check` | CURRENT (9 paths; contract 1.2.0, unchanged) |
| `check-locales` | OK: four catalogs 1.2.0 with 269 messages, names 1.0.0, lexicon 0.3.0 |
| Node.js page tests | run inside pytest: `test_page_mobile.py` 30, `test_demo_page_script.py` 15, `test_page_locales.py` 22, `test_page_questions.py` 10; none skipped (Node v24.19.0) |
| `uv lock --check --offline`; `pip-audit` | 108 packages, consistent; no known vulnerabilities |
| `validate-registry`; `validate-manifest`; `check-corpus --questions` | OK; OK (the known `MAN-MIXED-VERSIONS` warning); OK |
| `gate3-report --check`; `--check-manifest` | CURRENT (`e5d25488958e`); CURRENT (10 files) |
| `answer-audit-package --check` | CURRENT (`6f3f3976bda8`); the audit stays DELEGATED / PENDING |
| `evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` | SAME (`0c9a774c…`) |
| `evaluation-inputs --cases …multilingual-0.2.0.json --evaluation …product_t2_multilingual_eval_v2.json` | consistent: True |
| T3 source snapshot `reports/product_t3_source_snapshot.json` | `9642e152…`, 220 files; `--check`: SAME. Regenerated at the closeout because two tests were added (an earlier, uncommitted record of the same file was `4100cd42…`; no historical snapshot was touched) |
| T2, T1 and M12 snapshots | DIFFERENT by design: T2 v2 in 15 files (exactly the T3 source and test changes), T2 v1 in 20, T1 in 35, M12 in 40; none overwritten |

**Coverage of the new code.**

- `cli_provenance.py`: 95.5 %.
- `cli_multilingual.py`: 74.4 %. `check-locales` is covered; the uncovered lines are the model-backed
  `evaluate-multilingual` run, as in T2.
- The page script is not measured by Python coverage: it runs in Node.js, through the scenarios above.

## 15. Independent review

**First review.** A fresh reviewer that had not written the code worked read-only on the repository, with
experiments outside it:

- its own harness scenarios;
- a 120-sequence random fuzz of the request lifecycle;
- the page in Chromium against a stub server;
- the provenance command compared with HEAD.

It found 2 Medium and 10 Low findings, and 1 earlier defect outside the diff. All are fixed, each with a
regression test:

| # | Finding | Fix |
|---|---|---|
| M1 | The answer's Try again did nothing after another identification (it looked for the last request, which was the identification) | Each panel keeps the request whose failure it shows and sends that one again |
| M2 | A focus on an element the answer redrew was lost (measured before drawing) | The focus is measured after drawing, and a removed or hidden element counts as lost; a focus on what a request will hide or empty moves to Cancel when it starts |
| L1 | "Stopped" stayed in the result panel after a later failed question | Placeholders are redrawn when a request begins |
| L2 | `aria-busy` stayed true when a request was abandoned for a new photograph or a reset | Cancelling a request ends its loading state |
| L3 | A stopped, failed or timed-out question left cards labelled with the citations of the answer before | A question redraws the evidence without passages or citation labels when it starts |
| L4 | The 120 s client timer equalled the service's default worst case (30 + 30 + 60 s) | 150 s; the limit for longer configured bounds is documented |
| L5 | With no catalog, the camera input stayed open | Closed as well |
| L6 | A site-level match listed a landmark identifier (latent: the service does not send site-level matches today) | Only the site identifier |
| L7 | The two file inputs were never emptied, so choosing the same photograph again could be missed | Both are emptied after every choice |
| L8 | In Arabic, a middle dot beside Arabic-Indic digits reads as zero (٠): in the new step labels and in two T1 texts (photograph caption, coverage line) | A full stop in the step labels and the Arabic comma in the two texts; a test checks every Arabic text |
| L9 | `evaluation-inputs --evaluation` crashed on some malformed product reports and read any absolute path a report named | Malformed fields are compared, never trusted; only files inside the repository are read (resolved path, so links that leave it are not followed) |
| L10 | The harness ignored aborts, fired clicks on disabled or hidden controls and kept the focus on removed elements | All three now behave as in a browser (and a no-fix-up mode tests browsers that keep such a focus) |
| Earlier | An unknown photograph's possible site named landmarks outside the collapsed candidate list (against PA-T1.5; latent with dataset 0.2.0, D-Q24) | The hint now sits inside the collapsed block |

**Areas it found nothing material in:**

- the layout at 320 pixels in four languages, every section open, with a 150-character file name;
- Arabic direction and mirroring;
- injection and storage;
- unknown photographs;
- the request lifecycle: Cancel against a late answer, a time-out against an answer, a new photograph
  during a request, a double submission. The fuzz broke no invariant.

**Targeted post-fix review.** A second fresh reviewer verified each fix. M1 and L1 to L10 were verified and
the site hint verified; M2 was partly fixed. It found 7 Low findings, 3 of them earlier defects:

| # | Finding | Fix |
|---|---|---|
| 1 | M2 only partly fixed: a focus on a reference photograph was lost when a question started | The reference photographs count as emptied by a question |
| 2 | Earlier: identifying again left the previous answer, whose citation buttons pointed at evidence no longer shown | Identifying again starts the result over: the previous answer, its citations and any failure of it go |
| 3 | Earlier: after an answer the page could not display, a change of language no longer redrew the result already shown | That result stays, as Milestone 10 meant, and stays in the page's state, so it is redrawn; the failed answer's evidence goes |
| 4 | A possible site without candidates was titled "Closest candidates" over an empty list | Titled as a possible site, with no list |
| 5 | Earlier: a malformed research report still crashed the relation; a link inside the repository could lead out of it | Research reports compared without trusting their fields; resolved paths only |
| 6 | For a site-level match, a reference photograph's card still names the landmark (unconfirmed, synthetic edit) | Not changed: the service does not send site-level matches with this dataset; recorded for when it does |
| 7 | After a stopped question, a later identification kept "Stopped…"; a closed camera button still looked enabled | Covered by 2; a closed file input now looks closed |

**Two notes.**

- **Blocked clicks.** The stricter harness blocks clicks only on a disabled Identify button, in four existing
  scenarios that expect nothing to be sent. Those tests still check what their names say.
- **Focus during a question.** A visitor who moves the focus into the result during a question finds it on
  the answer afterwards. The question's answer redraws the result, so the element no longer exists.

**Regression efficacy.** Each review fix was undone, one at a time, in a disposable copy outside the
repository. The page and provenance test modules were then run against the copy.

- **19 mutations, 19 detected** (rerun on the final closeout tree):
  - M1, M2 (twice), L1 to L6, L8, L9 (twice) and the site hint;
  - post-fix findings 1 to 5;
  - L7, the file-input reset, whose test was added at the closeout (the harness now gives a chosen input
    its value, as a browser does).
- The copy passes 80 tests and skips 1 (the symbolic-link test) both before any mutation and after
  restoring.
- Two mutations were missed in the first round, and both were resolved:
  - the M2 check of a removed element, which the harness's focus fix-up made redundant: a no-fix-up
    scenario now covers it;
  - the old path guard, made redundant by the resolved-path check: the code now keeps the single check.

## 16. Research gates (unchanged)

- Gate 3 NOT PASSED;
- AC-1 partly met;
- AC-4 not met;
- AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING;
- Gate B OPEN;
- Gate 2's independent evaluation OPEN;
- AC-15 PENDING (D-Q35);
- AC-16 NOT MET (D-Q31);
- AC-18 NOT MET;
- NFR-3 NOT MET;
- container BLOCKED / NOT VERIFIED;
- upstream model provenance NOT VERIFIED;
- Gate 4 NOT PASSED.

Not changed: the encoder and its weights and revision, thresholds, calibration, the evaluation manifests, the
frozen data, the corpus, the preregistration, the ledger, and the research acceptance criteria.

No test or holdout image was read: the browser used a reduced calibration photograph and a synthetic picture,
and the timing used a photograph made from a calibration image. The English recognition pipeline is
unchanged. The M12, T1 and T2 snapshots are kept unchanged.

## 17. T2 product blockers still open

| T2 criterion | Status |
|---|---|
| Historical answers in the visitor's language | BLOCKED |
| Licensed or approved native-language evidence | MISSING |
| Native-speaker question sets | NOT MET |
| Recall@5 within tolerance | NOT MEASURED |
| Human audit of at least 50 answers per language | DELEGATED / PENDING |
| Linguistic quality approval | PENDING |
| Public multilingual release | NOT APPROVED |
| Checkpoint P1 | NOT PASSED |

## 18. T3 acceptance status

| ID | Status |
|---|---|
| PA-T3.1 Layout | MET in Chromium (§6); other browsers and real devices NOT VERIFIED |
| PA-T3.2 Touch targets | MET in Chromium (§6) |
| PA-T3.3a Text contrast | MET by automated measurement (§6); not a conformance claim |
| PA-T3.3b Screen-reader pass per language | DELEGATED / PENDING |
| PA-T3.4a 4 MB photograph within the AC-15 budget | PENDING (D-Q35); informative timing in §7 |
| PA-T3.4b First interaction within 3 s on throttled 4G | NOT MEASURED; estimate in §12 |

These are proposed targets until the owner confirms them at P1. **T3 is not complete**, and its product
criteria are not all met.

## 19. Git status

- **Repository before the closeout:** `HEAD` is `d84c9e9` on `main`; nothing staged; no tag.
- **Working tree:** 25 T3 entries:
  - 21 modified: the page (3 files), the four catalogs, `cli_multilingual.py`, `cli_provenance.py`,
    `ci.yml`, 4 test files and 7 documents;
  - 4 new: this report, the T3 snapshot, `test_page_mobile.py` and `layout_probe.js`.
- **Stray file:** the unrelated root file `tone 4 end-to-end vertical slice…` (4,916 bytes) is untouched.
- **Outside the repository:** screenshots, the scratch scripts and the 4 MB test photograph are in the
  session's scratchpad. The disposable copies of the reviews and the mutation runs are in the temporary
  folder. None of them is in git.

## 20. Git closeout

The owner authorized the T3 engineering Git closeout on 2026-11-17. It is not T3 product acceptance,
accessibility certification or authorization to release.

**The commit.**

- Parent `d84c9e9` (= `origin/main` before the push).
- Message `feat: build mobile-first multilingual tourist experience`.
- Staged by explicit path: the 25 entries of §19; the stray root file left out.
- Pushed normally to `origin/main`: no amend, no force-push, no tag.
- `source-snapshot --check reports/product_t3_source_snapshot.json` is run on the commit.

The commit hash and the CI run are reported in the closeout, because this file is part of the commit.

**The owner's decision D-042 (closeout):** accepted with restrictions for development. The lightweight,
mobile-first HTML, CSS and JavaScript architecture may be committed and extended in later tourism milestones.
It does not mean that:

- WCAG 2.2 AA is formally certified;
- screen-reader testing is complete;
- compatibility with physical devices is validated;
- the 4 MB photograph target is passed;
- the throttled-4G target is passed;
- the application is ready for public release.

Checkpoint P1 is not passed.

**State at the commit:**

- every check of §14 is green on the final tree;
- the findings of both reviews are fixed, apart from post-fix finding 6, which is recorded;
- each fix is detected by a test when undone;
- the API contract, the service and every research asset are unchanged.

**What does not follow:**

- T3's product criteria are not all met (§18): the screen-reader pass, real devices and the speed targets are
  open.
- T2's blockers are unchanged (§17).
- The page is not approved for public release; D-040, D-041 and D-042 restrict it to development.
- T4 has not started.
