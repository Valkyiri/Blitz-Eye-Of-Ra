# Blitz: Eye of Ra — Product Status

**Updated:** 2026-11-17. This file tracks the tourism product, T1 to T8 ([PRODUCT_SPEC.md](PRODUCT_SPEC.md), D-040).
Research milestones and gates are tracked in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md). The two are
separate: no product result changes a research status, and no research result passes a product checkpoint.

**Owner decision D-042 (2026-11-17):** accepted with restrictions for development. The lightweight, mobile-first HTML, CSS and JavaScript architecture may be committed and extended in later tourism milestones. This does not mean that WCAG 2.2 AA is not formally certified, the screen-reader testing is not complete, compatibility with physical devices is not validated, the 4 MB photograph target and the throttled-4G target are not passed, and the application is not ready for public release. Checkpoint P1 is not passed.

**Owner decision D-040 (2026-11-14):** approved only for restricted local development of the T1 multilingual foundation. English remains the baseline. French, Spanish and Arabic texts and landmark names may be committed and shown in the local development demonstration only as clearly identified unreviewed drafts; they are **not approved for public tourism release**. Native-language validation and historical-content approval are not complete. D-Q38 to D-Q45 remain open. No language model may be downloaded or used and no multilingual historical answer may be published under this decision. T1 is an engineering localization foundation, not a production-ready tourism product.

## 1. Research statuses carried into the product (unchanged)

| Research item | Status |
|---|---|
| Gate 3 (research validation) | NOT PASSED |
| AC-1 (recognition accuracy) | partly met |
| AC-4 (unknown-landmark detection) | not met |
| AC-10, AC-11, AC-12 and AC-14 (human audits) | DELEGATED / PENDING |
| Gate B (dataset label audit and photographer spread) | OPEN |
| Gate 2's independent evaluation (text retrieval) | OPEN |
| AC-15 (latency on reference hardware) | PENDING (D-Q35) |
| AC-16 (clean-clone reproduction of the Milestone 9 report) | NOT MET (D-Q31) |
| AC-18 | NOT MET |
| NFR-3 | NOT MET |
| Container | BLOCKED / NOT VERIFIED (D-Q37) |
| Upstream model provenance | NOT VERIFIED (D-Q36) |
| Gate 4 | NOT PASSED |

## 2. Product milestones

| Milestone | Status | Evidence |
|---|---|---|
| T1 Multilingual foundation, four-language interface, Arabic right-to-left | **Engineering closeout authorized by the owner (2026-11-14): committed on `455145d` as `feat: add four-language tourism UI and Arabic RTL foundation` and pushed; independently reviewed (2 High, 5 Medium, 5 Low findings, all fixed with tests). Restricted local development only (D-040); not a production-ready tourism product.** Human review of the French, Spanish and Arabic texts DELEGATED / PENDING (PA-T1.9) | [reports/product_t1_multilingual_foundation.md](reports/product_t1_multilingual_foundation.md) |
| T2 Localized knowledge and multilingual grounded answers | **Foundation implemented, tested and reviewed twice (a first review and a focused post-fix review by a fresh reviewer; lexicon 0.3.0); committed on `6cd8fad` in the owner-authorized T2 Git closeout (`feat: add evidence-grounded multilingual question interpretation`). T2 is NOT COMPLETE and its product checkpoint is NOT PASSED:** answers in the visitor's language are blocked (no licensed French, Spanish or Arabic source; D-Q39, D-Q41), the native-speaker question sets and the human answer audit are not done. Built: questions of a closed list of types in French, Spanish and Arabic, answered with the cited English evidence (D-041, accepted by the owner with restrictions: a restricted development architecture for local development, not the final multilingual tourism-answering architecture, not evidence of full natural-language understanding, and no authorization to release unreviewed historical translations; public multilingual release NOT APPROVED); its commit `d84c9e9` passed GitHub Actions run #17 (2026-11-14, https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/43633948491: every step successful, 1157 passed, 11 skipped, coverage 90.43 %) | [reports/product_t2_multilingual_qa.md](reports/product_t2_multilingual_qa.md) |
| T3 Mobile experience | **Implemented, tested (Node.js scenarios) and measured in a browser (Chromium, the in-app browser, with touch emulation), independently reviewed, committed on `d84c9e9` in the owner-authorized T3 Git closeout (`feat: build mobile-first multilingual tourist experience`). T3 is NOT COMPLETE:** the screen-reader pass per language is DELEGATED / PENDING, the speed targets are PENDING (reference hardware, D-Q35) and NOT MEASURED (throttled 4G), and real devices and other browsers are NOT VERIFIED. Built: phone-first layout, camera through the file input, cancel, try again and time-out, offline note, focus that follows the request, the result as a landmark profile (D-042, accepted by the owner with restrictions for development only) | [reports/product_t3_mobile_experience.md](reports/product_t3_mobile_experience.md) |
| T4 Maps and itineraries | NOT STARTED (needs D-Q43) | — |
| T5 Business accounts and portal | NOT STARTED (needs D-Q42, D-Q34) | — |
| T6 Distribution and privacy-safe analytics | NOT STARTED (needs D-Q45) | — |
| T7 Secure production infrastructure | NOT STARTED (needs D-Q44, D-Q7, D-Q37, D-Q36) | — |
| T8 Pilot and release | NOT STARTED | — |

## 3. Product checkpoints

| Checkpoint | After | Status |
|---|---|---|
| P1 | T2 | NOT PASSED: T2's engineering foundation is committed; its product criteria are open (T2 report §12) |
| P2 | T4 | NOT REACHED |
| P3 | T6 | NOT REACHED |
| P4 (release) | T8 | NOT REACHED |

## 4. T1 acceptance criteria

The test counts and outputs are in the T1 report. Statuses:

| ID | Criterion | Status |
|---|---|---|
| PA-T1.1 | Four complete catalogs | MET: `check_catalogs` reports 0 issues over 221 keys in each of en, fr, es and ar |
| PA-T1.2 | Every word from a catalog; English unchanged | MET after the review fixes: the texts shown before the service answers and every rule-check result are now translated (findings H1, H2), with tests; the key-use, enumeration and English-text tests pass; the Milestone 10 page tests pass, with the catalog request added to the expected requests |
| PA-T1.3 | Arabic right-to-left | MET by tests and the browser check in the T1 report; a fluent reader has not reviewed the layout (PA-T1.9) |
| PA-T1.4 | The language changes no decision | MET in the page tests for en, fr, es and ar |
| PA-T1.5 | An unknown photograph is never named | MET in the page tests for en, fr, es and ar |
| PA-T1.6 | Errors in every language | MET: every API error code has a sentence in every catalog; an unknown code has a fallback |
| PA-T1.7 | Honest translations | MET: draft notice, English-answer notice and English status note on the page; the research notice stays in English word for word with its draft translation beside it (finding M4); no historical statement in a catalog |
| PA-T1.8 | Engineering checks | MET on the final working tree (T1 report); the GitHub Actions run of the T1 commit is verified after the push and reported in the closeout, outside this commit |
| PA-T1.9 | Human review of fr, es and ar texts and names | DELEGATED / PENDING (D-Q38, D-Q39, D-Q40) |

## 4a. T2 acceptance criteria (PRODUCT_SPEC.md §3, T2)

| Criterion | Status |
|---|---|
| Answers quote sources in the visitor's language where a licensed source exists | **BLOCKED**: no licensed French, Spanish or Arabic source exists; adding one needs the owner's collection go-ahead (D-018, D-Q21) and D-Q41. Answers are English quotations, marked as English |
| Questions in French, Spanish and Arabic | **PARTLY MET**: a closed list of question types is understood per language (D-041); every other question is refused with a localized explanation, never answered as a different question |
| Question sets of at least 60 per language, written or reviewed by a fluent speaker who did not build the system | **NOT MET**: the cases per language are development fixtures written by the agent that built the interpreter (`data/corpus/eval/multilingual-0.2.0.json`; 127 to 135 cases per language, of which the probes of the focused post-fix review are 22 to 31) |
| Retrieval Recall@5 per language within 0.10 of English on paired questions, with group bootstrap | **NOT MEASURED as specified** (no gold passages for the multilingual cases). Proxy on the development fixtures: retrieval is that of the English form by construction; cited evidence equals the natural English question's in 70 of 72 paired questions per language |
| 0 unsupported answers; citation validity on 100 % of statements; every statement labelled with its source language | **MET by rule checks on development data**: 0 citation problems, 0 statements that are not English quotations; statements and passages are marked English. No gold comparison exists for the new cases |
| 0 unknown photographs named in any language | **MET on development photographs**: 310 photographs of `val` and `calib` not identified per language, 0 answered, 0 named |
| Human audit of at least 50 answers per language | **DELEGATED / PENDING** |
| Linguistic quality approval of the question phrasings, catalogs and landmark names | **PENDING**: every language is `draft`; no reviewer is appointed (D-Q40) |
| Public multilingual release | **NOT APPROVED** (D-040, D-041: restricted local development only) |

## 4b. T3 acceptance criteria (PRODUCT_SPEC.md §3, T3; proposed targets, confirmed by the owner at P1)

Measured with `tests/js/layout_probe.js` in Chromium (the in-app browser, touch emulated) on a loopback
service: the opening, an identified landmark with its answer and evidence, an unknown photograph and the
offline note, in en, fr, es and ar. Details and numbers: the T3 report.

| ID | Criterion | Status |
|---|---|---|
| PA-T3.1 | No horizontal scrolling and no clipped control at 320, 375 and 430 CSS pixels, four languages, both directions | **MET in Chromium**: overflow 0 and no clipped control at 320, 375, 390, 430, 768 and 1280 px in every language and state measured. Safari, Firefox and real devices NOT VERIFIED |
| PA-T3.2 | Tap targets at least 44 × 44 CSS pixels | **MET in Chromium**: no visible control under 44 × 44 px (up to 50 controls per state); stylesheet rules checked by a test |
| PA-T3.3a | WCAG 2.2 AA text contrast | **MET by automated measurement** (every visible text element against the worst stop of its background); not a conformance claim |
| PA-T3.3b | A recorded screen-reader pass (NVDA or VoiceOver) per language | **DELEGATED / PENDING** |
| PA-T3.4a | A 4 MB phone photograph accepted and processed within the AC-15 budget on the reference hardware | **PENDING** (no reference hardware, D-Q35). Informative only: a 4.1 MB, 12-megapixel JPEG made from a calibration photograph was identified in about 0.2 s over loopback on the development machine |
| PA-T3.4b | First interaction within 3 s on a throttled 4G profile | **NOT MEASURED** (the available browser has no network throttling); about 110 kB precede the first interaction, uncompressed; an estimate is in the T3 report |

## 5. Delegated product validation

| Item | Who | Status |
|---|---|---|
| French catalog and names (`fr.json`, `landmarks.json`) | A fluent French reviewer (D-Q40) | DELEGATED / PENDING |
| Spanish catalog and names (`es.json`, `landmarks.json`) | A fluent Spanish reviewer (D-Q40) | DELEGATED / PENDING |
| Arabic catalog, terminology and layout (`ar.json`) | A fluent Arabic reviewer, with the glossary of D-Q38 | DELEGATED / PENDING |
| Screen-reader pass in each language (PA-T3.3b) | An accessibility reviewer (NVDA or VoiceOver) | DELEGATED / PENDING |
| The page on real phones: camera capture, layout and touch in iOS Safari and Android Chrome | A tester with the devices | DELEGATED / PENDING |
| Question phrasings in French, Spanish and Arabic (`data/multilingual/question_lexicon.json`, draft) | A fluent reviewer per language (D-Q38, D-Q40) | DELEGATED / PENDING |
| Native-speaker question sets of at least 60 questions per language, and an audit of at least 50 answers per language | Fluent speakers who did not build the system (PRODUCT_SPEC.md T2) | DELEGATED / PENDING |

No agent has produced, simulated or prefilled any of these judgements. Every translation stays marked `draft`
until a named reviewer has approved it.
