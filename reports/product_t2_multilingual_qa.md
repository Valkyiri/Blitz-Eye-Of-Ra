# Tourism product T2: questions in four languages over one English evidence base

**Date:** 2026-11-14.

**Product milestone:** T2 of T1–T8 (PRODUCT_SPEC.md). Design: D-041, accepted by the owner at the T2 Git
closeout with restrictions: a restricted development architecture, not the final multilingual tourism-answering
architecture (§13).

**State:** a foundation is implemented and tested on the working tree over `6cd8fad`. Two independent reviews
checked it: a first review (§10.2) and a focused post-fix review by a fresh reviewer (§10.3). Committed on
`6cd8fad` in the owner-authorized T2 Git closeout as `feat: add evidence-grounded multilingual question
interpretation`, and pushed. The GitHub Actions run of that commit is verified after the push and reported
outside this file, which the commit contains. **T2 is not complete** and its product checkpoint is not passed
(§12).

This is a product report. It creates no acceptance evidence for a research gate and moves no research status
(§11). Every number below comes from a command run in this session. The code that ran is the working tree:

- source snapshot `9e2b2d30…`, recorded in `reports/product_t2_source_snapshot_v2.json` (the final tree, after
  the focused review; the evaluation of §7 records the same snapshot);
- base commit `6cd8fad` only.

The first snapshot (`017d9fa7…`, `reports/product_t2_source_snapshot.json`) and the first evaluation
(`reports/product_t2_multilingual_eval.json`) describe the tree before the focused review. They are kept
unchanged; against the final tree, the first snapshot reports DIFFERENT, in exactly the six files the review
changed.

## 1. Preflight

| Check | Result |
|---|---|
| Repository | `E:\Blitz Eye Of Ra`, branch `main`, remote `Valkyiri/Blitz-Eye-Of-Ra` |
| Baseline | `HEAD` = `origin/main` = `6cd8fade899233b0d739e4a463f04531032fc4e1` (T1). T1 CI run #16 succeeded, every step verified at the T1 closeout |
| Working tree before T2 | Clean, apart from the untracked root file `tone 4 end-to-end vertical slice…` (4,916 bytes). It is untouched |
| Before the focused post-fix review | `HEAD` = `origin/main` = `6cd8fad`, branch `main`; CI run #16 of `6cd8fad` completed successfully and is the latest run; the working tree held the 42 T2 entries (27 modified, 15 untracked) and the stray root file (4,916 bytes, untouched). The review added one entry (`data/corpus/eval/multilingual-0.2.0.json`) before its reports |

## 2. The English pipeline as found, and what was safe to extend

**How a question is read.** `queries.sanitize_question` returns the question in NFC, with control and format
characters removed, whitespace collapsed and a 500-character cap. `question_analysis.analyse_question` then
derives a rule-based `QuestionProfile`:

- a question type, such as `build_date`, `builder` or `location`;
- the types of answer it expects;
- the terms an answering sentence must contain;
- conditions: days, live information, comparisons, other landmarks named.

Matching is lexical. English is fully supported; a few Arabic patterns exist (`متى`, `من بنى`, `أين`).

**Landmark identity.** The identity comes from recognition (`Identified.top.landmark_id`), never from the
question. Names in a question are detected with the alias table (English and Arabic names of 37 registry
landmarks). A question that names another landmark is refused by the answer layer.

**How evidence is found.** BM25 and character n-gram retrieval are hybrid (RRF) and restricted to the identified
landmark (`retrievers.py`). Rule-added passages follow (`_intent_evidence`). The visual evidence comes from the
gallery.

**How a claim is chosen and checked.** Source statements are selected by type and terms
(`answer_generation`). The verifier (`grounding`) gives six results per claim. Claims that fail are removed
(`enforce`). `verify_citations` rejects any label that is not in the evidence pack.

**How citations work.** `[V#]`/`[T#]` labels map to stable `img_*`/`chk_*` evidence ids; statements are quoted
verbatim.

**When nothing is answered.**

- An unknown photograph gets `unknown_answer`, which names no landmark.
- If the sources do not answer, the status is `unanswered`, with notices.
- If the answer cannot be produced safely, the answer abstains.

**Safe to extend.** The pipeline is called through `answer(image, question)`, so nothing inside it had to change.

**Frozen.** These were not touched:

- the encoder and its weights, thresholds, calibration and similarity scoring;
- the corpus and its retrieval scoring;
- the manifests, splits, ledger and preregistration;
- every historical report.

## 3. Strategies compared

| Criterion | **A. Curated question types and phrasings, shared English evidence (chosen)** | B. Multilingual retrieval embeddings | C. Query translation, shared retrieval |
|---|---|---|---|
| Factual reliability | The same as English: the unchanged pipeline answers a fixed English question of the same type | Retrieval would cross languages, but the English rules could not read the question, so statement selection would not be checked by type | Only as good as the translation; a free translation can silently change what is asked |
| Citation preservation | Identical evidence ids and labels (shown in §7) | Preserved, though different passages could be cited | Preserved, though for a possibly different question |
| Implementation complexity | Small: one domain module, one data file | High: model, index, scoring and evaluation | Medium: model integration and guard rails |
| Computational cost | About 6 ms per question in the worst case (reviewer's measurement); no model | An encoder pass per question and re-indexing | A translation model per question |
| Offline reproducibility | Deterministic, offline | Needs a downloaded model | Needs a downloaded model or a remote service |
| Data and model requirements | A curated lexicon, needing a fluent reviewer | A multilingual encoder (not authorised) | A translation model or language model (not authorised) |
| Language coverage | A closed list of question types | Free-form questions | Free-form questions |
| Risk to research results | None: nothing in the pipeline changes | Retrieval scoring changes and needs evaluation (D-Q22) | Low on retrieval, high on what is answered |

**A is the only option that works with the approved local assets. B and C are blocked**, because they need a
model the owner has not authorised.

## 4. Selected design (D-041) and its trade-offs

**Question types.** One closed list:

- what it is, an overview;
- when it was built, who built it, where it is;
- a dimension (height, length, width, size, weight);
- opening hours and whether it is open (with days of the week);
- the ticket price, how to get there.

**The lexicon.** Phrasings, fillers, interrogatives, words of one question type, days, dimension words,
joining words, determiners and demonstratives, refused phrasings and localized landmark names per language are
kept in `data/multilingual/question_lexicon.json`:

- version 0.3.0 (0.2.0 at the first review; 0.3.0 after the focused post-fix review, §10.3);
- French, Spanish and Arabic all `draft`;
- written by an AI assistant, not reviewed.

**How a question is read.** The rule is exact coverage: one type must match, and every word must be understood.
A word counts as understood if it is a phrasing of that type, a landmark name, a day or dimension word where the
type takes one, or a filler that cannot change the meaning. Then:

- **Exactly one type, every word understood:** the question is answered with that type's English question
  (`When was it built?`). A named landmark becomes its registry English name (`How tall is the Great Sphinx of
  Giza?`, `Tell me about the Pyramid of Khafre.`).
- **Anything else:** the status is `not_understood`.
- **Two types, two dimensions, two landmarks, a generic request joined to a specific one (by a coordinator or
  in a sentence of its own), or a landmark joined to something else:** the status is `ambiguous`.

Since the focused post-fix review, reading is stricter, so that an uncertain question is not answered:

- a rule's parts must be on separate words of one sentence, and a phrasing never spans two sentences;
- tense and season words, generic nouns (*place*, *site*) and Spanish *por* are not fillers; tense words are
  understood only in build-date and builder questions, and ticket nouns only with a price word;
- an interrogative (*quel*, *cuál*, *ما*) is not understood in the yes-or-no question *is it open*;
- a short name after a determiner or demonstrative is not a landmark, and a day next to a demonstrative is one
  date, not a weekday; determiners are recognised with their accents (Spanish *está* is not *esta*);
- phrasings outside the closed list made of understood words (*d'où*, *por qué*) are refused;
- closing words (*fermé*, *cerrado*, *مغلق*) are understood only in an hours question, and transport modes not
  at all.

A question that is not understood or ambiguous is not answered. The photograph is still identified and shown,
and no passage is quoted. A question in English on another page is read as English.

**Normalization** is for matching only:

- NFKC and case folding;
- Latin accents removed;
- Arabic diacritics, tatweel and letter variants folded (`text_normalization.normalize_text`);
- apostrophes and hyphens split.

The Arabic conjunctions و and ف may be joined to any word. The article ال is never a prefix: a phrasing with
the article is listed as such (`السعر`), so `اليوم` (*today*) is never `يوم` (*day*) and `الصف` (*the queue*) is
never `صف` (*describe*). Punctuation that ends a sentence or a clause (`?`, `؟`, `,`, `،`) separates sentences.
The visitor's question is kept as written.

**API.** `POST /v1/ask` takes an optional `locale` (en, fr, es, ar; anything else gets 422 `invalid_request`
without echoing the value) and returns an optional `question` object:

- status, type, dimension and days;
- landmarks named, and the English form;
- the number of words not understood (never the words themselves);
- lexicon version and review state.

For a photograph that was not identified, the English form and the named landmarks are left out. The contract is
1.2.0, additions only, and `openapi --check` reports CURRENT. Without `locale`, nothing changes.

**The page.**

- **What it sends.** A question outside English is sent with its locale, and the example questions send their
  translated text. English sends no locale.
- **What it shows.** How the question was read appears in the page's language: the type, the English form
  (marked English and isolated), and a notice that the phrasings are a draft, naming the question's language.
  A question not understood, or asking two things, says only that.
- **Switching language.** It redraws the reading and asks the service nothing. A request in flight keeps the
  language it was asked in.

**Trade-offs.**

- Coverage is a fixed list of types. Questions outside it are refused, not guessed.
- Answers are English quotations: nothing is translated.
- Some natural phrasings are refused because a word is unknown. Examples: *le temple* is no longer a filler,
  and *¿Cuál es el horario del templo?* without the name is refused.

## 5. Files

**New.**

- **Code:** `src/eye_of_ra/domain/question_language.py`, `src/eye_of_ra/domain/question_cases.py`,
  `src/eye_of_ra/adapters/question_lexicon.py`, `src/eye_of_ra/application/multilingual.py`,
  `src/eye_of_ra/application/multilingual_eval.py`, `src/eye_of_ra/interfaces/cli_multilingual.py`.
- **Data:** `data/multilingual/question_lexicon.json` (0.3.0), `data/corpus/eval/multilingual-0.1.0.json` (the
  first fixtures, kept) and `data/corpus/eval/multilingual-0.2.0.json` (the fixtures after the focused review).
- **Tests:** `tests/unit/test_question_language.py`, `tests/integration/test_multilingual_api.py`,
  `tests/integration/test_multilingual_eval.py`, `tests/integration/test_page_questions.py`.
- **Reports:** this report; `reports/product_t2_multilingual_eval.json` and `reports/product_t2_source_snapshot.json`
  (the first run, kept unchanged); `reports/product_t2_multilingual_eval_v2.json` and
  `reports/product_t2_source_snapshot_v2.json` (the final tree, after the focused review).

**Changed.**

- **Code and configuration:** `interfaces/api.py`, `api_errors.py`, `composition.py`, `cli.py`, `cli_slice.py`
  (`serve` checks the lexicon before it listens), `config/settings.py` (`question_lexicon_path`),
  `interfaces/static/app.js`.
- **Catalogs:** the four catalogs, now 1.1.0 with 245 keys and 0 issues.
- **Contract and packaging:** `contracts/openapi-v1.json` (regenerated), `pyproject.toml` (T201 for the new
  command), `.env.example`.
- **Tests:** six existing test modules, for the contract version, locale fields, chips and key families.
- **Documents:** `DECISIONS.md`, `PRODUCT_STATUS.md`, `LOCALIZATION.md`, `ARCHITECTURE.md`, `README.md`,
  `IMPLEMENTATION_STATUS.md`, `CLAUDE.md`, and `HANDOVER.md` (a T2 note added at the Git closeout).

**Not changed:** everything under `data/` other than the two new files, `application/pipeline.py`,
`question_analysis`, `answer_generation`, `grounding`, retrieval, the gallery, calibration and every historical
report.

## 6. English regression

**Without a locale, the answer is unchanged.** `test_without_a_locale_the_answer_is_as_before` passes; the
response gains only `"question": null`. With `locale=en` the answer is identical, and the reading is `as_asked`.

**The English page sends no locale.** The Milestone 10 page tests pass unchanged, except for the contract
version (`v1 (1.2.0)`).

**Development evaluation in English:** every English case is read `as_asked` (73/73). Every English grouped
question gets the same answer through the T2 path as through the direct pipeline call (`english_as_asked`
72/72). By construction this shows the path, not the pipeline; the unchanged pipeline is shown by the tests.

**English results:**

| Measure | Result |
|---|---|
| Supported English questions answered or qualified | 48/72 |
| Unanswered | 25 (where the sources do not hold the fact) |

**The real model:** 38 of 38 real-model tests pass on the final tree (257.5 s, cached weights,
`HF_HUB_OFFLINE=1`). The only change to them in T2 is the pinned contract version, in one assertion.

The English rows are the same in the first evaluation and in the final one (`english_baseline` of
`reports/product_t2_multilingual_eval_v2.json`).

## 7. Per-language capabilities, limitations and development results

The cases are development fixtures written by the agent that built the interpreter, not by native speakers. They
are not an independent validation. Results are per language and never pooled. Source:
`reports/product_t2_multilingual_eval_v2.json`, with lexicon 0.3.0, fixtures 0.2.0 (466 cases) and contract
1.2.0. The run is recorded in the report: the command and its arguments; the configuration (answer policy
`grounded`, retriever `hybrid`, 3 passages, at most 2 claims); the code snapshot `9e2b2d30…`; the data
fingerprint `e8f946bb…`; the English baseline; and five limitations. For each language, one validation-split
photograph per landmark; the unknown suite uses all 451 `val` and `calib` photographs. The first run (fixtures
0.1.0, lexicon 0.2.0) is kept unchanged in `reports/product_t2_multilingual_eval.json`.

| | English | French | Spanish | Arabic |
|---|---|---|---|---|
| Cases read as expected | 73/73 | 135/135 | 127/127 | 131/131 |
| (first run, fixtures 0.1.0) | (73/73) | (104/104) | (99/99) | (109/109) |
| Supported questions answered or qualified | 48/72 | 56/80 | 56/80 | 56/80 |
| (of which overview questions, which English has no pair for) | — | 8/8 | 8/8 | 8/8 |
| Same answer status as the English question of the group | — | 72/72 | 72/72 | 72/72 |
| Same cited evidence as the English question | — | 70/72 | 70/72 | 70/72 |
| Same statements as the English question | — | 70/72 | 70/72 | 70/72 |
| Identical to the answer of its English form | — | 98/98 | 90/90 | 98/98 |
| Not understood or ambiguous, refused with no passage | — | 37/37 | 37/37 | 33/33 |
| Answers quoting statements about another landmark | 0 | 0 | 0 | 0 |
| Statements that are not English quotations | 0 | 0 | 0 | 0 |
| Citation problems | 0 | 0 | 0 | 0 |
| Unknown photographs answered or named | 0 of 310 | 0 of 310 | 0 of 310 | 0 of 310 |

**The two differences per language (70/72) were investigated on the real pipeline.** They are the same group
in all three languages: "What is …" and "Where is …" naming the Hatshepsut temple. The investigation used
validation photograph `img_145ae9b83efdb92f` and asked both English wordings.

- **The cause is the wording, not the interpretation.** The English question of the group says *the Temple of
  Hatshepsut*. The English form uses the registry name *the Mortuary Temple of Hatshepsut*. The two wordings
  rank passages differently in the unchanged hybrid retrieval:
  - only the natural wording retrieves `chk_2f637d2aeea4` and `chk_a8334d0fc42c`;
  - only the registry name retrieves `chk_1efe08bb80da`, `chk_47e8e5a10405` and `chk_523b0d321a22`.
- **What stays the same:** the decision (`lm_hatshepsut_temple`), the answer status (`answered`) and the first
  statement (the Wikidata record).
- **What differs is the second statement.**
  - *What is*: the natural wording quotes the Amun sanctuary passage. The English form quotes *"The focal point
    of the Deir el-Bahari complex is the Djeser-Djeseru …, the Mortuary Temple of Hatshepsut"*.
  - *Where is*: the natural wording quotes the same Amun sanctuary passage, which says nothing about where the
    temple is. The English form quotes *"Located opposite the city of Luxor …"*, which answers the question
    better.
- **Every statement is a verbatim, cited quotation about the right landmark.** None is wrong, and each French,
  Spanish and Arabic answer is identical to its own English form's.

The difference is legitimate. Retrieval scoring and the source evidence were not changed to force equality, so
citation agreement is 70/72, not 100 %.

**French.**

- **Understood:** the listed types, with accents or without, in capitals, decomposed, with typographic or plain
  apostrophes, and with *s'il vous plaît*.
- **Refused:** everything else, including:
  - *pour qui*, *les sphinx*, *un sphinx*, *une photo*, *la statue*;
  - *Quelle heure est-il ?*, *Quelle date est-on ?*, *d'où*, *en été*, *était*, *ce lundi*, *quel endroit*,
    *Décris son entrée*, *Combien de billets*;
  - two questions joined by *et* or asked in two sentences, and a landmark joined to something else;
  - German or Italian questions;
  - instructions.
- **Limitation:** answers are English quotations.

**Spanish.**

- **Understood:** the same types, with ¿ ¡ ñ and accents or without, and *por favor*.
- **Refused:** *para quién*, *lunes o martes*, *las esfinges*, *una esfinge*, *esa esfinge*, *una foto*;
  *¿Qué hora es?*, *por qué*, *de dónde*, *vale*, *era*, *este lunes*, *¿Cuál está abierto?*, *Describa la
  entrada*, *sitio*; two questions joined by *y* or asked in two sentences; other languages and instructions.
  *Describe …* is read as Spanish, not English.
- **Limitation:** answers are English quotations.

**Arabic.**

- **Understood:** Modern Standard Arabic phrasings of the same types:
  - with diacritics or without, with tatweel, the Arabic ؟ and ،;
  - with the conjunctions و and ف;
  - with the article where a phrasing lists it (`التذكرة`, `رسوم الدخول`);
  - with Arabic and English landmark names, including `Abu Simbel` inside an Arabic question;
  - with days alone or after `يوم`;
  - with `من فضلك`.
- **Refused:** questions with digits in either script (`هل يفتح ٧ أيام`), `اليوم`, `العرض`, `من بنى له`,
  `الصف` (*the queue*), `الدخول` and `الرسوم` without a price word, `كان`, `هل يوجد؟`, `الموقع`, `متى يعود؟`,
  two questions joined by و or asked in two sentences, and `هذا وأبو الهول`.
- **Not understood although meant:** `متى تم بناؤه؟` (the form `بناؤه` is not listed): refused, never misread.
- **Rendering:** the page lays it out right to left, with the English form isolated.
- **Linguistic quality:** not approved. MSA is a proposed default (D-Q38).

## 8. Citation integrity

- **Evidence identity.** Evidence ids, citation labels and quoted sentences come from the unchanged pipeline.
  In every language a question's answer is identical to its English form's: 98/98, 90/90 and 98/98.
- **API.** The French, Spanish and Arabic build-date questions return exactly the English `decision`,
  `visual_evidence`, `text_evidence` and `answer` (API test). On the real model the same holds. It was checked
  live on the final tree, for all three languages, with a calibration photograph on the loopback service. In the
  same live check, eleven of the review's probes were refused with no passage and no claim, while the photograph
  was still identified.
- **Rule checks.** Citation problems are 0 in every language, and every quoted statement is English.

## 9. Human-review dependencies (DELEGATED / PENDING)

- A fluent reviewer for each language's phrasings and names (D-Q38, D-Q40). No reviewer has been appointed.
- Native-speaker question sets of at least 60 questions per language.
- A human audit of at least 50 answers per language, with agreement measured.
- A screen-reader pass per language (planned with T3).

No agent has produced or simulated any of these judgements. Every language stays `draft`.

## 10. Tests, checks and the independent review

### 10.1 Tests and checks (final tree)

| Check | Result |
|---|---|
| Full suite with coverage | 1156 passed, 12 skipped, coverage 90.41 % (first review: 1105 passed, 12 skipped, 90.34 %) |
| Real-model tests (cached weights, offline) | 38 passed |
| New-code coverage | `question_language` 95.9 %, `question_lexicon` 90.8 %, `multilingual` 100 %, `multilingual_eval` 100 % |
| ruff check and format | clean |
| mypy strict | no issues in 206 source files |
| Import contracts | 4 kept |
| `openapi --check` | CURRENT (9 paths), contract 1.2.0 |
| Catalog check | 0 issues (245 keys × 4; catalogs unchanged by the focused review) |
| Lexicon check | 0 issues (lexicon 0.3.0) |
| `uv lock --check --offline` | resolved 108 packages |
| pip-audit | no known vulnerabilities |
| Registry, manifest, corpus | RESULT: OK |
| `gate3-report --check` and `--check-manifest` | CURRENT; CURRENT (10 files) |
| `evaluation-inputs --check` (M9) | SAME (`0c9a774c…`) |
| `answer-audit-package --check` | CURRENT (`6f3f3976bda8`) |
| T2 source snapshot | SAME (`9e2b2d30…`, `product_t2_source_snapshot_v2.json`). The first T2 snapshot reports DIFFERENT, in the six files the focused review changed |
| T1 snapshot, M12 release manifest | DIFFERENT, as expected. The M12 differences are only the T1 and T2 changes: the API contract and its document, `pyproject.toml` and the source files. No research artifact differs, and neither record was overwritten |

The final evaluation records source snapshot `9e2b2d30…`, the same as the final tree, and took 216.1 s. The
first evaluation took 99.5 s on 385 cases; timings are not a benchmark. The first evaluation records `c3e8799b…`:
after it ran, one gated test's pinned contract version was updated, which gave `017d9fa7…`.

**Where the counts differ from the first review.** There are 51 more tests: 50 come from the focused review's
fixes, and 1 is the pinned Arabic-article test, added after the first regression-efficacy run. The four T2 test
modules now hold 138 tests. Coverage rose from 90.34 % to 90.41 %. The skipped tests are the same 12.

**Not done:**

- a browser check of the T2 page (the page is covered by Node.js scenario tests, and the service by a live HTTP
  check against the real model on the final tree);
- CI, since nothing is committed;
- a screen reader.

### 10.2 Independent review

The independent review was a separate read-only agent. It received the requirements and the eleven focus areas,
but not this session's conclusions.

**What it found:** 2 High, 4 Medium, 7 Low. Every finding was confirmed by its probes and fixed, with
regression tests and new fixture cases.

| # | Finding | Fix |
|---|---|---|
| H1 | An overview naming another landmark got the photograph's overview | The overview of a named landmark is asked about that landmark; the English layer refuses another one |
| H2 | Filler words silently changed the question: photo, statue, *pour*/*para*, Arabic *today*, *how many days*, *the show*, *o* | Meaningful nouns, prepositions and *يوم* removed from the fillers; the article no longer applies to fillers, days or dimensions; *o* is no longer a filler |
| M1 | A generic request joined to a specific question was dropped silently | It is `ambiguous` when a coordinator (*et*, *y*, و) joins them |
| M2 | Arabic: the article was split from names and nouns (`الهرم الأكبر`, `معبد الدير البحري` refused) | Only و and ف are split, and only before a name; a lone conjunction is understood |
| M3 | *les sphinx* was read as the Great Sphinx | A one-word name after a plural determiner is not a landmark |
| M4 | An unknown photograph's reading carried the English form with a landmark name, shown as "searched" | The API leaves both out for an unknown photograph; the page shows no "searched" line |
| L1 | After a switch, the notices named the page's language | The notices name the question's language (`Intl.DisplayNames`) |
| L2 | An unknown photograph with a refused question hid the unknown reason | The reason is always shown |
| L3 | `من فضلك` made questions ambiguous | Multi-word fillers block phrasing matches |
| L4 | English was refused on a French page when it held a French-list word or a curly apostrophe | English is recognised first; only ASCII letters are required |
| L5 | A refused answer kept flags about passages it no longer returned | Text flags are removed |
| L6 | Names keyed by an unknown landmark id were accepted | The interpreter refuses them; `serve` checks them before it listens |
| L7 | `english_unchanged` measured determinism only | Renamed `english_as_asked` and documented |

**Areas where the reviewer found nothing:** source attribution, citations, the English baseline, HTML injection,
computation and memory, leakage between requests, Arabic Unicode, and review states (apart from L1).

### 10.3 Focused post-fix review (fresh reviewer)

A second read-only agent, which had not made the fixes of §10.2, re-checked them and searched for new defects:

- about 1,100 interpreter probes (French 378, Spanish 312, Arabic 420) on the real lexicon, registry and
  aliases;
- about 25 `/v1/ask` calls on the synthetic test service.

It confirmed that the earlier High and Medium findings stay fixed: the overview naming another landmark,
overlapping names, unknown photographs in the API and on the page, Arabic conjunctions and names, plurals, other
languages and digits, API compatibility and labelling.

It found no Critical defect, but **4 High, 7 Medium and several Low findings**. Each is a question that was read
as a different question and answered. Every finding was confirmed with its probes and fixed in lexicon 0.3.0
and the code; the fixes make reading stricter, so that an uncertain question is refused.

| # | Finding | Fix |
|---|---|---|
| H1 | *Quelle heure est-il ?*, *¿Qué hora es?* read as opening hours; *Quelle date est-on ?* as build date (both groups of a rule matched the same word) | *quelle heure* / *qué hora* count only with an opening or closing word; the groups of a rule must be on separate words, in one sentence |
| H2 | Spanish *por qué* (why) dropped: *¿Por qué está cerrado?* read as *Is it open?* | *por* is not a filler; *por qué*, *para qué*, *de dónde*, *d'où*, *pourquoi*, *لماذا*, *من أين* are listed as refused |
| H3 | Words with two meanings read as price: *entrée*/*entrada* (entrance), *vale* (OK), *الدخول* (entering), *رسوم* (drawings) | Ticket and entrance nouns are understood only with a price word (`intent_fillers`); *vale* is not a price word (*cuánto vale* is) |
| H4 | The Arabic article made *الصف* (the queue) the verb *صف* (describe): *كم طول الصف؟* read as *How long is it?* | The article is never a prefix; phrasings with the article are listed as written (`السعر`, `التذكرة`) |
| M1 | Two questions in two sentences read as one (*Qu'est-ce que c'est ? Quand a-t-il été construit ?*) | Punctuation separates sentences; a generic request in a sentence of its own makes the question `ambiguous` |
| M2 | *ce monument et le Sphinx*, *هذا وأبو الهول* collapsed to the named landmark | A landmark joined by a coordinator to something before or after it is `ambiguous`, unless the coordinator opens the sentence (*Et le Sphinx, quand… ?*) |
| M3 | Season and tense fillers: *en été* (summer), *était*, *era*, *كان* read as present questions | They are not fillers; tense words are understood only in build-date and builder questions |
| M4 | *Quel endroit est ouvert ?*, *¿Cuál está abierto?* read as *Is it open?* | Generic nouns are not fillers (*ce monument* stays a filler phrase); interrogatives are not understood in the yes-or-no question *is it open* |
| M5 | *un sphinx*, *una esfinge*, *une grande pyramide*, *esa esfinge* read as a landmark | A name of up to two words after a determiner or demonstrative is not a landmark; determiners are compared with their accents, so Spanish *está* (is) is not *esta* (this) |
| M6 | Spanish *Describe …* read as English | *describe* removed from the English starters; the lexicon check now reports an English starter that is a word of the language |
| M7 | Arabic *هل يوجد؟* (is there?) read as *Where is it?* | *يوجد* counts only with *أين* |
| Low | Transport modes dropped (*en bus*); *ce lundi* read as every Monday; *ouvert le lundi et fermé le mardi*; *Combien de billets*, *Quiero una entrada*; *Où sont-elles*; *C'est une ferme ?*; *Qu'est-ce qu'il fait ici*; *¿De dónde es?*; *¿Es una antigüedad?*; *متى يعود*; *sitio*, *الموقع* (site, not monument) | Transport modes removed; a day next to a demonstrative is not a weekday; closing words are understood only in hours questions; each word removed from the fillers or the phrasings, as listed |

**Kept as a documented limitation (Low):**

- *Abou Simbel* / *Abu Simbel* alone means the Great Temple, as in the registry's English aliases, not the town.
  So *Combien coûte un billet pour Abou Simbel ?* is read as the temple's entrance price, though a visitor may mean
  transport. The registry is research data and is not changed.
- *ما ثمن هذا؟* (*what is the price of this?*), asked about a photographed landmark, is read as its entrance price.

**New tests and fixtures.**

- Unit tests pin each rule in the code, not only in the data. Among them: groups on separate words in one
  sentence; two sentences and joined subjects; a follow-up opened by a coordinator; determiners with accents; days
  next to demonstratives; interrogatives in yes-or-no questions; words of one type; the refused list; and the
  English-starter check.
- Eight more defective-lexicon cases, among them the retired field `plural_determiners`, an unknown top-level
  field, an unknown type in `intent_fillers`, an interrogative that is not a filler, and a refused phrasing
  without words.
- Development fixtures 0.2.0 (`data/corpus/eval/multilingual-0.2.0.json`) keep all 80 groups and 73 cases of
  0.1.0 unchanged and add 81 cases from the review's probes. 0.1.0 is kept, since the first evaluation report
  refers to it by hash.

**Regression efficacy.** The check ran in a disposable copy outside the repository
(`%TEMP%\claude\t2_mutants3`), with `PYTHONPATH` at the copy's `src`; the import was checked to resolve there.
Each fixed defect was put back on its own, in the code or in the lexicon data, and the four T2 test modules run
against the copy. The real working tree was only read.

- **Copy without changes:** 138 passed. **Copy restored after each mutation:** 138 passed.
- **First review's fixes, re-checked on the final code (8 mutations):** every one detected. Tests failing per
  mutation: H1 4, H2a 4, H2b 1, M1 7, M2 3, M3 6, M4 in the API 1, M4 on the page 1.
- **Focused review's fixes, in the code (12 mutations):** every one detected. Tests failing per mutation:
  - shared words in a rule 4, a rule across two sentences 1;
  - a request in a sentence of its own 6;
  - a joined landmark 7, a refused follow-up 3;
  - determiners compared without accents 3, demonstrative days 4;
  - refused phrasings ignored 3, interrogatives 5, words of one type everywhere 9;
  - an unknown field ignored 1, no English-starter check 1.
- **Focused review's fixes, in the data (11 mutations):** every one detected. Tests failing per mutation:
  - bare *quelle heure* 4, *por* as a filler 1, entrance and fee words as price words 9;
  - the article as a prefix 3, tense and season fillers 6, generic nouns 3;
  - no interrogatives 5, *describe* as an English starter 5, *يوجد* alone 3;
  - transport and *fermé* 4, *es* and *antigüedad* 2.

In all, 31 mutations were run, and all 31 were detected. An earlier run, on the code before the two changes below,
found two undetected mutations; both were dealt with before the final run:

- **A sentence check inside the phrase search.** Nothing could detect its removal, because the rule-level
  sentence check already blocks the same cases. It was removed rather than kept as untested code.
- **Spanish *por* back among the fillers.** The refused phrasing *por qué* masked it. A test now pins *por* on its
  own, with the refused list emptied.

The results are kept outside the repository (`t2_mutants3\results.json`).

## 11. Research gates (unchanged)

- Gate 3 NOT PASSED;
- AC-1 partly met;
- AC-4 not met;
- AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING;
- Gate B OPEN;
- Gate 2's independent evaluation OPEN;
- human audits PENDING;
- AC-15 PENDING;
- AC-16 NOT MET;
- AC-18 NOT MET;
- NFR-3 NOT MET;
- container BLOCKED / NOT VERIFIED;
- upstream model provenance NOT VERIFIED;
- Gate 4 NOT PASSED.

No test or holdout image was read. No research evaluation was rerun. Product evaluation is kept apart from
recognition benchmarking.

## 12. Unmet T2 criteria and decisions

| T2 criterion | Status |
|---|---|
| Historical answers in the visitor's language | **BLOCKED**: every answer quotes English sources and is labelled as English; no French, Spanish or Arabic statement is generated or translated |
| Licensed or approved native-language evidence | **MISSING**: no such source exists; collection needs the owner's go-ahead (D-018, D-Q21) and D-Q41 |
| Native-speaker question sets (at least 60 per language) | **NOT MET** (development fixtures only) |
| Recall@5 per language within 0.10 of English, with group bootstrap | **NOT MEASURED** as specified (no gold for the new cases); proxy in §7 |
| Human answer audit (at least 50 per language) | **DELEGATED / PENDING** |
| Linguistic quality approval (lexicon, catalogs, landmark names) | **PENDING**: every language is `draft`; no reviewer is appointed (D-Q40) |
| Public multilingual release | **NOT APPROVED** (D-040, D-041) |
| T2 product checkpoint | **NOT PASSED** |
| 0 unknown photographs named; citation validity; statements labelled with their language | Met on development data, by rule checks |

D-Q38 to D-Q41 have proposed engineering defaults recorded, all marked NOT approved:

- **D-Q38:** Modern Standard Arabic for historical explanations, subject to native-speaker review.
- **D-Q39:** translated historical statements need traceability and human review before release.
- **D-Q40:** a qualified reviewer appointed by the owner, not yet appointed.
- **D-Q41:** one source-of-truth knowledge base with language-specific interpretation and rendering.

D-Q42 to D-Q45 are unchanged.

## 13. Git closeout

The owner authorized the T2 engineering Git closeout on 2026-11-14. It does not certify multilingual product
acceptance.

**State at the commit:**

- every check above is green on the final tree;
- the findings of both reviews are fixed, and every fix is detected by the tests when it is undone;
- the contract changed by additions only (1.2.0);
- no research component changed.

**The commit.**

- Parent `6cd8fad` (= `origin/main` before the push).
- Message `feat: add evidence-grounded multilingual question interpretation`.
- Staged by explicit path: the files of §5, 46 in all (28 modified and 18 new).
- Pushed normally to `origin/main`: no amend, no force-push, no tag.
- `source-snapshot --check reports/product_t2_source_snapshot_v2.json` is run on the commit.

**Left out:** the untracked file `tone 4 end-to-end vertical slice…` (4,916 bytes), untouched.

The commit hash and the CI run are reported in the closeout, because this file is part of the commit.

**The owner's decision D-041 (closeout).**

- D-041 is accepted as a restricted development architecture, not as the final multilingual
  tourism-answering architecture.
- The deterministic question interpreter may be committed and used in local development.
- It is not approved as evidence of full natural-language understanding.
- It does not authorize the public release of unreviewed historical translations.
- D-Q38 to D-Q41 remain open where their formal requirements have not been satisfied.
- Licensed multilingual sources, native-speaker reviews and approved language technology remain future
  dependencies.
- Provisional translation choices (the lexicon's phrasings, every language `draft`, the proposed defaults of
  §12) are not final product approvals.

**What does not follow:**

- T2's product criteria are not met.
- No language is reviewed.
- The tourism product is not ready for release.
