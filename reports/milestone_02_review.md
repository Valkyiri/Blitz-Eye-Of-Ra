# Milestone 2 Review — Data Feasibility and Landmark Taxonomy

**Date:** 2026-11-09 · **Reviewer status:** self-review by the implementing agent; final-review corrections applied 2026-11-09; **awaiting independent final approval** · **Evidence:** [milestone_02_commons_probe.json](milestone_02_commons_probe.json)

## 1. Scope and method

Milestone 2 had to establish a realistic, legally usable, reproducible dataset strategy without collecting data. Work performed:

- 162 serial metadata requests to the Wikimedia Commons API (category file counts, depth-1 subcategory counts, 50-file license samples, category search for mis-resolved names, parent-category check for Shali). No image bytes were downloaded.
- Three web pages fetched and quoted for license terms: Google Landmarks v2 README, Flickr API Terms of Use, Open Images facts page.
- Registry, manifest schema, source inventory and dataset protocol written from those results.
- Consistency checks run: registry fields compared with the probe evidence record by record; site, region and group references resolved; selection counts recomputed; schema validated against the metaschema and its documented examples; every requirement and decision id across all documents resolved.
- Final-review corrections (2026-11-09): manifest schema redesigned with metadata-only `candidate` and downloaded `admitted` stages, a closed license classification, a gallery rule and documented examples; license table and two-layer validation added to the protocol; Milestone 2, 4 and 5 acceptance wording reconciled; D-Q5 approved as D-018.

Nothing else was accessed: no company systems, no credentials, no bulk downloads, no Flickr API key.

## 2. Verified findings

| Finding | Evidence |
|---|---|
| All 37 candidates have a Wikimedia Commons category; 34 resolved on the first pass, 3 after correction (Sultan Hassan spelling variant, Little Temple of Abu Simbel parent, St. Catherine on Mount Sinai instead of a Kyiv monastery). | probe JSON `landmarks.*.resolved`, `via` |
| Raw availability (direct + depth-1 files): 26 candidates ≥ 400, 8 between 150 and 399, 3 below 150 (Menkaure 124, Red Pyramid 114, Cairo Tower 114). | inventory §3 |
| License sample of 1,788 files: 0 non-commercial or no-derivatives; 320 public domain, 361 CC BY, 1,089 CC BY-SA/GFDL (61%), 18 unreadable. | inventory §1, §5 |
| Author concentration: 11 candidates show ≤ 11 distinct authors in a 50-file sample (lowest: Unfinished Obelisk 6, Luxor Temple 8, GEM 8, Baron Empain 8). | inventory §3 |
| 22 near-OOD Commons categories verified with counts, ≈ 3,600 direct files in total. | inventory §4 |
| GLDv2: annotations CC BY 4.0; train images "CC-BY licenses without the NonDerivs (ND) restriction" (NC not excluded by that wording); index/test CC0 or PD; per-image licenses in `train_attribution.csv`. | inventory §2.2 |
| Flickr API: commercial key regime; caching "other than for reasonable periods" prohibited; photo reuse governed by each photo's CC license. | inventory §2.3 |
| Open Images: images "listed as having a CC BY 2.0 license" with an explicit no-warranty caveat; annotations CC BY 4.0. | inventory §2.4 |

## 3. Not verified (and therefore not claimed)

- The fraction of raw Commons files that are usable tourist-style photographs of the monument. The 30–50% figure in the registry is an estimate.
- Any per-identity minimum from DATASET_PROTOCOL.md §6; no image has been downloaded or labelled.
- Flickr image counts for any landmark.
- Egyptian freedom-of-panorama rules for modern buildings; share-alike implications for derived artifacts; GFDL-only handling.
- Arabic names in the registry (standard forms, not reviewed by a native speaker).
- Coordinates and Wikidata ids (deliberately omitted; to be resolved from Wikidata in Milestone 3).

## 4. Taxonomy and selection result

- Three-level hierarchy implemented with stable ids: 10 regions, 29 physical sites (4 with ≥ 2 identities and site-level metrics), 37 monument identities, 7 confusable groups with named near-OOD categories.
- **Shortlisted (26):** Khufu, Khafre, Great Sphinx, Djoser, Bent Pyramid, Karnak, Luxor Temple, Hatshepsut, Colossi of Memnon, Medinet Habu, Edfu, Kom Ombo, Dendera, Philae, Unfinished Obelisk, Abu Simbel Great Temple, Abu Simbel Nefertari Temple, Muhammad Ali Mosque, Sultan Hassan, Al-Azhar, Ibn Tulun, Baron Empain Palace, Qaitbay, Bibliotheca Alexandrina, Pompey's Pillar, Shali.
- **Shortlisted at risk (2):** Menkaure (Tier C, kept to avoid a hard near-OOD hole in the Giza group; D-Q14), Grand Egyptian Museum (author concentration, modern building; D-Q16).
- **Reserve (9):** Red Pyramid, Ramesseum, Khan el-Khalili, Hanging Church, Egyptian Museum (Tahrir), Cairo Tower, Montaza Palace, St. Catherine's Monastery, White Desert. Reserve Egyptian monuments double as near-OOD distractors.
- **Validated: 0.** Validation requires the Gate B audit on collected images.
- Composite panorama classes: none (D-015).

The shortlist of 28 sits inside the approved 20–30 range and leaves room to drop two at-risk identities without falling below 26.

## 5. Dataset risks and unresolved blockers

| # | Item | Severity | Owner / decision |
|---|---|---|---|
| 1 | Sourcing policy approved as D-018 (2026-11-09). The approval covers channels and license classes only; no bulk image collection is authorized before Milestone 4 starts. | Resolved | D-Q5 → D-018 |
| 2 | Giza pyramid granularity: three identities with low pairwise separability, or two plus a hard near-OOD case. | Shapes labelling and metrics | D-Q14 |
| 3 | Legal: Flickr API storage terms vs frozen dataset; share-alike effects on gallery embeddings and evidence thumbnails. | Blocks Flickr use; affects Commons use | D-Q15 |
| 4 | Legal: freedom of panorama for GEM, Bibliotheca Alexandrina, Cairo Tower, Baron Empain, Montaza. | Could remove up to 3 shortlisted identities | D-Q16 |
| 5 | GFDL-only files excluded initially under D-018. | Resolved | D-Q17 → D-018 |
| 6 | Usable yield unknown; Tier B identities (8) and the at-risk pair may fail Gate B minimums. | Could shrink the set toward 20 | Gate B audit |
| 7 | Few independent photographers for 11 identities; group-disjoint splits may not reach 8 groups. | Could fail Gate B | Supplement from Flickr or self-collection |
| 8 | Label noise in Commons categorization; artifact-heavy categories. | Labour | Manual labelling, allowlisted subcategories |

## 6. Acceptance decision

PROJECT_SPEC.md §8 acceptance check for Milestone 2: "Registry, inventory and protocol reviewed; metadata feasibility (source availability and license classes) verified per identity; usable-image sufficiency (A-4) explicitly deferred to Gate B rather than claimed."

| Criterion | Status |
|---|---|
| Registry drafted with stable ids and three-level hierarchy | Done, provisional (`data/landmarks.json`) |
| Source inventory with licensing evidence | Done; Commons verified, others classified by what was verified (`data/DATA_SOURCE_INVENTORY.md`) |
| Protocol for collection, labelling, splitting, leakage, evaluation, gates | Done (`data/DATASET_PROTOCOL.md`) |
| Manifest schema | Done (`data/manifest.schema.json`), staged design: metadata-only `candidate` records and downloaded `admitted` records (SHA-256, dimensions, MIME, normalized license mandatory); closed `license_class` enum with non-admissible classes confined to excluded candidates; `probable` labels and non-primary records refused from the gallery; registry-aware checks specified under `x-registry-validation`. Actual check: valid against the Draft 2020-12 metaschema; all 4 documented valid examples accepted and all 11 documented invalid examples rejected for the intended reasons (`jsonschema` 4.25.0 already present in the system Python; nothing installed). No real records exist yet; the registry-aware layer is a Milestone 3 deliverable. |
| Metadata feasibility verified per identity | **Satisfied** for all 37 candidates: Commons availability tiers and license classes from verified metadata. |
| Usable-image sufficiency (A-4) | **Not verified, by design.** Formally deferred to Gate B, the dataset gate before full benchmarking in Milestone 5, with per-identity minimums in DATASET_PROTOCOL.md §6; the Milestone 4 slice must run on a small real dataset meeting the M4 column. 9 identities moved to reserve on availability and distinctiveness grounds. |

**Decision: Milestone 2 deliverables complete; metadata feasibility verified; usable-image sufficiency not verified and formally deferred to Gate B. Status: awaiting independent final approval.** Data feasibility is established as *upper-bound availability with permissible licenses*. The sourcing policy is approved (D-018) but authorizes no collection by itself. Before collection starts, D-Q14–D-Q16 need owners; before any benchmark, Gate B must pass with the per-identity minimums unchanged.

## 7. Files produced

`data/landmarks.json`, `data/manifest.schema.json`, `data/DATA_SOURCE_INVENTORY.md`, `data/DATASET_PROTOCOL.md`, `reports/milestone_02_review.md`, `reports/milestone_02_commons_probe.json` (raw probe evidence, kept for traceability), plus updates to `DECISIONS.md`, `IMPLEMENTATION_STATUS.md` and the Milestone 2, 4, 5 acceptance wording and A-4 in `PROJECT_SPEC.md`.
