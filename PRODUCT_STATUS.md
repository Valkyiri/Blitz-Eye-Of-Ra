# Blitz: Eye of Ra — Product Status

**Updated:** 2026-11-18. This file tracks the tourism product, T1 to T8 ([PRODUCT_SPEC.md](PRODUCT_SPEC.md), D-040).
Research milestones and gates are tracked in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md). The two are
separate: no product result changes a research status, and no research result passes a product checkpoint.

**T6 (2026-11-18, final review and closeout the same day): committed on `e28938a` in the owner-authorized restricted T6 engineering closeout (`feat: add synthetic QR guest guides and privacy-safe analytics`); the GitHub Actions run of that commit is verified after the push and reported outside the commit; not deployed.** Guest guides (a T5 branded link approved by an administrator for a loopback-only preview), QR codes of the guide's local address, a separate guest page with opt-in counting, and per-organisation figures of ended days, none below 10 (D-045, **Proposed**; contract 1.5.0, additions only). Synthetic and offline only: nothing is published, no public link or QR code exists, and every figure is synthetic or of the local preview. D-Q45, D-Q42, D-Q34, D-Q43 and D-Q44 stay **OPEN**; **T6 is NOT PASSED** (§4e). Report: [reports/product_t6_guest_guides_analytics.md](reports/product_t6_guest_guides_analytics.md); final privacy and security review: [reports/product_t6_final_review.md](reports/product_t6_final_review.md) (the small-count inference limit reproduced, not fixable narrowly: public use BLOCKED; a cross-organisation limit, retention while the service runs, an event's day at midnight, the Host guard, the regular deletion's error handling and a touch target fixed with tests).

**T5 (2026-11-17, closeout 2026-11-18): committed on `4f1f4d1` in the owner-authorized restricted T5 engineering closeout (`feat: add tenant-isolated synthetic partner portal`; its commit `e28938a` passed GitHub Actions run #20 (2026-11-18, https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/44199976715: every step successful, 1634 passed, 12 skipped, coverage 91.02 %)). This is a restricted engineering completion, not product acceptance.** D-044 (organisations, members and roles in a tenant-isolated store with a development identity only) is **Proposed**, owner acceptance PENDING. It is synthetic and offline engineering only: no real business, person or credential, no production authentication, no deployment. D-Q42 and D-Q34 stay **OPEN**; T5 is **NOT PASSED** (§4d). A final tenant-isolation security review (2026-11-17, [reports/product_t5_final_security_review.md](reports/product_t5_final_security_review.md)) found two High defects in the partner page's session handling. They and the other findings were fixed with regression tests, and the fixes were reviewed again.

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
| T3 Mobile experience | **Implemented, tested (Node.js scenarios) and measured in a browser (Chromium, the in-app browser, with touch emulation), independently reviewed, committed on `d84c9e9` in the owner-authorized T3 Git closeout (`feat: build mobile-first multilingual tourist experience`). T3 is NOT COMPLETE:** the screen-reader pass per language is DELEGATED / PENDING, the speed targets are PENDING (reference hardware, D-Q35) and NOT MEASURED (throttled 4G), and real devices and other browsers are NOT VERIFIED. Built: phone-first layout, camera through the file input, cancel, try again and time-out, offline note, focus that follows the request, the result as a landmark profile (D-042, accepted by the owner with restrictions for development only); its commit `6a1fdac` passed GitHub Actions run #18 (2026-11-17, https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/44076943031: all 16 steps successful, 1192 passed, 11 skipped, coverage 90.45 %) | [reports/product_t3_mobile_experience.md](reports/product_t3_mobile_experience.md) |
| T4 Maps and itineraries | **Restricted foundation implemented, tested (Node.js scenarios, the committed corpus over HTTP, the composed service), measured in a browser (Chromium) and reviewed four times (two independent reviews, a fresh post-fix review, and a fresh final review before the commit); committed on `6a1fdac` in the owner-authorized restricted T4 engineering closeout (`feat: add offline landmark discovery and itinerary planning`). T4 is NOT COMPLETE:** no map (D-Q43 OPEN), each location has one source and is not cross-checked (PA-T4.1 BLOCKED), no dated visiting facts per stop (PA-T4.2 NOT MET, D-Q27), no curated itineraries. Built: landmark discovery (search with disambiguation, region and kind filters, regions from north to south), locations read from the cited Wikidata statements of the corpus with their provenance (contract 1.3.0), an in-memory itinerary labelled as a planned sequence, not navigation (D-043, **Proposed**, owner acceptance PENDING; page limit 176 KiB provisional, performance acceptance PENDING); its commit `4f1f4d1` passed GitHub Actions run #19 (2026-11-17, https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/44106511823: all 16 steps successful, 1278 passed, 12 skipped, coverage 90.57 %) | [reports/product_t4_discovery_itinerary.md](reports/product_t4_discovery_itinerary.md) |
| T5 Business accounts and portal | **Synthetic development foundation committed on `4f1f4d1` in the owner-authorized restricted T5 engineering closeout (`feat: add tenant-isolated synthetic partner portal`; its commit `e28938a` passed GitHub Actions run #20 (2026-11-18, https://github.com/Valkyiri/Blitz-Eye-Of-Ra/actions/runs/44199976715: every step successful, 1634 passed, 12 skipped, coverage 91.02 %)); a restricted engineering completion, not product acceptance; tested, checked in a browser (Chromium), independently security-reviewed, fixed and reviewed again by a fresh reviewer, then given a final tenant-isolation security review (two High page defects found and fixed with tests; [final review](reports/product_t5_final_security_review.md)). T5 is NOT PASSED:** authentication follows no reviewed production design (a development identity minted on the command line; D-Q42 and D-Q34 OPEN), and no real organisation, onboarding, invitation, external identity or deployment exists. Built: organisations, members and roles (admin, editor, viewer; a platform operator without access to content) in a tenant-isolated SQLite store, enrolment by the platform only, an organisation profile, curated itineraries and branded links (drafts; nothing public before T6), a tenant-scoped append-only audit log, per-user limits, and a separate partner page in four languages (contract 1.4.0, additions only; D-044, **Proposed**) | [reports/product_t5_business_portal.md](reports/product_t5_business_portal.md) |
| T6 Distribution and privacy-safe analytics | **Restricted synthetic foundation committed on `e28938a` in the owner-authorized restricted T6 engineering closeout (not deployed); tested (Node.js scenarios, the composed service, a QR reader written apart from the encoder), checked in a browser (Chromium), reviewed by two independent reviewers and a fresh post-fix reviewer, then by a final privacy and security review (four fresh reviewers; every defect fixed with a test). T6 is NOT PASSED:** the retention limit waits for D-Q45's legal review (PA-T6.4 BLOCKED for its value), the privacy notice is an unreviewed draft (PA-T6.5 NOT MET), the embeddable view is not built and public links and QR codes are blocked (hosting, publication policy). Built: guides approved for a loopback-only preview (D-045, **Proposed**), QR codes of their local address, a guest page that asks before counting, figures of ended days with none below 10 and a provisional 90-day retention; suppression alone does not resist a member who sends events (D-045 item 9, for D-Q45; reproduced exactly in the final review) | [reports/product_t6_guest_guides_analytics.md](reports/product_t6_guest_guides_analytics.md), [reports/product_t6_final_review.md](reports/product_t6_final_review.md) |
| T7 Secure production infrastructure | NOT STARTED (needs D-Q44, D-Q7, D-Q37, D-Q36) | — |
| T8 Pilot and release | NOT STARTED | — |

## 3. Product checkpoints

| Checkpoint | After | Status |
|---|---|---|
| P1 | T2 | NOT PASSED: T2's engineering foundation is committed; its product criteria are open (T2 report §12) |
| P2 | T4 | NOT PASSED: T4's restricted foundation is built and committed, but there is no map (D-Q43), PA-T4.1 is blocked and PA-T4.2 is not met (§4c); P1 is not passed either |
| P3 | T6 | NOT REACHED: T5 and T6 are not passed (§4d, §4e); P1 and P2 are not passed either |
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

## 4c. T4 acceptance criteria (PRODUCT_SPEC.md §3, T4; proposed targets, confirmed by the owner at P2)

Evidence: reports/product_t4_discovery_itinerary.md. Design: D-043, the recommended restricted development architecture (Proposed; formal owner acceptance PENDING); D-Q43 OPEN. No interactive map, route accuracy, travel time, opening hours, ticket price or curated itinerary is claimed.

| ID | Criterion | Status |
|---|---|---|
| PA-T4.1 | Coordinates from a cited source, within 100 m of a second, independent source | **BLOCKED**: the second independent coordinate source is missing; one cited source per landmark (Wikidata, CC0, revision pinned, in the committed corpus); no second source is approved or in the repository. Every location is served as `single_source` and shown as approximate |
| PA-T4.2 | Every stop's facts cited and dated | **NOT MET**: the required cited and dated stop information is incomplete; a stop's location is cited and dated, no visiting facts are shown, and every stop says hours, prices and access are not verified (D-Q27) |
| PA-T4.3 | Works fully when location is refused | **MET within the implemented offline scope**: the device's location is never asked for and nothing needs it |
| PA-T4.4 | No third-party request before consent (browser network log) | **MET in the tested browser configuration** (Chromium, loopback service): no third-party request at all |
| PA-T4.5 | The map in four languages and right to left | **NOT APPLICABLE** to the current no-map implementation; the map requirement remains outstanding (D-Q43). Discovery and the itinerary were measured in four languages and right to left |
| — | Curated itineraries | **NOT BUILT**: the itinerary is the visitor's own list |
| — | Page weight before the first interaction | 174,361 bytes (T3: 132,559; about +31.5 %; 173,587 before the final review's fixes), uncompressed, the four files loaded first. Regression limit raised from 160 KiB to 176 KiB as a **provisional engineering threshold for the T4 candidate**, not an approved budget; **performance acceptance PENDING**; PA-T3.4b stays NOT MEASURED (D-043 item 9) |

## 4d. T5 acceptance criteria (PRODUCT_SPEC.md §3, T5; proposed targets, confirmed by the owner at P2)

Evidence: reports/product_t5_business_portal.md. Design: D-044 (Proposed; owner acceptance PENDING). D-Q42 and D-Q34 OPEN. Everything was measured on synthetic organisations and users in a development store on this machine; nothing was deployed.

| ID | Criterion | Status |
|---|---|---|
| PA-T5.1 | No cross-tenant read or write on any endpoint, tested per endpoint and role | **MET on synthetic data, development store**: each of the 15 tenant operations by 8 actors (A's administrator, editor and viewer; B's three; an outsider; the operator) gives the role's answer to A's members and the same 404 to everyone else, with B's audit unchanged; the operator routes, forged and foreign identifiers, grants modified in the store, raw SQL and concurrency are attacked too. Not verified on any production database or deployment |
| PA-T5.2 | Authentication follows a reviewed design | **NOT MET**: only a development identity exists (HMAC tokens from the command line, no real credential). It was reviewed for what it is, a development device; it is not production authentication. Needs D-Q42 and D-Q34 (production requirements: D-044 item 12) |
| PA-T5.3 | Every change to business content is in the audit log | **MET on synthetic data**: every change to a profile, a membership, an itinerary or a link (and each enrolment, organisation status and account status change) writes one record in the same transaction; refusals write none; values of business content are never copied |
| PA-T5.4 | Business content never reaches the evidence corpus or the answer layer (an architecture test) | **MET**: an import contract (checked by `lint-imports` and an architecture test) keeps the corpus, retrieval, evidence, answer and pipeline modules from importing any portal module; an HTTP test finds no business-written text in identification, answer or landmark responses |
| PA-T5.5 | An independent review finds no open high-severity issue | **MET for the development scope, with no open High issue after the final review.**<br>• Three earlier reviews found no Critical or High issue (T5 report §13).<br>• The final tenant-isolation review then found two **High** defects in the partner page's session handling: a second sign-in kept the previous user's organisation, and a late identity check replaced the current one. It also found three Medium and several Low issues. All were fixed with regression tests that fail on the earlier code.<br>• Fresh post-fix reviewers confirmed the High and Medium fixes. Their later findings were fixed with tests and checked again: one more Medium (a trigger under a `sqlite_` name escaped the schema check) and several Low. A final Chromium check found and fixed one more Low (an empty profile form after switching organisations). Only Low and Info findings remain open, among them N2, which is partly fixed ([final review](reports/product_t5_final_security_review.md) §14).<br>• That three earlier reviews missed two High defects is itself recorded.<br>• This is a code review, not a penetration test or a production security assessment |
| — | Scope: organisation profile, curated itineraries, branded links, audit log, per-client limits | **BUILT as development drafts**: itineraries and links are drafts that no public address serves (distribution is T6); limits are per user, in this process's memory, not at an edge (D-Q34) |

## 4e. T6 acceptance criteria (PRODUCT_SPEC.md §3, T6; proposed targets, confirmed by the owner at P2)

Evidence: reports/product_t6_guest_guides_analytics.md and the final review, reports/product_t6_final_review.md. Design: D-045 (Proposed; owner acceptance PENDING). D-Q45 OPEN. Everything was measured on synthetic organisations, guides and figures on this machine; nothing was published or deployed.

| ID | Criterion | Status |
|---|---|---|
| PA-T6.1 | Before consent, no analytics request | **MET within the tested local scope**: Node.js scenarios (before any choice, after declining, after stopping, without the page's texts) and the Chromium network log on a loopback service. Other browsers and devices NOT VERIFIED |
| PA-T6.2 | Never stored: photographs, question text, precise locations, device identifiers | **MET within the tested local scope** (synthetic data): the store keeps one number per guide, day, event, place and origin with its last kept day, nothing else; other fields are refused; no access log. Not verified on a deployment |
| PA-T6.3 | Counts below 10 suppressed in reports | **MET for the currently defined report outputs** (store, service, response model and page; each layer tested on its own and mutation-tested). **Limit, recorded:** a member who sends events to a guide recovers its hidden figures exactly (reproduced in the final review; D-045 item 9, for D-Q45): suppression is not a complete privacy guarantee, and public use stays BLOCKED |
| PA-T6.4 | Retention limited, enforced and tested | **PARTLY MET**: enforced per figure (at the start, every hour while the service runs, and when figures are counted or read; final review F3) and tested, with a provisional 90-day development value; the limit itself is **BLOCKED** on D-Q45's legal review |
| PA-T6.5 | Privacy notice in four languages, reviewed by a fluent reader | **NOT MET**: written in four languages as unreviewed drafts; fluent-reader review DELEGATED / PENDING (§5); legal review PENDING (D-Q45) |
| — | Scope: links, QR codes, embeddable view | Links and QR codes **BUILT for the local preview only**; public links and QR codes **BLOCKED** (hosting D-Q44, publication policy); the embeddable view **NOT BUILT, BLOCKED** |

## 5. Delegated product validation

| Item | Who | Status |
|---|---|---|
| French catalog and names (`fr.json`, `landmarks.json`) | A fluent French reviewer (D-Q40) | DELEGATED / PENDING |
| Spanish catalog and names (`es.json`, `landmarks.json`) | A fluent Spanish reviewer (D-Q40) | DELEGATED / PENDING |
| Arabic catalog, terminology and layout (`ar.json`) | A fluent Arabic reviewer, with the glossary of D-Q38 | DELEGATED / PENDING |
| Screen-reader pass in each language (PA-T3.3b), including the T4 discovery list and itinerary | An accessibility reviewer (NVDA or VoiceOver) | DELEGATED / PENDING |
| The page on real phones: camera capture, layout and touch in iOS Safari and Android Chrome | A tester with the devices | DELEGATED / PENDING |
| Question phrasings in French, Spanish and Arabic (`data/multilingual/question_lexicon.json`, draft) | A fluent reviewer per language (D-Q38, D-Q40) | DELEGATED / PENDING |
| Native-speaker question sets of at least 60 questions per language, and an audit of at least 50 answers per language | Fluent speakers who did not build the system (PRODUCT_SPEC.md T2) | DELEGATED / PENDING |
| French, Spanish and Arabic partner-portal catalogs (`static/locales/portal/`, draft) | A fluent reviewer per language (D-Q40) | DELEGATED / PENDING |
| The guest guide's privacy notice and texts in French, Spanish and Arabic (`static/locales/guide/`, draft), PA-T6.5 | A fluent reviewer per language (D-Q40) | DELEGATED / PENDING |
| The privacy notice, consent, retention and processor of guest figures (D-Q45) | Counsel, under the applicable law | NOT STARTED |
| A security assessment of a production identity and tenancy design (threat model, penetration test) | A qualified reviewer, once D-Q42 and D-Q34 are decided (T7) | NOT STARTED |

No agent has produced, simulated or prefilled any of these judgements. Every translation stays marked `draft`
until a named reviewer has approved it.
