# Data Source Inventory — Milestone 2

**Status:** evidence gathered 2026-11-09, metadata only, no images downloaded · **Evidence file:** [reports/milestone_02_commons_probe.json](../reports/milestone_02_commons_probe.json) · **Registry:** [landmarks.json](landmarks.json) · **Protocol:** [DATASET_PROTOCOL.md](DATASET_PROTOCOL.md)

Publicly visible material is never treated as licensed for reuse. Every source below is classified by what was actually verified in this session and what remains an estimate.

## 1. What was verified, and how

| Check | Method | Result |
|---|---|---|
| Wikimedia Commons availability | MediaWiki API, 162 serial metadata requests at ~0.35 s spacing with a descriptive User-Agent; per candidate: direct file count, depth-1 subcategory file counts, 50-file license sample (`LicenseShortName`, `Artist`) | 37 of 37 categories resolved (3 after a fix-up pass); counts in §3 |
| Commons license mix | Same sample, classified into public domain / permissive / reciprocal / excluded / unknown | 1,788 files sampled: 320 public domain, 361 permissive, 1,089 reciprocal (61%), 0 excluded (NC/ND), 18 unreadable |
| Google Landmarks v2 terms | README fetched and quoted | §2.2 |
| Flickr API terms | Terms page fetched and quoted | §2.3 |
| Open Images terms | Facts page fetched and quoted | §2.4 |

**Not verified in this session:** Flickr image counts (API key required); any GLDv2 file (downloads need explicit approval); official Egyptian sources and the UNESCO gallery (not contacted or fetched); Places365 terms; the share of raw Commons files that are usable tourist-style photographs; a per-file license census (the sample is not a census); Egyptian freedom-of-panorama rules for modern buildings (D-Q16).

## 2. Source assessments

### 2.1 Wikimedia Commons — primary source (verified)

| Aspect | Finding |
|---|---|
| Access | `https://commons.wikimedia.org/w/api.php` (MediaWiki API, no key). Category enumeration via `categorymembers`; per-file metadata and original URL via `imageinfo` with `extmetadata`. Serial requests, descriptive User-Agent, no bulk mirroring. |
| License | Per file. Commons accepts only free licenses, and the 1,788-file sample contained no NC or ND license. Mix: 61% reciprocal (CC BY-SA 2.0–4.0, some GFDL), 20% permissive (CC BY), 18% public domain / CC0, 1% unreadable. |
| Commercial compatibility | Public domain, CC BY, and CC BY-SA permit commercial use. CC BY-SA adds share-alike obligations on adaptations and is admitted only with a license review reference; GFDL-only files are impractical for images and are excluded initially (D-018). |
| Attribution / share-alike | Attribution text (author, title, source URL, license) is required for every CC BY and CC BY-SA file and is recorded per record in the manifest (`attribution_text`, `obligations`). Share-alike is recorded as an obligation; its effect on derived artifacts (gallery embeddings, thumbnails shown as evidence) needs a legal reading (D-Q15). |
| Availability | Verified raw counts in §3: 26 candidates ≥ 400 raw files, 8 between 150 and 399, 3 below 150. Raw files include non-photographs, artifacts, maps, historic images and duplicates. **Estimate, not verified:** 30–50% usable after filtering. |
| Diversity | Viewpoint and lighting variety is generally good for major temples; author diversity is uneven: 11 candidates show ≤ 11 distinct authors in a 50-file sample (Luxor Temple 8, Unfinished Obelisk 6, GEM 8, Baron Empain 8), which limits the number of independent source groups for group-disjoint splits. |
| Limitations and risks | Category trees are inconsistent (deep for Karnak, shallow for Dahshur); several categories are dominated by non-building content (Egyptian Museum artifacts, St. Catherine manuscripts); historic engravings and pre-1950 photographs inflate public-domain shares (Pompey's Pillar); 18 unreadable license strings must be resolved or excluded; author names need normalization for grouping. |

### 2.2 Google Landmarks Dataset v2 — index and cross-check only (terms verified, data not accessed)

| Aspect | Finding |
|---|---|
| Access | GitHub `cvdfoundation/google-landmark`; CSV metadata and image TARs hosted on Google Cloud Storage. **No file was downloaded**; a download requires explicit approval and the CSVs are large. |
| License (quoted) | "The annotations are licensed by Google under CC BY 4.0 license." Images: "publicly available on the web, and may have different licenses"; "Google does not own their copyright." Train: "All images in the `train` set have CC-BY licenses without the NonDerivs (ND) restriction." Index and test: "CC-0 or Public Domain licenses." |
| Commercial compatibility | Train-set wording does not exclude NC variants, so each image's license in `train_attribution.csv` (fields id, url, author, license, title) must be read; only CC BY / CC BY-SA / CC0 / PD rows are admissible. |
| Attribution | Per image from `train_attribution.csv`. |
| Availability | Unknown for Egyptian landmarks until the label-to-category file (`train_label_to_category.csv`, Wikimedia category URLs) is read. The dataset is a labeled index over web images with Wikimedia-defined classes; overlap with Commons is expected, so it adds labels more than new pixels. |
| Risks | Known label noise; duplicates against Commons; image URLs may be dead; download approval and storage needed. Use limited to cross-checking category choices and, if approved, supplementing Tier B/C identities. |

### 2.3 Flickr CC-licensed photos via the Flickr API — conditional (terms verified, counts not verified)

| Aspect | Finding |
|---|---|
| Access | `flickr.photos.search` with a `license` filter; API key required (none used). Counts for Egyptian landmarks were therefore **not verified**. |
| API terms (quoted) | "If the primary purpose of your application is to derive revenue, it is considered a commercial application" → commercial key via a separate application, fees possible. Caching: "Cache or store any Flickr user photos other than for reasonable periods" is prohibited; removed or privatized photos must be purged. "Flickr user photos are owned by the users (the photographers)"; for commercial use "the photos must be marked with a Creative Commons license that allows for such use." Required notice: "This product uses the Flickr API but is not endorsed or certified by SmugMug, Inc." |
| Commercial compatibility | The CC license on each photo governs reuse of the photo; the API terms govern discovery and storage through the API. The storage restriction conflicts with keeping a frozen dataset unless the photo's own CC license is treated as the reuse grant and the API is used for discovery only. This tension is a legal question (D-Q15). |
| Attribution / share-alike | Per photo per CC license; photographer and photo URL recorded. Only CC BY, CC BY-SA, CC0, PDM admissible; NC and ND excluded. |
| Availability | Not verified. Expected to be the best source of tourist-style, recent, varied photos, which Commons under-represents. |
| Risks | API terms on storage; key type; photos may be deleted or relicensed (CC licenses are irrevocable, but verification of the license at capture time must be recorded); privacy of depicted people. |

### 2.4 Open Images — far-OOD distractor candidate (terms verified)

| Aspect | Finding |
|---|---|
| Access | `storage.googleapis.com/openimages/web/` CSV lists; images fetched by URL. Not downloaded. |
| License (quoted) | "The annotations are licensed by Google LLC under CC BY 4.0 license." "The images are listed as having a CC BY 2.0 license." Caveat: "we make no representations or warranties regarding the license status of each image" and users should "verify the license for each image yourself." |
| Use | Candidate for far-OOD images (generic scenes, food, interiors) with per-image license verification. Host not stated on the page; the two example credits link to Flickr profiles. |
| Risks | Per-image verification burden; images with identifiable people must be avoided for the project's privacy stance. Commons generic categories are the simpler first choice (§2.8). |

### 2.5 Official Egyptian sources — not usable without written permission (not pursued)

Ministry of Tourism and Antiquities, Supreme Council of Antiquities, museum and site websites publish photographs with no reuse license stated. Default assumption: all rights reserved. Not fetched or contacted in Milestone 2. Usable only after written permission naming the images and permitted uses; recorded as `source: other` with the permission reference if that ever happens.

### 2.6 UNESCO World Heritage Centre gallery — unverified

Per-image licenses vary (some CC BY-SA IGO, many reserved). Not fetched. Low priority: small volume, often professional rather than tourist viewpoints.

### 2.7 Self-collected photographs — recommended supplement

Photographs taken by the project team are owned outright and can be licensed to the project. Not yet inventoried; availability unknown. Highest value for the test split (true tourist conditions: phones, crowds, selfies, night) and for Tier B/C identities. Captured GPS is stripped before storage; capture date is kept for session grouping.

### 2.8 Generic Commons categories — far-OOD first choice

Commons categories unrelated to landmarks (food, vehicles, interiors, animals, documents) offer license-verified far-OOD images through the same API path as §2.1. Specific categories are chosen at collection time under the protocol's far-OOD rules; counts were not probed in Milestone 2.

### 2.9 Rejected channels

Scraping travel sites, social media, search-engine image results, or stock sites: terms of service forbid it or the license is unknowable. Places365: terms not verified and widely described as research-restricted; not evaluated.

## 3. Verified Commons availability per candidate

Raw = direct files + files in depth-1 subcategories (unfiltered). Tier: A ≥ 400, B 150–399, C < 150. License columns are counts in the 50-file sample (fewer where the category has fewer direct files): PD = public domain / CC0, Perm = CC BY, Recip = CC BY-SA / GFDL, Excl = NC/ND, Unk = unreadable. Authors = distinct `Artist` values in the sample.

| Identity | Commons category | Direct | Subcats | Depth-1 | Raw | Tier | n | PD | Perm | Recip | Excl | Unk | Authors |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| lm_khufu_pyramid | Great Pyramid of Giza | 192 | 14 | 891 | 1083 | A | 50 | 8 | 15 | 26 | 0 | 1 | 34 |
| lm_khafre_pyramid | Pyramid of Khafra | 183 | 9 | 477 | 660 | A | 50 | 3 | 22 | 25 | 0 | 0 | 32 |
| lm_menkaure_pyramid | Pyramid of Menkaure | 87 | 3 | 37 | 124 | C | 50 | 6 | 17 | 27 | 0 | 0 | 35 |
| lm_great_sphinx | Great Sphinx of Giza | 90 | 15 | 904 | 994 | A | 50 | 13 | 2 | 34 | 0 | 1 | 33 |
| lm_djoser_step_pyramid | Pyramid of Djoser | 200 | 5 | 161 | 361 | B | 50 | 14 | 4 | 31 | 0 | 1 | 29 |
| lm_bent_pyramid | Bent Pyramid | 135 | 4 | 87 | 222 | B | 50 | 1 | 18 | 31 | 0 | 0 | 24 |
| lm_red_pyramid | Red Pyramid | 84 | 1 | 30 | 114 | C | 50 | 2 | 13 | 35 | 0 | 0 | 24 |
| lm_karnak_temple | Karnak | 78 | 2 | 491 | 569 | A | 50 | 8 | 25 | 15 | 0 | 2 | 24 |
| lm_luxor_temple | Luxor Temple | 855 | 20 | 1733 | 2588 | A | 50 | 4 | 1 | 44 | 0 | 1 | 8 |
| lm_hatshepsut_temple | Mortuary Temple of Hatshepsut | 857 | 20 | 2200 | 3057 | A | 50 | 7 | 4 | 38 | 0 | 1 | 11 |
| lm_colossi_of_memnon | Colossi of Memnon | 319 | 4 | 219 | 538 | A | 50 | 0 | 14 | 36 | 0 | 0 | 18 |
| lm_medinet_habu | Medinet Habu | 32 | 3 | 607 | 639 | A | 32 | 0 | 9 | 23 | 0 | 0 | 9 |
| lm_ramesseum | Ramesseum | 472 | 13 | 449 | 921 | A | 50 | 2 | 25 | 23 | 0 | 0 | 16 |
| lm_edfu_temple | Edfu Temple | 339 | 17 | 1490 | 1829 | A | 50 | 13 | 1 | 36 | 0 | 0 | 15 |
| lm_kom_ombo_temple | Temple of Kom Ombo | 717 | 17 | 1029 | 1746 | A | 50 | 4 | 1 | 45 | 0 | 0 | 11 |
| lm_dendera_temple | Dendera Temple complex | 335 | 11 | 450 | 785 | A | 50 | 6 | 16 | 28 | 0 | 0 | 13 |
| lm_philae_isis_temple | Philae | 178 | 19 | 1250 | 1428 | A | 50 | 7 | 7 | 32 | 0 | 4 | 14 |
| lm_unfinished_obelisk | Unfinished obelisk in Aswan | 182 | 1 | 29 | 211 | B | 50 | 2 | 37 | 11 | 0 | 0 | 6 |
| lm_abu_simbel_great_temple | Great Temple of Abu Simbel | 245 | 5 | 829 | 1074 | A | 50 | 14 | 3 | 31 | 0 | 2 | 19 |
| lm_abu_simbel_nefertari_temple | Little Temple of Abu Simbel | 215 | 6 | 430 | 645 | A | 50 | 8 | 4 | 38 | 0 | 0 | 17 |
| lm_muhammad_ali_mosque | Muhammad Ali Mosque | 108 | 5 | 547 | 655 | A | 50 | 36 | 1 | 13 | 0 | 0 | 11 |
| lm_sultan_hassan_mosque | Mosque-Madrasa of Sultan Hassan | 87 | 6 | 319 | 406 | A | 50 | 32 | 3 | 15 | 0 | 0 | 20 |
| lm_al_azhar_mosque | Al-Azhar Mosque | 335 | 17 | 342 | 677 | A | 50 | 1 | 4 | 45 | 0 | 0 | 14 |
| lm_ibn_tulun_mosque | Mosque of Ibn Tulun | 243 | 9 | 455 | 698 | A | 50 | 32 | 0 | 18 | 0 | 0 | 10 |
| lm_khan_el_khalili | Khan el-Khalili | 184 | 8 | 151 | 335 | B | 50 | 2 | 6 | 41 | 0 | 1 | 25 |
| lm_hanging_church | Hanging Church | 98 | 4 | 192 | 290 | B | 50 | 1 | 7 | 42 | 0 | 0 | 15 |
| lm_egyptian_museum | Egyptian Museum (Cairo) | 45 | 11 | 487 | 532 | A* | 45 | 24 | 4 | 16 | 0 | 1 | 16 |
| lm_grand_egyptian_museum | Grand Egyptian Museum | 360 | 11 | 265 | 625 | A* | 50 | 7 | 3 | 40 | 0 | 0 | 8 |
| lm_cairo_tower | Cairo Tower | 21 | 4 | 93 | 114 | C | 21 | 0 | 0 | 21 | 0 | 0 | 17 |
| lm_baron_empain_palace | Baron Empain Palace | 232 | 0 | 0 | 232 | B | 50 | 0 | 29 | 21 | 0 | 0 | 8 |
| lm_qaitbay_citadel | Citadel of Qaitbay | 254 | 8 | 823 | 1077 | A | 50 | 1 | 1 | 48 | 0 | 0 | 24 |
| lm_bibliotheca_alexandrina | Bibliotheca Alexandrina | 130 | 13 | 650 | 780 | A | 50 | 3 | 9 | 38 | 0 | 0 | 26 |
| lm_pompeys_pillar | Pompey's Pillar, Alexandria | 152 | 2 | 85 | 237 | B | 50 | 33 | 3 | 11 | 0 | 3 | 21 |
| lm_montaza_palace | Montaza Palace | 183 | 8 | 373 | 556 | A | 50 | 1 | 13 | 36 | 0 | 0 | 22 |
| lm_st_catherine_monastery | Saint Catherine Monastery, Mount Sinai | 40 | 6 | 463 | 503 | A* | 40 | 0 | 3 | 37 | 0 | 0 | 11 |
| lm_shali_fortress | Shali | 477 | 3 | 356 | 833 | A | 50 | 22 | 18 | 10 | 0 | 0 | 10 |
| lm_white_desert | White Desert, Egypt | 155 | 1 | 48 | 203 | B | 50 | 3 | 19 | 28 | 0 | 0 | 23 |

A* = nominal Tier A inflated by non-building content (artifacts, manuscripts); building-photo yield unknown.

## 4. Verified near-OOD distractor categories (Commons, direct files)

| Category | Direct files | Role |
|---|---|---|
| Al-Rifa'i Mosque | 56 | Adjacent to Sultan Hassan; hardest mosque confuser |
| Al-Hakim Mosque | 58 | Fatimid mosque, Cairo |
| Al-Hussein Mosque | 7 | Cairo; too few files alone |
| Meidum Pyramid | 78 | Egyptian pyramid outside the set |
| Pyramid of Unas | 109 | Saqqara pyramid outside the set |
| Red Pyramid, Ramesseum (reserve identities) | 84, 472 | In-reserve Egyptian monuments used as near-OOD while excluded |
| Esna Temple | 97 | Ptolemaic/Roman temple outside the set |
| Temple of Kalabsha | 225 | Nubian temple outside the set |
| Temple of Seti I in Abydos | 105 | New Kingdom temple outside the set |
| Deir el-Medina | 260 | Theban site outside the set |
| Pyramids of Meroe | 233 | Sudanese pyramids |
| Pirámide del Sol | 420 | Teotihuacan |
| Luxor Resort & Casino | 27 | Las Vegas pyramid and sphinx replica |
| Al Khazneh | 181 | Petra |
| Baalbek | 159 | Roman temple columns |
| Parthenon | 182 | Classical columns |
| Persepolis | 125 | Ancient columns and reliefs |
| Hagia Sophia | 125 | Domes and minarets |
| Sultan Ahmed I Mosque | 115 | Ottoman mosque, Istanbul |
| Sheikh Zayed Mosque | 89 | Modern mosque |
| Taj Mahal | 159 | Domed monument |
| Angkor Wat | 754 | Temple complex |

Sum of direct files ≈ 3,600 before filtering; the protocol's near-OOD minimum (200) is reachable from these alone.

## 5. License findings and policy implications

- **Reciprocal dominance.** 61% of sampled Commons files are CC BY-SA or GFDL. The corpus and gallery will therefore be reciprocal-heavy; attribution text must be generated per file, and share-alike effects on derived artifacts need a legal reading (D-Q15).
- **No excluded classes observed.** 0 of 1,788 sampled files carried NC or ND terms, consistent with Commons policy; the per-file check at collection still runs (NFR-11).
- **Unknown strings.** 18 of 1,788 sample entries had no readable `LicenseShortName`; such files are `excluded` with `license_unverified` unless resolved manually.
- **GFDL-only.** Excluded initially under D-018 (resolves D-Q17): the license requires reproducing the full text with each copy, impractical for image evidence.
- **Modern architecture.** Bibliotheca Alexandrina (2002), Grand Egyptian Museum (2020s), Cairo Tower (1961), Baron Empain Palace (1911) and Montaza Palace involve architectural copyright; whether Egyptian freedom-of-panorama rules cover commercial reuse of photographs was not verified (D-Q16). Ancient monuments raise no such issue.
- **Historic images.** High public-domain shares (Pompey's Pillar 33/50, Muhammad Ali 36/50, Ibn Tulun 32/50) signal many pre-1950 photographs and engravings; the protocol excludes them (`historic_pre_1950`) from gallery and test.

## 6. Risks summary

| Risk | Evidence | Mitigation in protocol |
|---|---|---|
| Usable yield far below raw counts | Artifact- and manuscript-heavy categories; historic images | Yield audit per identity at Gate B; Tier B/C need a second source or drop |
| Few independent photographers | 11 identities with ≤ 11 authors per 50 | Group-disjoint splits with minimum group counts; Flickr or self-collected supplements |
| Giza pyramid granularity | Low pairwise distinctiveness; Menkaure Tier C | D-Q14; site-level fallback (D-005) |
| Legal: share-alike, Flickr storage terms, freedom of panorama | §2.1, §2.3, §5 | D-Q15 and D-Q16 before collection of affected items; GFDL-only settled by D-018 |
| Label noise in categories | Commons categorization is crowd-sourced | Manual labelling of every admitted image; double-labelling sample |
