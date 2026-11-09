# Milestone 6 — Text Corpus, Retrieval Quality and Evidence Grounding

Date: 2026-11-09. Base commit `d6ceec1` (Milestone 5 complete, CI green); this milestone's changes were committed
on `main` on 2026-11-10 as `feat: complete milestone 6 text corpus and retrieval` after independent source and targeted test review. Author of the work and of this report: the AI agent (Claude), on the owner's
Milestone 6 brief. Every number below comes from commands run in this session; the commands are named.

> **Gate B remains OPEN.** Dataset 0.2.0 still fails three gallery-concentration requirements (Sphinx
> 23/55 = 41.8 %, Hatshepsut 38/57 = 66.7 %, Abu Simbel 34/58 = 58.6 % above the 40 % cap) and the
> independent human label audit has not been performed (`gate-b` reports 4 gaps; D-026, D-Q19). Nothing in
> this milestone changes those facts. Progress on text retrieval does not imply that Gate B has passed, and
> the image evaluation splits were not touched: the frozen test split and the reserved holdout were never
> read by any Milestone 6 command; the only images used were the 63 `val` images of the slice landmarks for
> the AC-7 "predicted id" condition.

## 1. Corpus inventory, coverage, licenses and provenance

**Corpus `data/corpus/slice-0.2.0/`** (built 2026-11-09 20:51:51 UTC by `eye-of-ra build-corpus`):
205 chunks from 20 documents for the four slice landmarks; `chunks.jsonl` SHA-256 `bcc7e2209b122e12…`.
Chunk length 166–1379 characters (median 824). Scopes: 84 landmark, 69 site, 52 mention. Duplicates
removed: 0. Conflicts recorded: 12 (heuristic, §5). Alias table: 147 aliases (136 registry, 11 Wikidata; 44
in Arabic). Licenses: 201 chunks CC BY-SA 4.0 (Wikipedia, Wikivoyage; attribution per chunk, share-alike on
derived artifacts, D-Q15), 4 chunks CC0 1.0 (Wikidata structured statements). Every chunk carries its
document's permalink with revision, publisher, license, attribution text, `lang`, section path and scope.

| Landmark | Source | Kind | Scope | Revision | Chunks |
|---|---|---|---|---|---|
| lm_great_sphinx | The Great Sphinx (Q130958) | wikidata | landmark | 2563567121 | 1 |
| lm_great_sphinx | Great Sphinx of Giza | wikipedia | landmark | 1383390047 | 34 |
| lm_great_sphinx | Dream Stele | wikipedia | mention | 1375939109 | 3 |
| lm_great_sphinx | Giza pyramid complex | wikipedia | mention | 1378290137 | 6 |
| lm_great_sphinx | Cairo/Giza | wikivoyage | mention | 5396337 | 10 |
| lm_hatshepsut_temple | mortuary temple of Hatshepsut (Q660692) | wikidata | landmark | 2550115718 | 1 |
| lm_hatshepsut_temple | Mortuary temple of Hatshepsut | wikipedia | landmark | 1376924354 | 33 |
| lm_hatshepsut_temple | Deir el-Bahari | wikipedia | mention | 1375857320 | 12 |
| lm_hatshepsut_temple | Hatshepsut | wikipedia | mention | 1378704249 | 4 |
| lm_hatshepsut_temple | Luxor/West Bank | wikivoyage | mention | 5409938 | 4 |
| lm_abu_simbel_great_temple | Abu Simbel (Q134140) | wikidata | site | 2566065082 | 1 |
| lm_abu_simbel_great_temple | Abu Simbel | wikipedia | site | 1383453582 | 55 |
| lm_abu_simbel_great_temple | Abu Simbel | wikivoyage | site | 5424427 | 13 |
| lm_abu_simbel_great_temple | International Campaign to Save the Monuments of Nubia | wikipedia | mention | 1377298310 | 8 |
| lm_abu_simbel_great_temple | Ramesses II | wikipedia | mention | 1384515902 | 1 |
| lm_qaitbay_citadel | Citadel of Qaitbay (Q1938065) | wikidata | landmark | 2541791577 | 1 |
| lm_qaitbay_citadel | Citadel of Qaitbay | wikipedia | landmark | 1378664517 | 14 |
| lm_qaitbay_citadel | Lighthouse of Alexandria | wikipedia | mention | 1379999225 | 1 |
| lm_qaitbay_citadel | Qaitbay | wikipedia | mention | 1384654219 | 1 |
| lm_qaitbay_citadel | Alexandria | wikivoyage | mention | 5423927 | 2 |

**Coverage by dimension** (data/corpus/CORPUS_PROTOCOL.md §1). Identity, location and history are covered for
all four landmarks by the Wikipedia article plus Wikidata coordinates and "located in" statements. Visitor
facts come from Wikivoyage listings: hours and transport for the Citadel of Qaitbay, ticket price for
Hatshepsut's temple, hours, transport and season for Abu Simbel, access and gates for the Sphinx. Verified
gaps: opening hours of Hatshepsut's temple, ticket price of the Citadel of Qaitbay, dimensions and weight
of the Sphinx beyond its length, height and width. Nothing was substituted for a gap.

**Licensing basis.** The license of each wiki is read from its own `rightsinfo` declaration at build time
(`https://creativecommons.org/licenses/by-sa/4.0/deed.en` for English Wikipedia and English Wikivoyage on
2026-11-09), mapped to the term `CC BY-SA 4.0` and classified by the protocol's license table (version
2026-11-09.1) as reciprocal; Wikidata's declaration names CC0 for structured data. An unmapped declaration
makes the source `ineligible`. Wikivoyage's and Wikidata's rights pages were not assumed from memory: the
declarations were fetched (`meta=siteinfo&siprop=rightsinfo`) and are recorded in `sources.json`.

**Assessed and not ingested** (`data/corpus/sources.json` → `assessed_not_ingested`):

- UNESCO World Heritage Centre (Memphis, Thebes, Nubian Monuments pages): `robots.txt` allows access; the
  disclaimer page states CC BY-SA 3.0 IGO for content marked © UNESCO. `CC BY-SA 3.0 IGO` is not a row of
  the license table, which fails closed; a reviewer decision is required (D-Q21). The property pages are also
  site-wide (the Memphis page names the Sphinx once).
- Egyptian Ministry of Tourism and Antiquities (egymonuments.gov.eg): no reuse license found; the Milestone 2
  inventory (§2.5) already records official Egyptian sources as unusable without written permission. Not
  fetched.

**Access terms.** All requests went through the MediaWiki API with the project's descriptive User-Agent, in
series, with a 0.6 s delay, about 30 requests for the whole build (Wikimedia Foundation User-Agent policy;
API etiquette, both read on 2026-11-09). The wikis' `robots.txt` disallows `/w/` for crawlers; the API is the
documented programmatic access path and is used as such. This is recorded in CORPUS_PROTOCOL.md §2.

## 2. Source-selection and ingestion methodology

1. **Catalogue.** `data/corpus/sources.json` lists per landmark the Wikidata entity, the main Wikipedia article,
   the Wikivoyage guide that lists the monument and related Wikipedia articles, each with a `scope`:
   `landmark` (whole document), `site` (whole document about a site that holds a related monument; chunks are
   tagged and the evidence layer warns), `mention` (only units naming the landmark through a registry or
   Wikidata alias are kept). Expansion path for the other shortlisted landmarks: one catalogue block per
   registry identity, rebuild, extend the question set (CORPUS_PROTOCOL.md §3).
2. **Aliases first.** Wikidata entities are fetched before any mention-scoped document so their labels and
   aliases (English and Arabic) are available for paragraph selection. The registry gained 20 retrieval
   aliases across the four landmarks (for example `Temple of Hatshepsut`, `Qaitbay Citadel`, `Abu Simbel`);
   `validate-registry` still passes.
3. **Heading exclusion.** In site- and mention-scoped documents, units whose section heading names another
   registry landmark are dropped (`Description/Small Temple` of the Abu Simbel article belongs to
   `lm_abu_simbel_nefertari_temple`; it is excluded from the Great Temple's evidence).
4. **Chunking.** Units are the document's lines (paragraphs, list items, guide listings); units above 1400
   characters are split at sentence boundaries; chunks are built to about 900 characters, never above 1400,
   never spanning two sections once they hold 200 characters; reference-like sections and Wikivoyage's
   boilerplate sections are skipped. Chunk ids are `chk_` + SHA-256(`doc_id:position`)[:12].
5. **De-duplication and conflicts.** Word 5-gram Jaccard ≥ 0.8 after normalisation (none found in this
   corpus); measurement and construction-date claims are extracted with regular expressions and chunks of
   one landmark that disagree beyond 5 % or 100 years are listed in `corpus.json` (§5).
6. **Statuses and freshness.** Every source is recorded with `ok`, `unavailable` or `ineligible` and the error
   text; the CLI exits 1 when a source is unavailable so the gap is visible. `check-corpus --freshness`
   compares recorded revisions with the live wikis and only reports; rebuilding is an explicit step.
7. **Validation.** `read_corpus` fails closed on missing files, malformed lines, unknown keys, control
   characters, invalid URLs, inadmissible licenses and duplicate ids; `check-corpus` cross-checks chunk
   documents against `corpus.json` and gold passages of a question set (`RESULT: OK` on 2026-11-09).

The Milestone 4/5 corpus in `data/corpus/slice-0.1.0/` is untouched. The `slice-0.2.0` directory, which held a
byte-identical copy of it with `slice_id: slice-0.1.0`, now holds the Milestone 6 corpus with the correct id.

## 3. Baseline versus improved retrieval

Command: `eye-of-ra evaluate-retrieval --predicted-split val --out artifacts/slice-0.2.0/retrieval_eval.json`
(copied to `reports/milestone_06_retrieval_eval.json`; question set SHA-256 `c6e760d05ca286af…`, k = 5, 1000
bootstrap resamples over questions, seed 20261109). Oracle mode, 79 answerable questions:

| Variant | Recall@5 [95 % CI] | Recall@1 | MRR | nDCG@5 | Gold coverage@5 | Paired vs `bm25` (wins/losses; Δ Recall@5 [CI]) | p95 latency |
|---|---|---|---|---|---|---|---|
| `bm25` (M4 baseline) | 0.797 [0.709, 0.873] | 0.443 | 0.588 | 0.560 | 0.661 | — | 0.96 ms |
| `bm25_norm` | 0.835 [0.760, 0.911] | 0.481 | 0.631 | 0.593 | 0.687 | +5/−2; +0.038 [−0.025, 0.101] | 0.63 ms |
| `bm25_scoped` | 0.823 [0.734, 0.899] | 0.519 | 0.648 | 0.595 | 0.680 | +5/−3; +0.025 [−0.038, 0.101] | 0.89 ms |
| `bm25_alias` | 0.835 [0.747, 0.911] | 0.532 | 0.661 | 0.601 | 0.684 | +6/−3; +0.038 [−0.038, 0.114] | 0.89 ms |
| `char_ngram` | 0.848 [0.760, 0.924] | 0.481 | 0.635 | 0.599 | 0.698 | +8/−4; +0.051 [−0.038, 0.139] | 0.90 ms |
| **`hybrid`** | **0.861 [0.772, 0.937]** | **0.557** | **0.678** | **0.628** | **0.721** | +8/−3; +0.063 [−0.013, 0.152] | 3.06 ms |

Variants (`adapters/retrievers.py`): `bm25_norm` adds Unicode normalisation, diacritic folding, Arabic letter
normalisation, apostrophe joining and plural stemming; `bm25_scoped` computes IDF and length statistics inside
the landmark filter; `bm25_alias` adds alias expansion **only as a fallback** when the plain query matches
nothing; `char_ngram` is TF-IDF over padded character 3- and 4-grams; `hybrid` is reciprocal-rank fusion
(K = 60) of `bm25_alias` and `char_ngram`. No variant needs model weights or network access.

Other modes (hybrid / baseline): `detected` (landmarks named in the question, else all) 0.835 / 0.785;
`unfiltered` (no landmark filter) 0.835 / 0.785 with contamination 0.114 / 0.091; `predicted` (recognizer
decisions on the 63 `val` images of the slice landmarks: 58 identified correctly, 0 wrong, 5 unknown; 1240
question–image pairs) 0.800 [0.776, 0.822] / 0.741 [0.716, 0.765], paired Δ +0.059 [0.041, 0.077] with
114 wins and 41 losses. In the predicted condition an `unknown` decision counts as an abstention (109 of the
1240 pairs for every normalised variant; `bm25` adds 44 more because it finds nothing for Arabic questions).

**Negative result, disclosed.** The first design expanded every query with the aliases of the searched
landmarks unconditionally. It scored Recall@5 0.595 in oracle mode and contamination 0.73 unfiltered, because
the query is flooded with landmark-name terms and name-heavy passages win. It was replaced by fallback-only
expansion and by scoped IDF after that run. This redesign used the same question set that §3 reports, so the
set is a development set for the lexical variants, not an independent test set (§4).

**Decision (D-028, Provisional).** `hybrid` is the production retriever (`EYE_OF_RA_TEXT_RETRIEVER`, default
`hybrid`, shown in `/v1/version`). It is better than the baseline on every metric in every mode and wins the
paired comparison 8 to 3, but the oracle interval of the difference includes zero on 79 questions; the
predicted-condition difference does not. The baseline stays selectable (`EYE_OF_RA_TEXT_RETRIEVER=bm25`).

**Dense retrieval** was not implemented. Seven of the eleven remaining `hybrid` misses are lexical gaps (§5),
which is the case for a dense retriever, but it needs a new dependency (`sentence-transformers` or
`transformers`) and a model download (about 130 MB for `bge-small-en-v1.5`, about 470 MB for
`multilingual-e5-small`), neither of which the Milestone 6 brief or CLAUDE.md authorises outright (D-016,
"avoid unnecessary model dependencies"). The evidence and the cost are recorded in D-Q22 for a decision.

## 4. Evaluation set design and limitations

`data/corpus/eval/questions-0.1.0.json`: 90 questions, 79 answerable with gold chunk ids, 11 expecting
abstention; 21 Sphinx, 22 Hatshepsut, 24 Abu Simbel, 20 Qaitbay, 3 without a landmark; 4 in Arabic script.
Categories: history 33, visitor 11, unsupported 11, alias 10, description 6, identity 4, location 4,
premise 4, ambiguous 4, conflict 3. Each answerable question lists the chunk ids whose text states the
answer; every gold id exists in the corpus (`check-corpus --questions`).

Design: one question per coverage dimension and landmark at least, plus aliases and transliteration variants
(`Qait Bey`, `Djeser-Djeseru`, `Abu al-Hawl`, Arabic script), related monuments as difficult negatives (Pyramid
of Khafre, Temple of Mentuhotep II, Small Temple of Nefertari, Lighthouse of Alexandria), incorrect premises
(Napoleon's cannons, Hatshepsut's temple "inside Karnak", Abu Simbel "in Thebes", Saladin as builder), source
disagreements (Sphinx length 73 m vs 45 m, Abu Simbel start 1264 vs 1274 BC, Qaitbay 1477 vs about 1480) and
unsupported questions with vocabulary traps (the Sphinx's weight next to the Dream Stele's 15 tons).

Limitations, stated plainly:

- The questions and gold labels were written by the same AI agent that built the retrievers, by reading
  every chunk once before any variant was run. There is **no independent human relevance judgement**; the
  labels are not claimed to be one. Gold sets may be incomplete (another chunk may also answer), so hit-based
  Recall@5 is a lower bound and gold coverage (0.72) understates.
- Two retrieval design changes were made after a first run on this set (§3), so the set is a development
  set. An independent question set written by a person is needed before Milestone 9 (D-Q23).
- n = 79 gives 95 % intervals about ±0.08 wide; differences between the normalised variants are not
  separable on this set.
- The predicted-id condition uses `val` images (a selection split) so the frozen test split stays untouched;
  it therefore reflects recognizer behaviour on `val`, which the Milestone 5 calibration saw.

## 5. Citation integrity and failure-case analysis

**Provenance validity: 1.0 in all 24 evaluation runs** (every returned passage resolved to a corpus chunk
whose document is recorded with a revision, whose permalink is a valid RFC 3986 URL, whose license is
admissible and whose attribution text is present; `provenance` block per run). The end-to-end check on four
`val` images (`artifacts/slice-0.2.0/text_e2e_result.json`) produced zero citation-verification issues; the
API returned `section`, `scope` and `support` for each text evidence item and rejected a 600-character
question with HTTP 422.

**Remaining misses of `hybrid` in oracle mode (11 of 79)** and their cause, from the returned top-5:

| Question | Cause |
|---|---|
| qai-10 opening hours of the Citadel | lexical gap: the gold listing says "Daily 9AM-8PM", never "hours" |
| qai-11 reach the Citadel by public transport | lexical gap: "yellow tram or microbus" vs "public transport" |
| qai-09 used for today | lexical gap: "Maritime Museum" vs "used … today" |
| hat-13 entrance ticket price | lexical gap: "LE440" vs "ticket"; budget passages outrank the listing |
| abu-04 start of construction per source | lexical gap: dates vs "start … construction … sources" |
| hat-19 who was Hatshepsut | name saturation: every chunk names her; the biography chunk is mention-scoped |
| hat-15 older temple next to Hatshepsut's | multi-entity: Deir el-Bahari passages about Hathor and Naville outrank the Mentuhotep sentence |
| sph-03 who built the Sphinx and when | ranking: Petrie, Stadelmann and al-Maqrizi passages share the vocabulary |
| abu-07 why relocated | ranking: Ramesses II and campaign-contribution passages outrank the 1959 passage |
| abu-10 first European to enter | ranking: Burckhardt and Bankes passages share "enter/temple" |
| qai-04 what stood on the site before | ranking: the Wikidata and lead chunks outrank the lighthouse history chunk |

Seven of eleven are lexical gaps that no tokenisation fixes; four are ranking failures among passages that do
share vocabulary. Per category (hybrid, oracle): alias 10/10, identity 4/4, location 4/4, description 6/6,
premise 4/4, history 27/33, visitor 8/11, ambiguous 3/4, conflict 2/3. Per landmark: Sphinx 18/19, Abu
Simbel 19/22, Hatshepsut 17/20, Qaitbay 14/18.

**Unsupported questions and abstention.** The evidence layer abstains when nothing is returned or no
returned passage reaches the partial-support threshold (0.3 share of the question's content tokens). At that
threshold `hybrid` abstains on **0 of 11** unsupported questions while wrongly abstaining on 1 of 79
answerable ones. The sweep (hybrid, oracle) shows the trade-off: threshold 0.5 → 1/11 true, 3/79 false;
0.6 → 4/11 true, 11/79 false; 0.8 → 8/11 true, 29/79 false. Lexical support measures topical overlap, not
answerhood: "How many tons does the Sphinx weigh?" is supported by the Dream Stele's 15 tons. The pipeline
therefore (a) quotes only passages at or above the threshold, (b) raises `low_support` or
`no_passage_for_question` otherwise and keeps the answer identification-only, and (c) never states that a
passage answers the question. Deciding whether a cited passage actually supports a claim is Milestone 8's
claim-support verifier; citation presence is not treated as support here, and this report does not claim
that it is.

**Incorrect premises.** All four premise questions retrieved the passage that contradicts the premise
(Recall@5 1.0), but the system cannot assert that the premise is false: it returns the passage with its
support score and, when the question names another landmark, the flag `question_names_other_landmark`.

**Cross-landmark contamination.** Zero by construction when the identified landmark filters retrieval (the
pipeline always passes exactly one landmark id). Without the filter, 9–11 % of returned passages belong to
another landmark; with alias detection 4 %. Mention-scoped documents are the residual risk: gen-02 ("Which
pharaoh built the Great Pyramid?") is answered by a Giza-complex paragraph that lives in the Sphinx's corpus
because it also names the Sphinx; such passages are tagged `mention` and the pack raises
`wider_scope_evidence`.

**Conflicting and outdated evidence.** 12 conflicts are recorded; the retrieval-time flag
`conflicting_evidence` fires when two returned passages disagree beyond tolerance. The detector's precision is
low: the Sphinx "height" conflict pairs the 20 m monument with the 3.6 m Dream Stele and a 4 m tunnel
height, and it fired in the end-to-end Sphinx question for that reason. Genuine disagreements it does catch:
Sphinx length 73 m (Wikipedia, Wikidata) vs 45 m (Wikivoyage listing); Abu Simbel construction 1264 vs 1274
BC is within the 100-year tolerance and is not flagged. Treat the flag as "two passages disagree on a
number", not as an adjudication. Outdated content is handled by revision pinning and `check-corpus
--freshness`; no automatic currency judgement is made.

**Untrusted text and robustness** (tests in `tests/unit/test_pipeline_text_evidence.py`,
`test_corpus_io_and_clients.py`): corpus text containing an instruction-like sentence is quoted as data with
its citation and changes neither the decision nor the flags; questions are NFC-normalised, stripped of
control and format characters and bounded (HTTP 422 beyond 500 characters); a missing or corrupt corpus
makes the pipeline unavailable (HTTP 503) instead of silently empty; source locators are never used as
filesystem paths.

**Arabic readiness.** Four Arabic questions: three succeed with every normalised variant because the lead
chunks contain the Arabic name (`sph-11`, `abu-24`, `qai-14`); `hat-22` has no Arabic text in any chunk and
is reached only through fallback alias expansion (`bm25_alias`, `hybrid`). The Milestone 4 tokenizer cannot
match Arabic letters at all. No Arabic corpus exists (D-Q9); the architecture is exercised by tests.

## 6. Latency and reproducibility

CPU, this machine (Windows 11, Python 3.13.9): per-query p95 over the 90 questions, oracle mode: `bm25`
0.96 ms, `bm25_norm` 0.63 ms, `bm25_scoped` 0.89 ms, `bm25_alias` 0.89 ms, `char_ngram` 0.90 ms, `hybrid`
3.06 ms (5.3 ms unfiltered). End to end with the real encoder (`build_pipeline`, hybrid retriever): 54–78 ms
per image including recognition, on four `val` images. `build-corpus` took about two minutes wall time
(serial requests with a 0.6 s delay); `evaluate-retrieval --predicted-split val` about one minute.

Reproduction: `eye-of-ra build-corpus` (network; rebuilds on current revisions and changes chunk ids),
`eye-of-ra check-corpus --questions data/corpus/eval/questions-0.1.0.json`, `eye-of-ra evaluate-retrieval
--predicted-split val`. The evaluation report records the git commit, package version, corpus `built_at`,
chunk-file SHA-256, per-document revisions and licenses, the question-set SHA-256 and the bootstrap seed. All
retrieval is deterministic and offline once the corpus exists.

## 7. Tests and quality-check results

Run on 2026-11-09 after the last code change:

| Check | Result |
|---|---|
| `ruff format --check` / `ruff check` | 129 files already formatted; all checks passed |
| `mypy` (strict) | no issues in 112 source files |
| `lint-imports` | 4 contracts kept, 0 broken (`uv run lint-imports`) |
| `pytest --cov` | 351 passed, 3 skipped (gated), coverage 87.18 % (threshold 80 %); all checks run with `uv run`, the CI commands |
| gated real-model tests (`EYE_OF_RA_RUN_MODEL_TESTS=1`) | 3 passed |
| `pip-audit` | no known vulnerabilities found |
| `validate-registry`, `validate-manifest` 0.1.0 and 0.2.0 | OK |
| `check-corpus --questions …` | RESULT: OK (205 chunks, 20 documents, 90 questions) |

New test modules (8): text normalisation (Arabic and Latin folding, stemming, n-grams), chunking (sections,
scopes, heading exclusion, long-unit splitting, de-duplication, overview order, locator rules), claims and
conflicts, aliases and query sanitation and support, retrieval metrics and paired comparison, retriever
variants (scoped IDF, fallback expansion, RRF, factory), corpus I/O fail-closed cases and the MediaWiki and
Wikidata clients against a mock transport (license from rights declaration, unmapped license → ineligible,
missing page, HTTP error), build and evaluation use cases (unavailable sources recorded and never substituted,
modes, predicted ids, provenance report), pipeline text-evidence flags and untrusted text; API tests gained
the additive evidence fields and the 422 bound. Existing tests were updated for the new `write_corpus`
signature only.

## 8. Gate 2 acceptance criteria

PROJECT_SPEC.md §8, Milestone 6: *Corpus card; AC-7 oracle and predicted; ablation table.* Gate 2 is an
independent review of the accumulated artifacts; this section states what the evidence supports.

| Criterion | Status | Evidence |
|---|---|---|
| Corpus card with attribution and obligations | **Passed** | `data/corpus/slice-0.2.0/corpus.json` (documents, revisions, licenses, statuses, duplicates, conflicts), CORPUS_PROTOCOL.md, §1 |
| AC-7 Recall@5 with oracle landmark id ≥ 0.85 | **Met at the point estimate, not yet verifiable independently** | hybrid 0.861 [0.772, 0.937] on an agent-authored development set of 79 questions; the interval includes values below 0.85; no independent human-labelled set exists (D-Q23) |
| AC-7 with predicted landmark id (reported) | **Reported** | hybrid 0.800 [0.776, 0.822] over 1240 question–image pairs on `val`; the frozen test split is untouched and will be scored once, in Milestone 9 |
| Ablation table (dense vs sparse/hybrid vs reranker) | **Passed for the lexical family; dense not run** | §3 (six variants, four modes, paired comparisons); dense retriever deferred with evidence and cost (D-Q22) |
| Licensed corpus with provenance per chunk, obligations recorded | **Passed** | 100 % provenance validity in every run; licenses from publisher declarations; share-alike note; UNESCO and ministry excluded with reasons |
| Offline, reproducible retrieval; CLI and `/v1` contracts preserved | **Passed** | no model dependency; additive API fields only; HTTP 422/503 paths tested |
| Evidence layer distinguishes retrieved text from established facts | **Passed with a stated limitation** | support scores, `low_support`, `conflicting_evidence`, `wider_scope_evidence`, `question_names_other_landmark`; lexical support cannot detect unsupported questions (0/11 abstentions at the default threshold) |
| Gate B (data gate) | **OPEN, unchanged** | three gallery-concentration gaps and the pending human audit (D-026, D-Q19) |

Not done in this milestone: dense retrieval and reranking (D-Q22), an independent human-authored question set
(D-Q23), a license-table decision on CC BY-SA 3.0 IGO (D-Q21), Arabic corpus content (D-Q9), and any
change to the image dataset or Gate B. Milestone 7 has not been started.
