# Blitz: Eye of Ra — Decision Log

**Updated:** 2026-11-09 (Milestone 3 engineering foundation recorded). Lightweight ADR format. Statuses: **Accepted** (given by the project brief or settled), **Provisional** (working choice, revisited at the named milestone with evidence), **Proposed** (needs explicit approval before it takes effect). Assumptions live in PROJECT_SPEC.md §6 and are not repeated here.

## Part A — Decisions

### D-001 Modular monolith with a layered dependency rule
- **Status:** Accepted (brief) · 2026-11-09
- **Context:** Small independent team; later portability; the brief forbids premature microservices.
- **Decision:** One deployable; `interfaces → application → domain ← adapters`; boundaries enforced by tooling (ARCHITECTURE.md §1).
- **Consequences:** Simple operations and testing; any later service extraction happens at port seams, not by rewrite.

### D-002 Primary language and runtime: Python 3.12+
- **Status:** Accepted (confirmed in Milestone 3, 2026-11-09; resolves D-Q11). The package requires Python 3.12 or newer and is developed and tested on 3.13.9.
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

### D-017 Provisional identity shortlist (28 of 37) with a reserve list
- **Status:** Provisional (Milestone 2, 2026-11-09); validated per identity at Gate B; partially answers D-Q1
- **Context:** Wikimedia Commons metadata verified for all 37 candidates (reports/milestone_02_commons_probe.json): 26 with ≥ 400 raw files, 8 with 150–399, 3 below 150; license sample of 1,788 files with no NC/ND; uneven author diversity.
- **Decision:** 26 shortlisted, 2 shortlisted at risk (Menkaure, Grand Egyptian Museum), 9 in reserve (Red Pyramid, Ramesseum, Khan el-Khalili, Hanging Church, Egyptian Museum, Cairo Tower, Montaza, St. Catherine's, White Desert). Reserve Egyptian monuments serve as near-OOD distractors. Stable ids, regions, sites and confusable groups are in data/landmarks.json. No identity is validated until the Gate B audit on collected images.
- **Consequences:** Collection in M4/M5 targets the 28; identities failing Gate B minimums drop to reserve and a reserve identity may be promoted only with its own Gate B evidence.

### D-018 Data sourcing policy
- **Status:** Accepted (approved at the Milestone 2 final review, 2026-11-09; resolves D-Q5 and D-Q17)
- **Decision:** Wikimedia Commons is the primary source, accessed through the MediaWiki API. Permitted license classes: public domain; permissive licenses compatible with commercial use (CC BY); reciprocal licenses (CC BY-SA) that have passed review and carry a license review reference. Per-asset provenance, attribution text and reuse obligations are mandatory in the manifest. GFDL-only files are excluded initially. Flickr CC photos and GLDv2 rows remain conditional pending a separate review (D-Q15). No unauthorized scraping and no company data. Self-collected photographs are admitted with the photographer as source group; official and UNESCO imagery only with written permission. This approval authorizes the policy, not collection: no bulk image collection is authorized until the milestone that needs it starts.
- **Consequences:** A reciprocal-heavy corpus with attribution obligations in every response; the license table in data/DATASET_PROTOCOL.md §2.1 is the only path from a raw license string to an admitted record; Flickr, the most tourist-like channel, waits on D-Q15.

### D-019 Manifest schema and source-grouped split protocol
- **Status:** Provisional (Milestone 2 deliverable; reviewed at Gate A)
- **Decision:** data/manifest.schema.json and data/DATASET_PROTOCOL.md: two record stages, metadata-only `candidate` (before download; no image id, split always unassigned) and `admitted` (downloaded, hashed, labelled; SHA-256, dimensions, MIME, normalized license and split version mandatory; image id derived from the hash); license class assigned only through the versioned license table, with non-admissible classes unable to reach the admitted stage; `probable` labels refused from the gallery; photographer/uploader as the split unit with session ids as a second leakage check; splits gallery/val/calib/test frozen per dataset version; minimum group counts per identity; exact and perceptual-hash deduplication with cluster-level split integrity; registry-aware checks (landmark–site–region consistency, selection status, license eligibility, hash–id consistency) specified in the schema and enforced by the manifest validator built in M3; embedding near-duplicate check added only at M5.
- **Consequences:** Collection must capture author and date metadata from the first image; identities with few photographers may fail Gate B regardless of raw counts.

### D-020 Distractor design: separate near-OOD and far-OOD sets
- **Status:** Provisional (M2; sizes confirmed at Gate B)
- **Decision:** Near-OOD from verified Commons categories of lookalike monuments (Egyptian monuments outside the set, reserve identities, foreign temples, pyramids and mosques); far-OOD from generic Commons categories, with Open Images as a license-verified alternative. Distractors split by group 50/50 between calib and test; never in gallery or val. Minimums: near-OOD 200, far-OOD 300.
- **Consequences:** Abstention thresholds (D-006) are calibrated on both sets and reported separately (AC-4, AC-5).

### D-021 Engineering foundation choices (Milestone 3)
- **Status:** Accepted (2026-11-09; resolves D-Q8; evidence in reports/milestone_03_gate1.md)
- **Context:** Milestone 3 had to deliver an installable, typed package with validators, tests and CI using the smallest tooling that meets the acceptance criteria, on a Windows machine with Python 3.13.9 and uv 0.12.3 available.
- **Decision:** `uv` manages the project virtual environment and the committed `uv.lock` (PEP 621 `pyproject.toml`, PEP 735 `dev` dependency group, setuptools build backend). Runtime dependencies are limited to pydantic, pydantic-settings and jsonschema; pydantic is used only in adapters and config so the domain stays standard-library only. The CLI uses `argparse` (Typer dropped as unnecessary). Quality gates: ruff (including security rules), mypy strict, import-linter contracts plus an AST boundary test, pytest with coverage fail-under 80, pip-audit. CI: GitHub Actions on one Linux runner running the same commands. No ports were introduced (D-016); the manifest use case takes already-read lines and a schema-check callable as its test seam. Validation is two-layer and fails closed, with `license_class` derived only by the license table. Package license metadata is the placeholder `LicenseRef-Proprietary` (D-Q18).
- **Consequences:** Setup is `uv sync`; every check is `uv run <tool>`; dependency changes go through the lock file. The provisional stack rows in ARCHITECTURE.md §8 that Milestone 3 settled are marked decided; API, ML runtime and index choices remain for the milestones that need them.

### D-022 Milestone 4 slice: identities, data handling and labelling disclosure
- **Status:** Provisional (Milestone 4, 2026-11-09; evidence in reports/milestone_04_vertical_slice.md; reviewed at Gate B)
- **Context:** The vertical slice needed 3–5 identities with real images collected under data/DATASET_PROTOCOL.md, an image store, and a label review, all on one machine with no second labeller available.
- **Decision:** Slice identities are `lm_great_sphinx`, `lm_hatshepsut_temple`, `lm_abu_simbel_great_temple` and `lm_qaitbay_citadel` (four Tier-A, visually distinct, pre-modern monuments across four regions; Giza enters through the Sphinx and the ambiguous `site_giza_necropolis` subset, not the three pyramids). Collection runs from a versioned slice specification (`data/slice/slice-0.1.0.json`: Commons categories, per-identity targets, near- and far-OOD categories from the registry, title exclusions, 1950 cut-off, 512 px minimum) through the candidate → admitted manifest; downloaded files are re-encoded as EXIF-free JPEG into the git-ignored `data/store/` (sharded by image id), so the store may live inside the checkout while D-008 still holds (the settings refuse any other in-repo path). Label review happens on contact sheets; decisions are a cumulative `review.json` whose `labeler` field names the reviewer. In Milestone 4 the reviewer was the AI agent, recorded as `ai-agent:claude-fable-5.1 (...)`; every slice label is therefore single-reviewer and counts as provisional until the §3.3 human audit (D-Q19).
- **Consequences:** Collected images never enter git; the manifest, review file and split report do. Top-ups re-run `collect-slice --append`, which lists deeper into a category and never re-fetches. `source_url` is derived from the Commons title with MediaWiki-style percent-encoding (RFC 3986, ASCII only) and the schema's `format: uri` is enforced on every platform (`rfc3986-validator` is a runtime dependency; the checker refuses to start if a schema format has no checker); `normalize-urls` repairs older manifests without touching any other field. Protocol §4 now pins a photographer group to one split across identities, distractors and ambiguous images, and keeps the best of 32 seeded shuffles against the §6 minimums. The slice numbers are a baseline, not a benchmark (PROJECT_SPEC.md §8).

### D-023 Milestone 4 baseline stack (simplest adapter per stage)
- **Status:** Provisional (Milestone 4, 2026-11-09; each choice is the reference to beat in M5–M8 ablations, D-016)
- **Context:** PROJECT_SPEC.md §8 asks for the simplest adapter per stage and a deterministic, local pipeline; D-Q3 (hosted providers) is unresolved, so nothing may leave the host.
- **Decision:** Recognition: frozen DINOv2 ViT-S/14 (`timm/vit_small_patch14_dinov2.lvd142m`, Apache-2.0 weights pinned by SHA-256, 224 px input, CPU PyTorch) producing L2-normalised CLS embeddings; exact cosine nearest-neighbour search over the gallery in NumPy; identity score = best gallery match per identity; abstention by minimum similarity and minimum margin to the runner-up identity, both set as the 5th percentile on the calib split (D-006 baseline); confidence is a monotone rescaling, not a probability. Text evidence: English Wikipedia extracts (CC BY-SA 4.0, revision-pinned) chunked to about 900 characters; lexical BM25 implemented in the repository, filtered by the identified landmark, with the article's opening chunks as the default overview; dense retrieval is deferred to Milestone 6 because the slice question set is tiny and BM25 needs no model or download. Answer: deterministic template that names the landmark and site, quotes the lead sentences of up to three passages, cites every sentence with `[V#]`/`[T#]` labels, and abstains when the decision is unknown or no supporting evidence exists; a citation verifier rejects uncited sentences and dangling labels (`ANS-*`). Interface: `argparse` CLI commands plus a FastAPI v1 (`/v1/health`, `/v1/version`, `/v1/identify`, `/v1/ask`) that decodes images in memory, never persists them and bounds size and pixel count.
- **Consequences:** No hosted provider, no GPU and no approximate index are needed for the slice. Milestone 5 benchmarks encoders and unknown detection against this baseline; Milestone 6 must show dense or hybrid retrieval beats BM25 on a real question set; Milestone 8 may replace the template only with a verifier-backed generator.

## Part B — Open decisions requiring approval

| ID | Decision needed | Options | Recommendation | Decide by |
|---|---|---|---|---|
| D-Q1 | Final 20–30 identities from the 37 candidates | Chosen by licensed-data feasibility and visual separability | **Provisionally answered 2026-11-09 → D-017** (28 shortlisted, 9 reserve); final validation per identity at Gate B | Gate B (M5) |
| D-Q2 | Compute and spend: GPU access, rented-GPU budget, generator cost cap | Local GPU; rented GPU; CPU only | Deferred; CPU-only through M4; decide GPU access before the M5 benchmark and the cost cap before M8 | M5 (GPU), M8 (cap) |
| D-Q3 | Generator provider policy: may user images and questions be sent to a hosted VLM/LLM API? | Hosted allowed; local open-weights only; text-only (image never leaves host) | Deferred; M4 shipped the deterministic template (D-023), nothing leaves the host; settle the privacy policy first, then benchmark the permitted options in M8 | M8 |
| D-Q4 | Acceptance, latency, and cost thresholds in PROJECT_SPEC §4–5 | Keep; relax; tighten | Keep as provisional placeholders; the M4 baseline is recorded in reports/milestone_04_vertical_slice.md (CPU identify well under 1 s per request after model load); re-confirm at Gate B and each later gate | Gate B, then each gate |
| D-Q5 | Data sourcing policy | — | **Resolved 2026-11-09 → D-018 accepted** (Commons primary; public-domain, commercial-compatible permissive and reviewed reciprocal licenses; per-asset provenance, attribution and obligations mandatory; GFDL-only excluded initially; Flickr and GLDv2 conditional on D-Q15; no unauthorized scraping, no company data; no bulk collection authorized by the approval itself) | — |
| D-Q6 | EXIF GPS as a recognition prior | Never; opt-in; default on | Opt-in, stripped after use (D-009); not in the M4 baseline | M5 |
| D-Q7 | Deployment target | Local container; single VM; managed container service | Deferred; container stays cloud-agnostic; decide before hardening | M11 |
| D-Q8 | CI provider | — | **Resolved 2026-11-09 → D-021** (GitHub Actions, single Linux runner; workflow committed, first run pending push) | — |
| D-Q9 | Arabic content timeline | Post-MVP; in parallel with M6 | Post-MVP (readiness only) | — |
| D-Q10 | Multi-landmark image policy | — | **Resolved 2026-11-09 → D-015** | — |
| D-Q11 | Primary language | — | **Resolved 2026-11-09 → D-002 accepted** (Python 3.12+, 3.13 in use) | — |
| D-Q12 | Confirm the 12-milestone outline | — | **Resolved 2026-11-09 → D-014 accepted** | — |
| D-Q13 | HEIC input support | Required; optional; none | Optional, added at M10 if a permissively licensed decoder is confirmed | M10 |
| D-Q14 | Giza pyramid granularity | Three monument identities (accept low pairwise separability, rely on site-level fallback); two identities with Menkaure as a hard near-OOD case; one site-level identity for all three (would be a composite, contrary to D-015) | Still open. M4 evidence covers the Sphinx and the ambiguous `site_giza_necropolis` subset only (12 of 12 ambiguous test images ended as site-or-abstain); the three pyramids were not slice identities, so pairwise separability is unmeasured. Decide on M5 evidence with the pyramids in the benchmark set | M5 |
| D-Q15 | Legal reading: Flickr API storage terms vs a frozen dataset; share-alike effects of CC BY-SA on gallery embeddings and evidence thumbnails | Treat the CC license as the reuse grant and the API as discovery only; avoid Flickr; obtain counsel | No Flickr collection has happened. M4 used Commons only, with attribution text per record and the CC BY-SA note carried in the corpus and gallery artifacts; the written opinion on derived artifacts (embeddings, chunks) is still outstanding and blocks any public release of them | Before any Flickr collection and before M12 |
| D-Q16 | Freedom of panorama in Egypt for modern architecture (Grand Egyptian Museum, Bibliotheca Alexandrina, Cairo Tower, Baron Empain Palace, Montaza Palace) | Include; exclude modern buildings; include for research only | Legal check; if unresolved by Gate B, move the affected identities to reserve | Gate B (M5) |
| D-Q17 | GFDL-only Commons files | — | **Resolved 2026-11-09 → D-018** (excluded initially; revisit only with a legal reading) | — |
| D-Q18 | Code license for the repository (package metadata currently `LicenseRef-Proprietary`) | All rights reserved; permissive open source; source-available | Decide before the Milestone 12 release; keep the placeholder until then | M12 |
| D-Q19 | Human audit of the agent-labelled slice (D-022): all 423 admitted slice records were reviewed by the AI agent alone, contrary to protocol §3.3 (second labeller, κ ≥ 0.80) | Independent human relabelling of a 10% sample per identity with κ reported; full human re-review; accept agent labels for the slice only and require humans from M5 | Human 10% audit with κ before Gate B, and no slice label counts toward Gate B until it passes; contact sheets and `review.json` are the audit input | Gate B (M5) |

Milestone 2 outcome: D-Q1 provisionally answered (D-017); D-Q5 and D-Q17 resolved (D-018 accepted). Milestone 3 outcome: D-Q8 and D-Q11 resolved (D-021, D-002); D-Q18 opened. Milestone 4 outcome: D-022 and D-023 added (Provisional); D-Q3, D-Q4, D-Q14 and D-Q15 annotated with slice evidence, none resolved; D-Q19 opened. The small Milestone 4 collection ran under the milestone's own go-ahead (PROJECT_SPEC.md §8); D-Q16 is untouched because no modern building is in the slice. Deferred items (D-Q2, D-Q3, D-Q7) are decided at the milestone that first needs them, not earlier. When an item is resolved, its row is marked Resolved with the date and the outcome is recorded as a new D-number in Part A.
