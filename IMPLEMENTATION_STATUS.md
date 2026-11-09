# Blitz: Eye of Ra — Implementation Status

**Updated:** 2026-11-09 · **Current milestone:** 2 (Data feasibility and landmark taxonomy) — final-review corrections applied; metadata feasibility verified, usable-image sufficiency deferred to Gate B; **awaiting independent final approval** · **Next:** 3 (not started; Gate A pending)

## 1. Repository state (verified 2026-11-09)

- Working directory `E:\Blitz Eye Of Ra`; remote `origin` = `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git`.
- Branch `main` has one commit, `1379f30` ("docs: approve Eye of Ra milestone 1 architecture"), made by the repository owner; it contains the four Milestone 1 documents.
- Uncommitted: Milestone 2 files under `data/` and `reports/`, plus edits to `DECISIONS.md`, `PROJECT_SPEC.md` (acceptance wording for Milestones 2, 4, 5 and assumption A-4) and this file. No application code, dependencies, models, downloaded images, CI, or containers exist. Nothing from Milestone 2 has been committed or pushed.

## 2. Milestone tracker

Roadmap per D-014; deliverables and acceptance checks in PROJECT_SPEC.md §8. Evidence gates follow Milestones 3, 6, 9, 12; data gates A and B are defined in data/DATASET_PROTOCOL.md §6.

| # | Milestone | Status | Evidence |
|---|---|---|---|
| 1 | Architecture and specification | **Approved and committed** (`1379f30`) | PROJECT_SPEC.md, ARCHITECTURE.md, DECISIONS.md |
| 2 | Data feasibility and landmark taxonomy | Deliverables complete; metadata feasibility verified; usable-image sufficiency deferred to Gate B (M5) and the M4 real-data check; **awaiting independent final approval** | reports/milestone_02_review.md, reports/milestone_02_commons_probe.json, data/* |
| 3 | Engineering foundation (Gate 1) | Not started; blocked on Gate A | — |
| 4 | Thin end-to-end vertical slice (3–5 landmarks) | Not started | — |
| 5 | Visual recognition and unknown detection | Not started | — |
| 6 | Knowledge corpus and text retrieval (Gate 2) | Not started | — |
| 7 | Visual retrieval and multimodal evidence fusion | Not started | — |
| 8 | Grounded generation and citation verification | Not started | — |
| 9 | Research validation, ablations and benchmarking (Gate 3) | Not started | — |
| 10 | Versioned API and minimal demonstration UI | Not started | — |
| 11 | Security, reliability, performance and observability hardening | Not started | — |
| 12 | Release, reproducibility and portability (Gate 4) | Not started | — |

## 3. Milestone 2 results (2026-11-09)

- `data/landmarks.json`: provisional registry, 10 regions, 29 sites, 37 identities, 7 confusable groups; 26 shortlisted, 2 at risk, 9 reserve, 0 validated (D-017).
- `data/DATA_SOURCE_INVENTORY.md`: Wikimedia Commons verified as primary source (162 metadata requests; 1,788-file license sample, 0 NC/ND, 61% CC BY-SA); GLDv2, Flickr API and Open Images terms quoted; official and UNESCO sources not pursued; scraping rejected.
- `data/DATASET_PROTOCOL.md`: metadata-first collection, labelling guideline, source-grouped splits, deduplication and leakage assertions, distractor design, versioning, evaluation metrics with cluster bootstrap, Gate A and Gate B criteria.
- `data/manifest.schema.json`: JSON Schema (2020-12) with two record stages (metadata-only `candidate`, downloaded `admitted` with mandatory SHA-256, dimensions, MIME and normalized license), a closed license classification whose non-admissible classes can exist only as excluded candidates, a gallery restricted to admitted primary records with `certain` labels, registry-aware checks specified under `x-registry-validation`, and 4 valid plus 11 invalid documented synthetic examples.
- `reports/milestone_02_review.md`: findings, gaps, acceptance decision. `reports/milestone_02_commons_probe.json`: raw probe evidence.
- DECISIONS.md: D-017–D-020 added; D-Q1 provisionally answered; D-Q5 approved as D-018 at the final review (2026-11-09) and D-Q17 resolved by it; D-Q14–D-Q16 open.
- PROJECT_SPEC.md: Milestone 2, 4 and 5 acceptance wording and assumption A-4 aligned: metadata feasibility verified in M2, usable-image sufficiency verified at Gate B before benchmarking in M5, a small real dataset required for the M4 slice; data gates A and B referenced in §8.
- data/DATASET_PROTOCOL.md: license classification table (§2.1), candidate/admitted stages in the collection steps, Milestone 4 real-data check, two-layer manifest validation (§9).

## 4. Verification log

Checked in Milestone 2:
- Repository state via `git status` and `git log`.
- Wikimedia Commons API: category existence, direct and depth-1 file counts, 50-file license samples for all 37 candidates; category search for three mis-resolved names; parent categories of `Category:Shali`; 22 near-OOD categories. Serial requests with a descriptive User-Agent; metadata only.
- License statements fetched and quoted from the GLDv2 README, Flickr API Terms of Use, and Open Images facts page.
- Cross-reference check across the planning documents and the new data documents (every FR, NFR, AC, A, R, D, D-Q id resolves); working tree contains only the expected files.
- `landmarks.json`: parsed; every landmark's site, region and confusable-group reference resolves; site identity counts and site-level flags recomputed; selection counts match the summary; Commons category, counts and license sample match `reports/milestone_02_commons_probe.json` for all 37 identities.
- `manifest.schema.json` (staged redesign): valid against the JSON Schema Draft 2020-12 metaschema; all 4 documented valid examples accepted and all 11 documented invalid examples rejected for the intended reasons (admitted record without hash, dimensions or MIME; NC class on an admitted record; free-text license class; unknown license on a non-excluded record; probable label in gallery; candidate in gallery; candidate carrying an image id; admitted reciprocal record without review reference; distractor in gallery; primary without landmark id; unknown field). Run with `jsonschema` 4.25.0 already installed in the system Python; nothing was installed.

**Not** verified:
- No image was downloaded, labelled, or counted as usable; A-4 remains unverified for every identity until Gate B (and the M4 check for slice identities).
- No real manifest records exist, so the schema has only been exercised on its documented synthetic examples.
- The registry-aware validation layer (DATASET_PROTOCOL.md §9) is specified, not implemented; it is a Milestone 3 deliverable.
- Flickr counts, GLDv2 contents, official-source permissions, freedom-of-panorama rules, Arabic name review, coordinates.
- No acceptance criterion (AC-1..18) has been measured; no code, tests, or CI exist.

## 5. Blocked on

1. Independent final approval of Milestone 2 (reports/milestone_02_review.md §6).
2. Gate A for Milestone 3: owners and target dates for D-Q14 (Giza granularity), D-Q15 (Flickr terms and share-alike legal reading), D-Q16 (freedom of panorama for modern buildings). D-Q5 is approved (D-018); no bulk image collection is authorized until Milestone 4 starts.

Deferred and not blocking: D-Q2 (before M5), D-Q3 (before M8), D-Q7 (before M11). Resolved: D-Q5, D-Q10, D-Q12, D-Q17.

## 6. Milestone 3 entry conditions (not started)

- Gate A passed: registry, schema, protocol and sourcing policy approved.
- Then: repository layout, tooling, config, domain model and ports (including the manifest validator that enforces `manifest.schema.json`), CLI skeleton, boundary tests, CI.
