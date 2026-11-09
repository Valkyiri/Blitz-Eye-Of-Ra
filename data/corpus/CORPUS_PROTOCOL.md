# Text Corpus Protocol — Blitz: Eye of Ra

Version `corpus-protocol-1.0` (Milestone 6, 2026-11-09). Governs how text evidence is sourced, stored, chunked,
checked and retrieved. The image dataset has its own protocol ([DATASET_PROTOCOL.md](DATASET_PROTOCOL.md));
the two share the license table (§2.1 there) and the fail-closed rule.

## 1. Coverage requirements

For every landmark that the slice serves, the corpus must be able to answer, with a quotable passage, at
least one question in each of these dimensions. The question set (`eval/questions-<version>.json`) exercises
each dimension and §6 measures it.

| Dimension | What a passage must state | Typical source |
|---|---|---|
| Identity | What the monument is (kind, dedication, defining features) | Wikipedia lead |
| Location | Site, city or region; relation to neighbouring monuments | Wikipedia lead, Wikidata (coordinates, located in) |
| History | Builder or commissioner, construction date or era, later events (restoration, relocation, reuse) | Wikipedia body, related articles |
| Visitor facts | Access, opening hours, tickets, what can be seen on site | Wikivoyage listing |
| Aliases | Historical names, other-language names, transliteration variants | Registry, Wikidata labels and aliases |

Dimensions a source does not cover are recorded as gaps in the milestone report; the corpus never fills a gap
with text from another monument or with unsourced sentences.

## 2. Eligible sources and licensing

1. A source is eligible only if its publisher declares a license that the license table maps to an admissible
   class (`public_domain`, `permissive`, `reciprocal`). The declaration is read from the publisher, not
   assumed: MediaWiki wikis are asked for `meta=siteinfo&siprop=rightsinfo` at build time and the declared deed
   URL must be one of the documented Creative Commons deeds; Wikidata's declaration must name CC0 for
   structured data. Anything else makes the source `ineligible` and the build records it without text.
2. Reciprocal sources (CC BY-SA) carry attribution per chunk and share-alike on derived corpus artifacts
   (D-Q15); attribution text travels inside every chunk and every `TextEvidence`.
3. Sources assessed and **not** ingested are listed in `sources.json` under `assessed_not_ingested` with the
   declared license, the robots policy read and the reason. On 2026-11-09: UNESCO World Heritage Centre pages
   (CC BY-SA 3.0 IGO, not a table row; open question D-Q21) and the Egyptian Ministry of Tourism and
   Antiquities site (no reuse grant, DATA_SOURCE_INVENTORY.md §2.5).
4. Access terms: MediaWiki API requests carry the project's descriptive User-Agent, run in series with a delay
   of at least 0.6 s and fetch whole pages once per build (Wikimedia Foundation User-Agent policy and API
   etiquette). The wikis' `robots.txt` disallows `/w/` for crawlers; the API is the documented programmatic
   access path and is used as such. Direct page fetches of other hosts must pass that host's `robots.txt`
   for this User-Agent before any request.

## 3. Source catalogue and scopes

`sources.json` lists, per registry landmark, the ordered sources with a `kind` (`wikipedia`, `wikivoyage`,
`wikidata`), a `locator` (page title or entity id; never a path) and a `scope`:

| Scope | Meaning | Treatment |
|---|---|---|
| `landmark` | The document is about the identity | Whole document (minus reference-like sections) |
| `site` | The document describes the physical site, which may hold a related monument | Whole document; chunks tagged `site`; the evidence layer raises `wider_scope_evidence` |
| `mention` | The document is about something else | Only paragraphs that name the landmark through a registry or Wikidata alias; chunks tagged `mention` |

Wikidata entities are fetched first for each landmark so their aliases are available when mention-scoped
documents are selected. Expansion path: add one block per shortlisted landmark (`data/landmarks.json`
identities) with its Wikidata entity, its main Wikipedia article, the Wikivoyage guide that lists it and the
related articles; rebuild with `build-corpus`; extend the question set with at least one question per
dimension; re-run `evaluate-retrieval`.

## 4. Provenance, chunking and identifiers

- Each document records title, canonical permalink with revision (`oldid`), publisher, license id and URL,
  attribution text, language (BCP-47), retrieval timestamp and kind. `doc_id` is `<prefix>:<title>@<revision>`.
- Text is NFC on disk and normalised only for matching (see `domain/text_normalization.py`). Reference-like
  sections (references, external links, see also, gallery, Wikivoyage's go next, connect, cope, stay safe,
  respect) are dropped.
- Chunks are paragraph-based, about 900 characters (never above 1400), never spanning two top-level sections
  once they hold 200 characters, and carry `section` (heading path), `scope`, `kind`, `lang`, `position`.
  `chunk_id` is `chk_` plus the first 12 hex digits of SHA-256 over `<doc_id>:<position>`, stable per
  revision.
- Wikidata statements are rendered as attributed sentences ("Wikidata records the height of … as 20.2
  metres") so structured facts are quotable with their entity revision; they are `kind: wikidata`.

## 5. Deduplication, conflicts and freshness

- Exact and near duplicates (word 5-gram Jaccard ≥ 0.8 after normalisation) are removed; the narrower scope
  wins, then input order. Removed chunks are listed in `corpus.json` under `duplicates`.
- Measurements (height, length, width) and construction dates are extracted heuristically; chunks of one
  landmark that disagree beyond 5 % (metres) or 100 years are listed under `conflicts`. At query time the
  evidence pack raises `conflicting_evidence` when two returned passages disagree. The detector is a warning,
  not an adjudication.
- `corpus.json` records every source with status `ok`, `unavailable` (fetch failed) or `ineligible` (license
  not admissible) and the error text. Unavailable sources are never replaced by other text; the CLI exits 1 so
  the gap is visible. `check-corpus --freshness` compares recorded revisions with the live wikis and lists
  stale documents without rewriting anything; a rebuild is an explicit, logged step.

## 6. Retrieval and evaluation

- `TextRetriever.search(query, landmark_ids, k)` is always filtered by landmark ids; the pipeline passes the
  identified landmark only. Variants: `bm25` (Milestone 4 baseline), `bm25_norm`, `bm25_alias`, `hybrid`
  (`adapters/retrievers.py`). The production choice is `EYE_OF_RA_TEXT_RETRIEVER` and is recorded in
  `/v1/version`.
- The question set is versioned, hashed into every report and written before retrieval tuning; its gold
  passages are chunk ids chosen by reading the corpus. Relevance labels are disclosed as agent-authored
  until an independent human judgement exists.
- Metrics: hit-based Recall@k and Recall@1, gold coverage, MRR, binary nDCG@k, contamination rate (returned
  passages of another landmark), false and true abstentions, provenance validity (every returned passage
  resolves to a recorded document with revision, valid permalink, admissible license and attribution), CPU
  latency p50/p95, with 95 % bootstrap intervals over questions. Modes: oracle landmark id, alias-detected
  ids, unfiltered, and predicted ids from the recognizer on a non-test split (the frozen test split and the
  reserved holdout are never used for this).

## 7. Safety

Retrieved text is data. It is quoted verbatim with its citation, never executed, never used as an instruction
to any component, and the deterministic template cannot be steered by it. Questions are NFC-normalised,
stripped of control characters, bounded in length (default 500 characters, HTTP 422 beyond) and used only as
search queries. Corpus files are validated fail-closed on load (unknown keys, control characters, invalid
URLs, inadmissible licenses, duplicate ids), and a missing or corrupt corpus makes the pipeline unavailable
(HTTP 503) rather than silently empty.
