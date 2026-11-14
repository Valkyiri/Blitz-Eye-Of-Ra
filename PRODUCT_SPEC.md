# Blitz: Eye of Ra — Tourism Product V1 Specification

**Status:** D-040 accepted with restrictions (owner, 2026-11-14): approved only for restricted local development of the T1 multilingual foundation; French, Spanish and Arabic are unreviewed drafts and are not approved for public tourism release. The roadmap after T1 remains a proposal. This document adds a product track, T1 to T8, beside the research
milestones M1 to M12 of [PROJECT_SPEC.md](PROJECT_SPEC.md). It replaces nothing in that document. Product
status is tracked in [PRODUCT_STATUS.md](PRODUCT_STATUS.md), the interface languages in
[LOCALIZATION.md](LOCALIZATION.md).

## 1. Purpose and relation to the research system

The research system recognises a supported Egyptian landmark in a photograph, abstains on anything else, and
answers questions by quoting cited sources. Its acceptance is recorded by research gates. These statuses are
carried unchanged into every product document and interface:

- Gate 3 NOT PASSED;
- AC-1 partly met;
- AC-4 not met;
- AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING;
- Gate B OPEN;
- Gate 2's independent evaluation OPEN.

The product track builds a tourist-facing service and a business offer on that system. Its rules:

1. **Separate gates.** A product checkpoint never passes a research gate, and a research gate never passes a
   product checkpoint. Each is tracked on its own (PRODUCT_STATUS.md for the product, IMPLEMENTATION_STATUS.md
   for research).
2. **Research assets are frozen for the product.** A product milestone does not change:
   - the encoder or its weights;
   - recognition thresholds, similarity scoring or calibration;
   - the frozen manifests, the test split or the holdout;
   - the evaluation ledger, the preregistration or a historical report.

   A product need that requires such a change becomes a research proposal with its own evaluation on `val` and
   `calib`.
3. **Claims follow research status.** The product does not claim validated unknown-landmark detection
   (AC-4 not met), human-reviewed answers (AC-10 to AC-14 pending) or validated answering in a language other
   than English (§5).
4. **Untrusted content stays text.** Text from the service, sources, businesses and visitors is never markup.
   Business content never enters the evidence corpus without the review of D-Q39.

## 2. Users and experiences

### 2.1 The tourist (target of v1)

1. Opens the service and finds it in their language: English, French, Spanish or Arabic, chosen from the
   address, the browser or a visible selector.
2. Takes or chooses a photograph. It is analysed in memory and not stored.
3. Sees one of three results. In every case the result says what kind of match it is and states its limits.
   - A named landmark, with its similarity score.
   - A site-level match.
   - "Unknown". An unknown photograph is never given a name.
4. Sees the evidence: reference photographs with license and attribution, and source passages.
5. Asks a question, or picks an example. The answer quotes the sources and cites each statement. It says when
   the sources do not answer, and that nobody has reviewed it.
6. Later milestones add:
   - the landmark on a map, and itineraries (T4);
   - a phone-first layout with camera capture (T3);
   - sharing and saving, only with consent (T6).

Until T2, answers and passages are English quotations. The page says so in the visitor's language, and the
example questions are sent in English.

### 2.2 The business (described in T1, built from T5)

**Who.** Tour operators, licensed guides, hotels and travel agencies that want to offer the recognition and
answer service to their guests.

**What they would do:**

- hold an organisation account with members and roles (T5);
- curate itineraries from the supported landmarks, using reviewed and dated facts only (T4, T5);
- distribute the service under their name through links, QR codes and an embeddable view (T6);
- see aggregate, privacy-safe usage figures (T6).

**What they never do:**

- change a recognition result, a score, an answer or a citation;
- add text to the evidence corpus without review;
- receive a visitor's photograph or question text.

Sponsored or business-written content is labelled as such and kept apart from cited sources.

**Not in T1:** authentication, dashboards, multi-tenancy, CRM integration and payments. The identity and
tenancy model is open (D-Q42).

## 3. Roadmap T1 to T8

Every acceptance criterion is measurable. The numeric targets after T1 are **proposals**: the owner confirms or
changes them at the checkpoint that precedes the milestone (§4). A criterion that needs a person is DELEGATED /
PENDING until that person has done it. It is never met by an agent's own reading.

### T1 — Multilingual foundation, four-language interface, Arabic right-to-left

**Scope:**

- one localization layer: typed locales, versioned catalogs, stable keys, fallback, and checks for placeholders,
  plurals, markup, direction controls and Unicode normal form;
- the demonstration page fully localized in en, fr, es and ar, with full right-to-left layout for Arabic;
- landmark names in French and Spanish, versioned and marked draft;
- error codes worded in every language;
- the product documents.

**Out of scope:** multilingual questions or answers, translation of any source or answer, business features.

| ID | Criterion | Measure |
|---|---|---|
| PA-T1.1 | Four complete catalogs | `check_catalogs` returns 0 issues for en, fr, es and ar (same keys, plural categories, placeholders; no markup, direction controls or non-NFC text) |
| PA-T1.2 | Every word of the page comes from a catalog; English unchanged | Every key the page uses exists and every key is used; the English catalog equals the page's own text; the Milestone 10 page tests pass with one change: the catalog request is now part of the expected requests |
| PA-T1.3 | Arabic is right-to-left | `lang="ar"` and `dir="rtl"`; no physical left or right in the stylesheet beyond one documented exception; service text marked `lang="en" dir="ltr"` or isolated; Arabic-Indic digits; checked by tests and in a browser |
| PA-T1.4 | The language changes no decision | In all four languages: the same request; the same landmark id, score, evidence ids, citation labels and answer sentences; no `/v1` request when the language changes |
| PA-T1.5 | An unknown photograph is never named | 0 landmark names, in any of the four languages, outside the collapsed list of candidates |
| PA-T1.6 | Errors in every language | A sentence for every error code of the API in every catalog, and a fallback for an unknown code |
| PA-T1.7 | Translations are honest | Draft translations say so on the page. No historical statement is in a catalog. Answers are labelled as English quotations. The research notice and the recorded statuses stay in English, word for word |
| PA-T1.8 | Engineering checks | ruff, mypy, import contracts, full test suite with coverage, OpenAPI `--check` (contract unchanged), pip-audit |
| PA-T1.9 | Human review of the fr, es and ar texts and names | DELEGATED / PENDING: a fluent reviewer per language (D-Q39, D-Q40) |

### T2 — Localized knowledge and multilingual grounded answers

**Scope:**

- questions in French, Spanish and Arabic;
- answers that quote sources in the visitor's language where a licensed, provenanced source exists, and an
  English quotation otherwise, with its language stated;
- the retrieval method is chosen by D-Q41.

No machine-translated historical statement is shown as source text. A translation, if allowed at all, is
labelled as a translation, never cited as a source, and reviewed under D-Q39. Retrieval scoring changes only
with an evaluation on development data.

**Proposed criteria:**

- **Question sets.** Per language, a set of at least 60 questions over the supported landmarks, written or
  reviewed by a fluent speaker who did not build the system.
- **Retrieval.** Recall@5 per language within 0.10 of English on paired questions, with the group bootstrap
  interval reported.
- **Answers.**
  - 0 unsupported answers;
  - rule-checked citation validity on 100 % of statements;
  - every statement labelled with its source language.
- **Unknown photographs.** 0 named in any language.
- **Human audit.** A sample of at least 50 answers per language, with agreement measured: DELEGATED until done.

**Checkpoint P1** follows T2.

### T3 — Mobile experience

**Scope:**

- a phone-first layout;
- camera capture through the file input;
- touch and screen-reader use;
- slow networks.

**Proposed criteria:**

- **Layout.** No horizontal scrolling and no clipped control at widths of 320, 375 and 430 CSS pixels in all
  four languages, both directions; measured in a browser.
- **Controls.** Tap targets at least 44 × 44 CSS pixels.
- **Accessibility.** WCAG 2.2 AA text contrast. A recorded screen-reader pass (NVDA or VoiceOver) per language.
- **Speed.**
  - A 4 MB phone photograph is accepted and processed within the AC-15 budget on the reference hardware
    (D-Q35).
  - The first interaction is possible within 3 s on a throttled 4G profile.

### T4 — Maps and itineraries

**Scope:**

- a map of the supported landmarks and of the identified one;
- curated itineraries;
- visiting information that is dated and sourced (D-Q27).

**Constraints:**

- The map provider is chosen by D-Q43.
- The device location is never read without opt-in, and never sent to a third party without consent.

**Proposed criteria:**

- **Coordinates.** Each landmark has coordinates from a cited source, within 100 m of a second, independent
  source.
- **Itineraries.** Every stop's facts are cited and dated.
- **Without location.** The product works fully when location is refused.
- **Consent.** No third-party request is made before consent, checked from the browser's network log.
- **Languages.** The map works in the four languages and in right-to-left.

**Checkpoint P2** follows T4.

### T5 — Business accounts and portal

**Scope:**

- organisation identity, members and roles (D-Q42);
- authentication and per-client limits (D-Q34);
- a portal for the organisation profile, branded links and curated itineraries;
- an audit log.

**Not in scope** unless the owner decides otherwise: CRM integration and payments.

**Proposed criteria:**

- **Tenant isolation.** No cross-tenant read or write on any endpoint, tested per endpoint and role.
- **Authentication.** It follows a reviewed design.
- **Audit.** Every change to business content is in the audit log.
- **Corpus.** Business content can never reach the evidence corpus or the answer layer (an architecture test).
- **Security review.** An independent review finds no open high-severity issue.

### T6 — Distribution and privacy-safe analytics

**Scope:**

- links, QR codes and an embeddable view;
- consented, aggregate analytics with a retention limit (D-Q45).

**Proposed criteria:**

- **Before consent:** no analytics request.
- **What is never stored:** photographs, question text, precise locations and device identifiers.
- **Reports:** counts below 10 are suppressed.
- **Retention:** limited, and enforced and tested.
- **Privacy notice:** in the four languages, reviewed by a fluent reader.

**Checkpoint P3** follows T6.

### T7 — Secure production infrastructure

**Scope:**

- the hosting target (D-Q44, with D-Q7);
- the container (D-Q37);
- TLS, authentication and rate limits (D-Q34);
- secrets, backups, monitoring and incident response;
- upstream model provenance (D-Q36).

**Proposed criteria:**

- **Threat model.** Reviewed.
- **Vulnerabilities.** pip-audit and an image scan without known high-severity vulnerabilities.
- **Load.** A load test meets NFR-3 and AC-15 on the target (D-Q35).
- **Recovery.** A restore drill completes.
- **Staging.** Seven days in staging within the agreed availability objective.

### T8 — Pilot and release

**Scope:** a pilot with consenting businesses and visitors, then the owner's release decision.

**Proposed criteria:**

- **Pilot plan.** Approved before it starts.
- **Usability.** At least 5 participants per language. A task success rate of at least 80 % for "identify,
  read the evidence, ask a question".
- **Incidents.** No privacy incident. Every reported wrong naming is reviewed.
- **Research statuses.** Disclosed at release exactly as recorded.
- **Release.** The owner decides it.

**Checkpoint P4** follows T8.

## 4. Product checkpoints

| Checkpoint | After | What the owner reviews | Possible outcomes |
|---|---|---|---|
| P1 | T2 | Multilingual answering against the T2 criteria; the T3 and T4 targets | PASSED · PASSED WITH CONDITIONS · NOT PASSED |
| P2 | T4 | Mobile and maps; privacy of location; the T5 and T6 targets | as above |
| P3 | T6 | Business accounts, distribution, analytics and consent; the T7 targets | as above |
| P4 | T8 | Pilot results and release readiness | release · no release |

T1 is reviewed by the owner like any milestone; its human-review criterion (PA-T1.9) stays DELEGATED / PENDING
and does not block T2 engineering, but it blocks any claim that a translation is reviewed.

## 5. English-first sources (how T2 will treat them)

The evidence corpus is English: 20 documents and 205 passages under D-018 licenses. Arabic names and aliases
exist (D-Q9), but there is no Arabic corpus text. T2 will:

1. **Prefer native sources.** Add French, Spanish and Arabic sources only under the same provenance and
   license rules (D-018, D-Q21), with their own corpus version.
2. **Keep quotations in their language.** A statement is quoted in the language of its source and labelled
   with that language. The page never presents an English passage as French, Spanish or Arabic text.
3. **Translate only openly.** Translating a quotation is allowed only if D-Q39 allows it, labelled
   "translation", never cited as the source, and never used to verify a claim.
4. **Measure per language.** Retrieval and answers are measured per language before any claim (§3, T2). Until
   then the page states that answers are English quotations and questions are understood in English.
5. **Make no claim of validated answering.** Nothing about French, Spanish or Arabic historical answering is
   claimed validated until the T2 human audit is done.
