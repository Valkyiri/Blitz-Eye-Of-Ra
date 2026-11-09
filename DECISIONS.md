# Blitz: Eye of Ra — Decision Log

**Updated:** 2026-11-09 (Milestone 1 review corrections applied). Lightweight ADR format. Statuses: **Accepted** (given by the project brief or settled), **Provisional** (working choice, revisited at the named milestone with evidence), **Proposed** (needs explicit approval before it takes effect). Assumptions live in PROJECT_SPEC.md §6 and are not repeated here.

## Part A — Decisions

### D-001 Modular monolith with a layered dependency rule
- **Status:** Accepted (brief) · 2026-11-09
- **Context:** Small independent team; later portability; the brief forbids premature microservices.
- **Decision:** One deployable; `interfaces → application → domain ← adapters`; boundaries enforced by tooling (ARCHITECTURE.md §1).
- **Consequences:** Simple operations and testing; any later service extraction happens at port seams, not by rewrite.

### D-002 Primary language and runtime: Python 3.11+
- **Status:** Provisional (confirm in M3; D-Q11)
- **Context:** The ML ecosystem (PyTorch, embedding models, vector indexes) is Python-first; API tooling is mature.
- **Decision:** Python with strict typing and validated models at every boundary.
- **Consequences:** Performance-critical paths rely on native libraries; no second language is planned.

### D-003 Retrieval-first recognition on a frozen foundation encoder
- **Status:** Provisional (benchmark in M5)
- **Context:** Closed-set classifiers are brittle on unknowns and need retraining to add identities; instance-level retrieval is the established approach for landmark recognition.
- **Decision:** Working hypothesis only: frozen encoder embeddings plus gallery nearest-neighbour/prototypes as the recognizer. The M4 slice uses its simplest form; M5 benchmarks it against a fine-tuned classifier on the same source-grouped splits. If the classifier wins on monument-level accuracy without worsening unknown handling, this decision is superseded. Local-feature re-ranking enters only if M5 error analysis on confusable groups justifies it (M7).
- **Consequences:** Gallery quality becomes a first-class asset; threshold calibration (D-006) is mandatory; nothing about the recognizer is settled before the M5 report.

### D-004 Separate visual and text retrieval streams with late fusion
- **Status:** Accepted (brief)
- **Decision:** Recognition constrains text retrieval; a typed `EvidencePack` carries both streams; joint image–text embedding retrieval is diagnostic only; caption-based query expansion is a supplementary signal for low-confidence cases.
- **Consequences:** Each stream is evaluated on its own and independently of the recognizer (AC-6, AC-7) before fusion is evaluated (AC-10..13). Fusion is retained only if the AC-14 ablation shows it is not worse than recognition plus text-only retrieval on any grounding metric and better on at least one.

### D-005 Three-level landmark taxonomy (region → physical site → monument)
- **Status:** Accepted (review 2026-11-09); the identity list itself remains D-Q1 (M2)
- **Decision:** The registry distinguishes geographic region (grouping and reporting only; never a recognition target or headline metric), physical site (the bounded complex; accuracy reported only for sites holding ≥ 2 identities), and monument identity (the recognition target and the level of all primary metrics). Falling back to a site-level answer when monument-level confidence is low is provisional behaviour, evaluated in M5.
- **Consequences:** No misleading region-level accuracy; labelling discipline on confusable groups (R-3); every identity carries region and site ids.

### D-006 Abstention policy: kNN distance plus margin, empirically calibrated thresholds
- **Status:** Provisional (M5)
- **Decision:** Score derived from top-1 similarity and the top-1/top-2 class margin; thresholds chosen on a calibration split containing near- and far-OOD distractors (plain validation thresholds or conformal risk control) and then validated on held-out distractors; output `unknown` with a reason code. Calibrated confidence and thresholds are empirical results, never assumed.
- **Consequences:** Near-OOD and far-OOD sets are needed from M4 onward and evaluated separately on false acceptance, false rejection, AUROC, and risk–coverage (AC-4, AC-5). No unconditional guarantee is claimed: any risk bound holds only in expectation, under exchangeability between calibration and deployment distractors, for the chosen risk definition, and not for distractor types absent from calibration.

### D-007 One generator adapter plus a mandatory template fallback
- **Status:** Provisional (M8; provider policy is D-Q3)
- **Decision:** One `Generator` port. The MVP ships one model adapter, chosen in M8 after D-Q3, plus the deterministic template fallback (always available). Additional adapters (text-only, second provider, local model) enter only on a measured cost, privacy, or quality need. Hosted providers stay disabled until D-Q3 is approved; the M4 slice may use the template or a local model.
- **Consequences:** The service never depends on an external provider to return a response (NFR-4). The template is not hallucination-free by fiat: it renders only registry facts and corpus passages validated in M6, and its output is evaluated for correctness like any other.

### D-008 Data governance: manifests in git, binaries outside
- **Status:** Accepted
- **Decision:** Images, weights, and corpora are never committed; manifests (CSV/JSONL) with URIs, checksums, labels, source and session ids, splits, license, license class (public domain, permissive, reciprocal), attribution text, and reuse obligations are. Manifest validation rejects assets in excluded classes (A-2) and reciprocal assets lacking attribution text.
- **Consequences:** Reproducibility and portability by construction; source ids enable source-grouped splits (D-011); a storage location outside git must be chosen in M3.

### D-009 Privacy defaults
- **Status:** Proposed (D-Q6 for the GPS prior)
- **Decision:** No persistence of user images; EXIF stripped on ingress; no face processing; GPS prior disabled by default and opt-in per request if approved.
- **Consequences:** Debugging production errors relies on logged scores and timings, never on stored images.

### D-010 Arabic readiness from day one, Arabic content later
- **Status:** Accepted (principle); embedding model Provisional (M6)
- **Decision:** `lang` on every text object; multilingual embedding model; Arabic normalization hooks under test; Arabic names and aliases in the registry. No Arabic corpus or evaluation in the MVP.
- **Consequences:** Slightly larger embedding model than an English-only one; no retrofit later.

### D-011 Evaluation protocol
- **Status:** Accepted
- **Decision:** Gallery, validation, test, and distractor splits are disjoint, grouped by source (uploader, album, session) so no source straddles splits, and near-duplicate checked; near-OOD and far-OOD distractors are separate sets; retrieval is evaluated with oracle labels as well as predicted ones; grounding acceptance rests on human-audited samples; reports include bootstrap confidence intervals, config hash, manifest hash, and commit; every acceptance check and gate is a committed artifact under `reports/`.
- **Consequences:** Slower first results; trustworthy numbers; labelling must capture source ids from the first image.

### D-012 Experiment records as versioned files first
- **Status:** Provisional (reviewed at M5)
- **Decision:** Experiment records are versioned report files (metrics JSON, markdown, config hash, manifest hash, commit) under `reports/`. A tracking server (MLflow with a local backend or equivalent) is adopted only if the number of runs makes files unmanageable; no SaaS tracker, preserving independence and portability.

### D-013 Documentation structure
- **Status:** Accepted
- **Decision:** Four root documents, each owning one topic: PROJECT_SPEC (what, why, targets, risks, plan), ARCHITECTURE (how), DECISIONS (choices and open questions), IMPLEMENTATION_STATUS (state and evidence). New topics extend these before new files are added.

### D-014 Approved 12-milestone roadmap
- **Status:** Accepted (approved at the Milestone 1 architectural review, 2026-11-09; resolves D-Q12)
- **Decision:** (1) Architecture and specification; (2) Data feasibility and landmark taxonomy; (3) Engineering foundation; (4) Thin end-to-end vertical slice on 3–5 landmarks; (5) Visual recognition and unknown detection; (6) Knowledge corpus and text retrieval; (7) Visual retrieval and multimodal evidence fusion; (8) Grounded generation and citation verification; (9) Research validation, ablations and benchmarking; (10) Versioned API and minimal demonstration UI; (11) Security, reliability, performance and observability hardening; (12) Release, reproducibility and portability. Every milestone closes with an acceptance check; evidence gates follow Milestones 3, 6, 9, and 12. Deliverables and checks per milestone: PROJECT_SPEC.md §8.
- **Consequences:** The Milestone 1 draft outline (planning, taxonomy, foundation, dataset, recognition, unknown detection, visual retrieval, corpus, fusion and generation, API and hardening, evaluation, release) is superseded and withdrawn; all milestone references in the four documents follow the approved numbering. MVP focus is unchanged: ~20–30 Egyptian landmark identities, English-first, one primary landmark per image, robust unknown handling.

### D-015 Labelling of ambiguous and composite images
- **Status:** Accepted (review 2026-11-09; resolves D-Q10)
- **Decision:** Every image carries exactly one primary monument identity (the evident photographic subject). Images with no single evident subject are labelled `ambiguous` with their physical site, excluded from the gallery and from monument-level metrics, and evaluated as a separate subset where a site-level answer or abstention counts as correct. No composite or panorama classes exist in the initial MVP. Rules: PROJECT_SPEC.md §2.3.
- **Consequences:** The labelling guideline (M2) must give per-group tie-break examples; the ambiguous subset is reported at every acceptance check from M5.

### D-016 Baseline-first complexity policy
- **Status:** Accepted (review 2026-11-09)
- **Decision:** The M4 vertical slice uses the simplest adapter per stage and sets the baseline. Rerankers, sparse or hybrid retrieval, geometric verification, additional generator adapters, tracking servers, and any other component enter only with an ablation on the frozen splits showing a gain over that baseline. Ports exist only where a second implementation or a test double is needed.
- **Consequences:** Fewer moving parts in early milestones; every added component has a recorded justification; multimodal fusion itself must pass AC-14.

## Part B — Open decisions requiring approval

| ID | Decision needed | Options | Recommendation | Decide by |
|---|---|---|---|---|
| D-Q1 | Final 20–30 identities from the 37 candidates | Chosen by licensed-data feasibility and visual separability | Run the M2 feasibility inventory first, then choose; taxonomy levels are settled (D-005) | M2 |
| D-Q2 | Compute and spend: GPU access, rented-GPU budget, generator cost cap | Local GPU; rented GPU; CPU only | Deferred; CPU-only through M4; decide GPU access before the M5 benchmark and the cost cap before M8 | M5 (GPU), M8 (cap) |
| D-Q3 | Generator provider policy: may user images and questions be sent to a hosted VLM/LLM API? | Hosted allowed; local open-weights only; text-only (image never leaves host) | Deferred; not needed before M8 because M4 may use the template or a local model; settle the privacy policy first, then benchmark the permitted options in M8 | M8 |
| D-Q4 | Acceptance, latency, and cost thresholds in PROJECT_SPEC §4–5 | Keep; relax; tighten | Keep as provisional placeholders; re-confirm after the M4 baseline and at each gate | M4, then each gate |
| D-Q5 | Data sourcing policy | Wikimedia Commons; CC-licensed Flickr; public landmark datasets; self-collected; scraping | Public-domain, permissive, and reciprocal-with-attribution sources only; no scraping outside documented APIs or dumps; source id and license class recorded per image | M2 |
| D-Q6 | EXIF GPS as a recognition prior | Never; opt-in; default on | Opt-in, stripped after use (D-009); not in the M4 baseline | M5 |
| D-Q7 | Deployment target | Local container; single VM; managed container service | Deferred; container stays cloud-agnostic; decide before hardening | M11 |
| D-Q8 | CI provider | GitHub Actions; other | GitHub Actions (repository already on GitHub) | M3 |
| D-Q9 | Arabic content timeline | Post-MVP; in parallel with M6 | Post-MVP (readiness only) | — |
| D-Q10 | Multi-landmark image policy | — | **Resolved 2026-11-09 → D-015** | — |
| D-Q11 | Primary language | Python; other | Python (D-002) | M3 |
| D-Q12 | Confirm the 12-milestone outline | — | **Resolved 2026-11-09 → D-014 accepted** | — |
| D-Q13 | HEIC input support | Required; optional; none | Optional, added at M10 if a permissively licensed decoder is confirmed | M10 |

Only D-Q1 and D-Q5 gate Milestone 2, and D-Q1 is answered inside it. Deferred items (D-Q2, D-Q3, D-Q7) are decided at the milestone that first needs them, not earlier. When an item is resolved, its row is marked Resolved with the date and the outcome is recorded as a new D-number in Part A.
