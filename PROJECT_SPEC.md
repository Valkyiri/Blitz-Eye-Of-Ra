# Blitz: Eye of Ra — Project Specification

**Status:** Milestone 1 — review corrections applied, awaiting independent approval · **Updated:** 2026-11-09
**Companion docs:** [ARCHITECTURE.md](ARCHITECTURE.md) (how) · [DECISIONS.md](DECISIONS.md) (why, open decisions) · [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) (where we are)

## 1. Vision

An Egyptian tourism intelligence engine: a tourist submits a photograph, the system identifies the landmark, retrieves visual and historical evidence, and answers with text in which every factual claim cites that evidence. Computer vision recognizes, retrieval supplies evidence, generation explains only what the evidence supports, and the system says "unknown" rather than guess.

Independently developed in a personally owned private repository, production-oriented from the first line of code, and designed for later portability to company infrastructure. Company systems, data, credentials, and tooling stay outside the implementation scope in every milestone; portability comes from the ports and container in ARCHITECTURE.md §9, not from integration.

## 2. Scope

### 2.1 MVP in scope

- Recognize **one primary landmark per still image** from a closed set of ~20–30 Egyptian landmark identities (final list: Milestone 2).
- Detect out-of-set or non-landmark images and **abstain** (`unknown`) instead of guessing.
- Retrieve **visual evidence**: reference images of the recognized landmark with provenance and license.
- Retrieve **text evidence**: passages from a curated, licensed knowledge corpus.
- **Fuse** both evidence streams into one typed evidence pack.
- **Generate** an English answer (overview, or a user question) in which every factual sentence carries a citation; abstain when evidence is insufficient.
- **API-first**: versioned HTTP API plus CLI; a minimal demonstration UI arrives in Milestone 10 for demos only.
- **Baseline first**: Milestone 4 runs the whole pipeline end to end on 3–5 identities with the simplest adapter per stage; every later component must beat that baseline in an ablation (D-016).
- **Research-grade evaluation**: frozen splits, pinned configs, reproducible reports with confidence intervals.
- **Arabic-ready architecture**: language-tagged data, multilingual embeddings, Arabic names and aliases in the registry. No Arabic content or Arabic evaluation in the MVP.

### 2.2 Out of scope for MVP

- Video; multi-landmark detection, segmentation, or bounding boxes.
- Arabic answers, Arabic corpus, Arabic evaluation (architecture readiness only).
- Production end-user UI (mobile or web), user accounts, personalization, itineraries, bookings. The Milestone 10 demonstration UI is not a product.
- Composite or panorama classes as identities of their own (D-015).
- Integration with any company system, data, or infrastructure.
- Maps, geolocation services, live data (opening hours, ticket prices).
- Open-world recognition beyond the landmark set.
- Training or fine-tuning generative models.

### 2.3 Candidate landmark identities (provisional: 37 candidates)

The taxonomy has three levels, and they are not interchangeable (D-005):

- **Region**: a broad geographic area (e.g., Luxor West Bank). Used for grouping and reporting only; never a recognition target or a headline metric, because region-level accuracy would hide monument confusions.
- **Physical site**: a bounded complex a visitor stands in (e.g., Giza Necropolis, Abu Simbel). Site-level accuracy is reported only for sites holding two or more identities.
- **Monument identity**: the recognition target (e.g., Pyramid of Khafre). All primary metrics are at this level.

There are 37 provisional candidates. The final 20–30 identities are chosen in Milestone 2 strictly on licensed-data feasibility (assumption A-4) and visual separability; candidates that miss the per-identity minimums are dropped or merged.

| Region | Physical site(s) | Monument identities |
|---|---|---|
| Giza | Giza Necropolis | Great Pyramid (Khufu); Pyramid of Khafre; Pyramid of Menkaure; Great Sphinx |
| Greater Cairo, south | Saqqara; Dahshur | Step Pyramid of Djoser; Bent Pyramid; Red Pyramid |
| Luxor, East Bank | Karnak complex; Luxor Temple | Karnak Temple; Luxor Temple |
| Luxor, West Bank | Deir el-Bahari; Kom el-Hettan; Medinet Habu; Ramesseum | Temple of Hatshepsut; Colossi of Memnon; Medinet Habu (Temple of Ramesses III); Ramesseum |
| Upper Egypt | Edfu; Kom Ombo; Dendera; Agilkia Island (Philae); Aswan northern quarry | Temple of Edfu; Temple of Kom Ombo; Temple of Dendera; Temple of Isis at Philae; Unfinished Obelisk |
| Nubia | Abu Simbel | Great Temple of Ramesses II; Temple of Nefertari |
| Historic Cairo | Citadel of Saladin; Islamic Cairo; Coptic Cairo | Mosque of Muhammad Ali; Sultan Hassan Mosque; Al-Azhar Mosque; Ibn Tulun Mosque; Khan el-Khalili; Hanging Church |
| Modern Cairo | Tahrir Square; Giza plateau edge; Gezira Island; Heliopolis | Egyptian Museum; Grand Egyptian Museum; Cairo Tower; Baron Empain Palace |
| Alexandria | Eastern Harbour; Shatby; Karmouz; Montaza | Citadel of Qaitbay; Bibliotheca Alexandrina; Pompey's Pillar; Montaza Palace |
| Sinai and Western Desert | St. Catherine; Siwa Oasis; Farafra | St. Catherine's Monastery; Shali Fortress; White Desert |

Row counts: 4, 3, 2, 4, 5, 2, 6, 4, 4, 3 = 37.

Known confusable groups that shape labelling and evaluation: the three Giza pyramids; the Ptolemaic temples (Edfu, Kom Ombo, Dendera, Philae); Karnak vs Luxor; the Cairo mosques.

**Labelling rules for ambiguous and composite images (D-015; applied from Milestone 2):**

1. Every image receives exactly one primary identity: the monument that is the evident photographic subject (largest, centred, or in focus). The labelling guideline gives tie-break examples per confusable group.
2. An image with no single evident subject (e.g., a Giza skyline showing several pyramids, or a wide Karnak view spanning several structures) is labelled `ambiguous` with its physical site. Ambiguous images are excluded from the gallery and from monument-level metrics and form a separate evaluation subset in which a site-level answer or abstention counts as correct.
3. An image in which the landmark is absent or unrecognizably small is a distractor, not ambiguous.
4. No composite or panorama classes exist in the initial MVP.

## 3. Functional requirements

| ID | Requirement |
|---|---|
| FR-1 | Accept one image (JPEG, PNG, WebP required; HEIC optional, D-Q13) via API and CLI, with configurable size and dimension limits. |
| FR-2 | Return ranked monument-level hypotheses, each with its physical site, an empirically calibrated confidence, and a decision: `identified` or `unknown` (with reason). |
| FR-3 | Return visual evidence: top-k reference images with id, thumbnail reference, view type, source, license, similarity. |
| FR-4 | Accept an optional natural-language question; default to a landmark overview when absent. |
| FR-5 | Return text evidence: ranked passages with document id, span, source URL, license, language, score. |
| FR-6 | Generate an answer in which every factual sentence carries at least one citation to a returned evidence id. Uncited factual sentences are removed before the response is sent. |
| FR-7 | Abstain from generation (return evidence only plus an explanation) when the decision is `unknown` or text evidence is insufficient for the question. |
| FR-8 | Expose the landmark registry: id, canonical English name, Arabic name, aliases by language, site, taxonomy parent, coordinates, era, type. |
| FR-9 | Provide offline commands: build gallery index, build text index, validate data manifests. |
| FR-10 | Provide an evaluation command that produces a versioned report (metrics, config hash, manifest hash, git commit) and can run retrieval stages with oracle landmark ids, independent of the recognizer. |
| FR-11 | Every response carries a request id, model and index versions, and per-stage timings. |
| FR-12 | Every document, chunk, query, and answer carries a BCP-47 `lang` field. Only `en` is populated in the MVP. |

## 4. Nonfunctional requirements

| ID | Area | Requirement |
|---|---|---|
| NFR-1 | Accuracy | Per acceptance criteria in §5. |
| NFR-2 | Latency | Provisional until the Milestone 4 baseline (D-Q4): recognition-only p95 ≤ 1.0 s; full grounded answer p95 ≤ 6 s on reference hardware. Reference hardware is defined in Milestone 3 and must include a CPU-only machine. |
| NFR-3 | Throughput | Provisional (D-Q4): single node sustains 5 concurrent requests with p95 no worse than 2× the single-request p95. |
| NFR-4 | Reliability | Graceful degradation: if the generator is unavailable, return recognition plus evidence with a templated summary. |
| NFR-5 | Privacy | User images are processed in memory and not persisted by default. EXIF metadata (including GPS) is stripped before any storage or logging. No face detection or face storage. |
| NFR-6 | Security | Input validation (content sniffing, size, dimensions, decompression-bomb limits); API-key auth and rate limiting for non-public deployments; secrets only via environment; retrieved text treated as untrusted data in prompts; structured-output validation; model weights loaded only from safe formats (safetensors) with pinned revisions and checksums; dependency vulnerability scanning in CI. |
| NFR-7 | Observability | Structured JSON logs with request id, stage timings, top-k scores, decision and abstain reason, generator token usage; metrics endpoint; optional tracing. Raw image bytes never logged. |
| NFR-8 | Reproducibility | Pinned dependencies, fixed seeds, versioned configs, data manifests with checksums. Every reported number is re-derivable by one documented command. |
| NFR-9 | Maintainability | Typed interfaces; layered module boundaries enforced by tooling; ≥ 80% line coverage on domain and application layers; CI on every push. |
| NFR-10 | Portability | Containerized; no hard dependency on any cloud vendor; storage, index, and generator behind ports; configuration via environment and files. |
| NFR-11 | Licensing | Every model, dataset, image, and document records its license, license class (public domain, permissive, reciprocal), attribution text, and reuse obligations (D-008). Permissive assets are accepted as-is; reciprocal assets such as CC BY-SA only with attribution rendered in responses and a recorded share-alike review; non-commercial and no-derivatives assets are excluded (A-2). |
| NFR-12 | i18n readiness | Unicode NFC normalization; language-tagged content everywhere; no English-only assumptions in tokenization, retrieval, or output schema. |
| NFR-13 | Cost | A CPU-only inference path exists for recognition and retrieval. Generator cost per query is measured from Milestone 8; the cap is provisional until then (D-Q2). |

## 5. Acceptance criteria (MVP)

Targets are provisional placeholders until the Milestone 4 baseline exists and are re-confirmed with evidence at each gate (D-Q4); accuracy, latency, and cost thresholds are not commitments. All metrics are reported with 95% bootstrap confidence intervals on the frozen, source-grouped test split. **Measured so far: AC-1 to AC-9 and AC-13 automatically, on agent-labelled images and development sets (reports/milestone_09_research_validation.md §14); AC-10 to AC-12 and AC-14 are DELEGATED / PENDING; none is declared passed.**

| ID | Metric | Target (provisional) | Checked in |
|---|---|---|---|
| AC-1 | Top-1 accuracy, in-distribution test, monument level | ≥ 0.90 | M5, M9 |
| AC-2 | Top-1 accuracy, physical-site level (sites with ≥ 2 identities only; never region level) | ≥ 0.95 | M5, M9 |
| AC-3 | Macro-F1, monument level | ≥ 0.88 | M5, M9 |
| AC-4 | False-acceptance rate at in-distribution false-rejection ≤ 0.05, reported separately per distractor set | near-OOD ≤ 0.15; far-OOD ≤ 0.05 | M5, M9 |
| AC-5 | OOD AUROC per distractor set; risk–coverage curve and reliability diagram published | near-OOD ≥ 0.90; far-OOD ≥ 0.97 | M5, M9 |
| AC-6 | Visual evidence Recall@5 on all in-distribution test images against ground truth, independent of the recognizer's decision | ≥ 0.95 | M7, M9 |
| AC-7 | Text evidence Recall@5 of the gold passage on the QA set, with oracle landmark id and with predicted id (both reported) | ≥ 0.85 (oracle) | M6, M9 |
| AC-8 | Citation presence: factual sentences carrying ≥ 1 citation | 100% (enforced by schema) | M8 onward |
| AC-9 | Citation validity: citations that resolve to an evidence id in the returned pack | 100% (enforced by schema) | M8 onward |
| AC-10 | Claim support: claims entailed by their cited evidence, human-audited sample ≥ 100 answers | ≥ 0.95 | M8, M9 |
| AC-11 | Factual correctness: claims judged true against gold QA, human-audited sample | ≥ 0.90 | M9 |
| AC-12 | Answer completeness: gold answer elements covered, human-rated | ≥ 0.80 | M9 |
| AC-13 | Fabricated answers when decision is `unknown` or evidence is empty | 0 | M8, M9 |
| AC-14 | Fusion ablation: full multimodal pipeline vs recognition + text-only retrieval on AC-10..12 | fusion retained only if not worse on any and better on at least one | M7, M9 |
| AC-15 | Latency p95, recognition / full answer | ≤ 1.0 s / ≤ 6 s | M11 |
| AC-16 | Reproduction of the M9 report from a clean clone | every metric within ±1 point | M12 |
| AC-17 | Test coverage, domain + application layers | ≥ 80% | M3 onward |
| AC-18 | Security checklist (NFR-6) | all items pass | M11 |

## 6. Assumptions

| ID | Assumption | If false |
|---|---|---|
| A-1 | One developer with AI assistance, part-time cadence. | Scope per milestone shrinks; quality bars do not. |
| A-2 | Future commercial use is possible. Public-domain and permissive licenses (CC0, CC BY, MIT, Apache-2.0, BSD) are accepted outright; reciprocal licenses (CC BY-SA, GPL family) only with recorded attribution and reuse obligations and a share-alike review; non-commercial and no-derivatives licenses are excluded. | Non-commercial assets become usable and the pool grows. |
| A-3 | Development on Windows 11; GPU availability unknown. | Training moves to rented GPU; inference remains CPU-feasible. |
| A-4 | Feasibility assumption, not guaranteed availability: roughly 60 gallery and 30 test images per identity, from distinct sources, can be obtained under acceptable licenses. Metadata availability was checked in Milestone 2; usable-image sufficiency is verified per identity at the Gate B dataset audit before full benchmarking in Milestone 5, and for slice identities at the Milestone 4 check, never earlier. | Identity dropped or merged; the MVP set may land near 20. |
| A-5 | A hosted vision-language model API may be used for generation if the privacy policy permits sending user images off-host. | Open-weights VLM or text-only generator path. |
| A-6 | MVP consumer is the API; end-user clients come later. | None for the MVP. |
| A-7 | Internet access is available for data and model acquisition from Milestone 2 onward (not used in M1). | Manual asset transfer. |

## 7. Major risks

| ID | Category | Risk | Mitigation |
|---|---|---|---|
| R-1 | Data | Licensed, tourist-style, diverse photos are scarce for some identities; class imbalance. | Prioritize Wikimedia Commons, CC-licensed Flickr, and the Egyptian subset of public landmark datasets with per-image license capture; define coverage dimensions (viewpoint, lighting, crowding, interior/exterior, crop); drop or merge under-covered identities. |
| R-2 | Data | Near-duplicates, or images from one photographer, album, or session, straddling gallery and evaluation splits inflate accuracy. | Splits grouped by source (uploader, album, session) so no source appears in two splits; perceptual-hash and embedding near-duplicate removal on top; the leak report is part of the Milestone 5 acceptance check. |
| R-3 | Research | Fine-grained confusion within the Giza pyramids and the Ptolemaic temples. | Hierarchical taxonomy; local-feature re-ranking; report site-level and monument-level metrics separately. |
| R-4 | Research | Unknown detection is unreliable on real-world distractors, especially near-OOD ones (other countries' temples and pyramids, Egyptian monuments outside the set). | Separate near-OOD and far-OOD sets; kNN-distance plus margin scoring; thresholds chosen on a calibration split and validated on held-out distractors; false acceptance, false rejection, AUROC, and risk–coverage reported (AC-4, AC-5). |
| R-5 | Research | Generator produces unsupported or wrong claims; automatic verifiers miss some of them. | Evidence-only prompting; citation presence and validity enforced; automatic claim-support filter treated as fallible; human-audited claim-support and correctness samples decide acceptance (AC-10..12); abstention. |
| R-6 | Privacy | Tourist photos contain faces and GPS. | No persistence by default; EXIF stripping; no face processing; documented data-handling policy. |
| R-7 | Security | Prompt injection via corpus text or text inside images. | Evidence treated as data with strict instruction/evidence separation; output schema validation; corpus provenance review. |
| R-8 | Security | Model supply chain (pickled weights, unpinned revisions). | safetensors only; pinned revisions with checksums; dependency audit in CI. |
| R-9 | Licensing | Some local-feature models are non-commercial; some datasets research-only; reciprocal licenses (CC BY-SA) carry attribution and share-alike duties that permissive licenses do not. | License class and obligations recorded per asset; manifest validation rejects excluded classes; attribution rendered in answers; share-alike impact on derived corpus artifacts reviewed in Milestone 6. |
| R-10 | Cost | GPU for training; per-query hosted generator cost. | CPU inference path; batch training on rented GPU; cost-per-query metric and cap. |
| R-11 | Portability | Lock-in to a vendor's index, LLM, or storage. | Ports and adapters; container; config-driven wiring; portability dry-run in M12. |
| R-12 | Process | Advancing on unverified claims. | Acceptance check per milestone and evidence gates after Milestones 3, 6, 9, 12, each a reproducible artifact in `reports/`. |
| R-13 | Process | Complexity added before evidence (rerankers, geometric verification, extra generator adapters, tracking servers). | Baseline-first policy (D-016): a component enters only with an ablation showing its gain over the Milestone 4 baseline. |

## 8. Approved 12-milestone roadmap

Approved at the Milestone 1 architectural review on 2026-11-09 (D-014). Every milestone closes with an **acceptance check**: a documented command or review whose artifact lands in `reports/`. Four **evidence gates**, after Milestones 3, 6, 9, and 12, are formal reviews at which the accumulated artifacts are independently approved before work continues. Two **data gates** defined in data/DATASET_PROTOCOL.md §6 sit inside the plan: Gate A before Milestone 3 (registry, schema, protocol and sourcing policy approved) and Gate B inside Milestone 5 before any benchmark number is reported (per-identity image minimums, leak report, license census). Claims without artifacts do not count. Live status: IMPLEMENTATION_STATUS.md.

| # | Milestone | Deliverables | Acceptance check | Gate |
|---|---|---|---|---|
| 1 | Architecture and specification | This spec, ARCHITECTURE, DECISIONS, IMPLEMENTATION_STATUS | Review corrections applied; open decisions answered or explicitly deferred | |
| 2 | Data feasibility and landmark taxonomy | Per-identity licensed-source inventory with counts and license classes; final 20–30 identity registry at region, site, and monument levels; labelling guideline including ambiguous-image rules; evaluation protocol (source-grouped splits, coverage dimensions, near- and far-OOD sets); manifest schema | Registry, inventory and protocol reviewed; metadata feasibility (source availability and license classes) verified per identity; usable-image sufficiency (A-4) explicitly deferred to Gate B rather than claimed | |
| 3 | Engineering foundation | Repository layout, tooling (lint, types, tests, CI), config, domain model and ports, CLI skeleton, manifest validator, boundary tests | CI green; boundary tests pass; AC-17 coverage | **Gate 1** |
| 4 | Thin end-to-end vertical slice | Full pipeline on 3–5 identities with the simplest adapter per stage (frozen encoder + nearest neighbour, dense text retrieval, one generator or the template); a small real dataset for those identities collected under data/DATASET_PROTOCOL.md (M4 minimums); first versioned report | Slice runs from one command on real images; M4 minimums met for the slice identities; baseline numbers for every measurable AC recorded as the reference to beat, not reported as benchmarks | |
| 5 | Visual recognition and unknown detection | Full datasets per protocol with leak report; encoder benchmark (≥ 3 candidates); nearest-neighbour/prototype vs linear probe vs fine-tune; near- and far-OOD scoring, thresholds, calibration; ambiguous-subset report | Gate B passed (per-identity image minimums, leak report, license census, label audit) before any benchmark is run; AC-1..5 on validation; chosen encoder and abstention policy recorded in DECISIONS | |
| 6 | Knowledge corpus and text retrieval | Licensed corpus with attribution and obligations; chunking; dense baseline, with sparse/hybrid and reranker only if an ablation justifies them; gold QA set | Corpus card; AC-7 oracle and predicted; ablation table | **Gate 2** |
| 7 | Visual retrieval and multimodal evidence fusion | Reference-image retrieval with provenance; geometric verification only if M5 errors justify it; typed evidence pack; fusion ablation against text-only retrieval | AC-6; AC-14 ablation | |
| 8 | Grounded generation and citation verification | One generator adapter plus template fallback; citation presence and validity enforcement; automatic claim-support filter; abstention; human-audit protocol; cost per query | AC-8..10 and AC-13 on validation; verifier-vs-human agreement measured | |
| 9 | Research validation, ablations and benchmarking | Frozen test-split run; all ablations; error taxonomy; research report | Every AC-1..14 measured with CIs; report in `reports/` | **Gate 3** |
| 10 | Versioned API and minimal demonstration UI | HTTP v1 service, OpenAPI contract tests, single-page demonstration UI | Contract tests pass; demo exercises identify and ask end to end | |
| 11 | Security, reliability, performance and observability hardening | Auth, rate limits, input validation, structured logging, metrics, container, load test | AC-15; AC-18 checklist | |
| 12 | Release, reproducibility and portability | Model and data cards; deployment guide; handover notes; fresh-environment reproduction; release tag | AC-16 reproduction log; tagged release | **Gate 4** |

**Sequencing of human validation (D-032, owner instruction of 2026-11-10).** The human audits required by AC-10 to AC-12 and AC-14, by Gate B's label audit and by Gate 2's independent evaluation are performed by an independent developer after Milestone 12. Until then those criteria are reported as DELEGATED / PENDING. The thresholds above are unchanged, no gate or criterion that depends on them is declared passed, and the engineering milestones proceed.

## 9. Glossary

- **Identity**: one recognizable monument (e.g., Temple of Edfu). **Physical site**: the bounded complex holding it (e.g., Giza Necropolis). **Region**: the broad area used for grouping only (e.g., Upper Egypt).
- **Ambiguous image**: an in-set image with no single evident monument; labelled with its physical site and evaluated separately (D-015).
- **Near-OOD / far-OOD**: distractors that resemble the landmark set (other temples, pyramids, mosques) versus unrelated images (generic scenes, people, food, documents).
- **Gallery**: curated reference images used for retrieval and prototypes; disjoint from evaluation splits.
- **Distractor**: an image outside the landmark set, used to evaluate abstention.
- **Evidence pack**: the typed bundle of recognition decision, visual evidence, and text evidence handed to the generator.
- **Abstention**: returning `unknown` or declining to generate, with a reason.
- **Acceptance check**: the documented command or review that closes every milestone with an artifact in `reports/`.
- **Gate**: one of four formal reviews (after Milestones 3, 6, 9, 12) at which accumulated artifacts are independently approved before work continues.
