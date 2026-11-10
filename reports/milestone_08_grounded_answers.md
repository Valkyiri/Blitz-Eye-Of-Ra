# Milestone 8 — Grounded Answer Generation, Citations and Safe Abstention

Date: 2026-11-10. Base commit `735d097` (Milestone 7 reviewed, committed, CI #6 green, owner-confirmed). This
milestone's changes are in the working tree, uncommitted: `735d097` is the **base commit** and does not
contain the Milestone 8 code. The source that produced the evaluation of record is identified by a SHA-256
snapshot (B.8). **The initial implementation was independently reviewed and
then corrected; Part B below is the current state and comes first, Part A is the initial submission. Human
validation is DELEGATED / PENDING by the owner's instruction (D-032).** Author of the work and of this report: the AI agent
(Claude), on the owner's Milestone 8 brief. Every number comes from commands run in this session; the commands
are named.

> **Standing limitations, unchanged by this milestone.** Gate B remains OPEN: three galleries of dataset
> 0.2.0 exceed the 40 % single-photographer cap and no independent human label audit exists (D-026, D-Q19).
> Gate 2's independent retrieval evaluation is pending (D-Q23). Near-OOD recognition remains imperfect: 29 of
> 170 near distractors on `calib` are still accepted by the unchanged Milestone 5 policy. The reserved image
> holdout was not read and the frozen test split was not read by any Milestone 8 command. **Answer
> correctness at research grade requires independent evaluation**: every case and every gold answer in this
> report was written by the agent, and all scores are string matches and rule checks, not a human audit.

## Part B — Correction after independent review (current state)

This part supersedes Part A wherever the two differ. It was written after the independent review of the
initial implementation and records the correction brief's work: what was wrong, what was changed, what is
still wrong, and what only a person can decide. Commands were run on 2026-11-10 in the working tree at
`735d097` plus uncommitted changes; nothing was committed.

**State in one paragraph.** The two confirmed bugs are fixed by general rules and covered by regression
tests. On the 147-case development set the corrected generator gives no unsupported answer (0/41, was 1/41),
two answers that match none of their gold elements (`qai-16`, `qai-17`; four before), and it regressed on no
case (130/147 as expected, was 124/147). Coverage is 88 of 102 answerable questions (was 89): two wrong
answers became abstentions, and one of them is now answered correctly from the monument's own statement.
Each claim carries six separate verification results instead of one flag.

**Human validation is DELEGATED / PENDING (D-032).** No answer has been judged by a person. By the owner's
instruction the audits are performed by an independent second developer after all twelve milestones;
engineering does not wait for them. This report therefore claims no research or release acceptance for any
criterion that needs a human judgement (AC-10 to AC-12, AC-14, verifier-versus-human agreement), and the
agent has produced no human judgement of any kind. The packages are prepared and the register is in
IMPLEMENTATION_STATUS.md §8.

The correction was made in two steps. The first (evaluation `…_v2.json`) is what the previous completion
report described. The second, after the owner's clarification, fixed two remaining engineering defects and
is the current state (evaluation `…_v3.json`); rows 10 and 11 of B.1 and the column "Corrected" of B.4
describe it, and the v2 numbers are given beside it. A final review step changed no answer: it recorded
exact provenance (evaluation `…_v4.json`, identical to v3 in every count, made from a fingerprinted source)
and the hand-over rules of the audit package (B.7, B.8). A last reproducibility step fingerprinted the
evaluation inputs separately from the source and reproduced v4 from them (B.8); v4 itself is unchanged.

### B.1 Root causes and fixes

| # | Defect found | Root cause | Fix (general rule) | Regression tests |
|---|---|---|---|---|
| 1 | `m8-t11` "Is Abu Simbel open on Fridays?" answered with "The temple is now open to the public." | "Fridays" was treated as a capitalised *premise*; an unconfirmed premise may be set aside with a notice, so the generic statement was quoted. Opening status, hours and a schedule by day were one intent. | A day of the week, month, season, holiday or time of day in a visitor question is a **condition**: never relaxed, and a statement answers the question only if it states that condition itself (`weekly_schedule`, `supports_condition`). New intent `opening_status` is separate from `opening_hours`; whether something is open *today* is never answered from the corpus. Opening times and prices from two sources are compared and shown as disputed when they differ. | `test_answer_correction.py`: 11 day/period questions, status vs hours vs schedule, three explicit schedules (range, daily, named days), missing and outdated schedules, live question, conflicting schedules |
| 2 | `abu-13` Great Temple question answered with 1,036 blocks (both temples) | The registry lists `Abu Simbel` as an alias of the Great Temple and as the name of its site, and the site's documents are this landmark's corpus. Nothing distinguished a statement about "the temples" from one about the monument. | New `domain/statement_scope.py`: names are split, from the registry, into the monument's own names (plus the short form its site's document uses, "Great Temple") and site-level names; a question is about the monument or the site; a sentence is about the monument or the site (a total, a collective subject, the site's name, or a reference to such a sentence). **A count, measure or amount stated for the site never answers a question about the monument**; other site-level statements are quoted with their scope recorded and a notice. Monument-scoped statements rank first. | Great Temple with only the collective figure (withheld with a notice), with both (807 quoted), Small Temple question, collective question, general site statement, conflicting counts, insufficient evidence |
| 3 | A niche's 1.8 m shown as a "conflicting" height of the Sphinx (`m8-m02`) | A sentence counted as being about the landmark if it mentioned it anywhere; "It runs between … the core body of the Sphinx" is about a passage. | A sentence opening with a pronoun has the subject of the sentence before it; a name after a preposition, in brackets or as a possessive is not the subject. | `test_a_measure_of_a_part_is_not_a_conflicting_measure_of_the_monument` |
| 4 | Irrelevant second statements (5 cases), e.g. "a small building … was also found" for "Who rediscovered …?" | Any capitalised word passed as a person; "by reference to a Greek beast" passed as a builder; a second statement only had to pass the 60 % term rule. | *Who + verb* questions need the doer of that verb (`names_doer`: a `by <Name>` phrase close after it, or a name directly before it); builders likewise (`names_builder`). A further statement must match the question as fully as the best one, must not be a near copy of it, and for a *why* question must give a reason. | who-question, builder and second-statement tests |
| 5 | "It fell into the hands of the French" quoted for "What did the French find …?" (`qai-07`) | With three terms, two names or numbers satisfied the 60 % rule without the word the question is about. | At least one non-name term of the question has to be in the statement. | `test_shared_names_and_years_do_not_make_an_answer` |
| 6 | "500 workers, the first block" read as a number of blocks | A number within four words of the noun counted. | The number has to stand directly before the noun (`counted_values`); counts are now compared between sources. | `test_counting_requires_the_number_to_stand_with_the_noun` |
| 7 | A disputed length quoted as settled (`sph-05`, `sph-04`) | The disagreeing passage shared none of the question's extra words, or was not retrieved. | A contradicting value from another statement about the landmark is looked for beyond the question's wording, and passages the corpus build recorded as conflicting with a retrieved one are added for core-fact questions. | `test_a_contradicting_value_is_found_…` |
| 8 | A question naming the Small Temple was answered under the Great Temple | "Small Temple of Abu Simbel" contains the alias "Abu Simbel". | A question that names another landmark is about this one only if it names it by a name of its own. | `test_a_question_about_the_small_temple_…` |
| 9 | False date conflict (`1882,` not read as a year) introduced and removed during this work | Year parser excluded a year followed by a comma. | Fixed; years are read with their era, Hijri years left out. | `test_years_are_read_with_their_era` |
| 10 | `abu-13` abstained although the corpus states the Great Temple's own figure (second step) | The passage ranks fifth for the question as asked; three are retrieved. A number near *any* word of the question counted. | For a *how many* question the pipeline also searches for the counted thing with the landmark's own name (rule-added evidence; the retriever and its ranking are unchanged), and the number has to count that thing. | `test_the_number_has_to_count_what_the_question_counts`, `test_a_how_many_question_adds_a_search_…` |
| 11 | A stale statement was withheld without the stale-information notice (`sph-15`, `m8-t05`, `m8-t06`; second step) | The show's guide entry stands in a passage that also names other registry landmarks, so its statements were skipped before the date rule saw them. | A statement of a guide entry that the question asks about by name is about that entry, whatever else the passage mentions (generator and verifier). | `test_a_guide_entry_named_by_the_question_…` (a recent and a stale entry) |

### B.2 Claim-level verification

`grounding.verify_claims` now takes the question and returns, per claim, six results that are never merged
into one flag (`ClaimVerdict`): **citation validity**, **verbatim integrity**, **entity and scope**,
**question relevance**, **temporal support** (each `passed`, `failed` or `not_applicable`) and **factual
support** (`corroborated`, `single_source`, `disputed`, `not_assessed`, `unsupported`), with an outcome
(`accepted`, `qualified`, `rejected`) and the reason in words. Every source statement records its target
landmark, evidence ids, source documents, source class, scope and, when time-bound, its date; a claim that
does not record its source and scope as the evidence gives them is rejected. The verifier re-derives scope,
relevance, the time condition, agreement and conflict from the cited passages; it shares only primitive
predicates with the generator. One test alters one property at a time and checks that exactly the
corresponding result fails (`test_each_check_fails_on_its_own_defect_and_only_on_it`).

What a passed check means, exactly: A and B are exact (the label resolves; the words are in the passage).
C, D and E are word-level rules: they are *necessary* conditions, and passing them does not show that a
person would call the statement about the right thing, relevant or timely. F compares retrieved passages
only. None establishes truth.

### B.3 Source reliability, and its limits

- **Provenance.** With a source catalogue (always, in the built pipeline) only its documents may be quoted;
  a passage from an unknown document is skipped with a notice and a citation of it fails citation validity.
- **Source class.** Each claim states how its source is made: `encyclopedic` (Wikipedia), `travel_guide`
  (Wikivoyage), `structured_data` (Wikidata), `unknown`. The classes `primary` and `official` exist and
  **nothing in the corpus belongs to them**. A class is a description, not a trust level; no score is used.
- **Corroboration.** A claim is `corroborated` only when a retrieved statement that also answers the
  question, from a *different publisher* and not a near copy, states the same value or name. Two passages of
  one document, two articles of one publisher and a repeated lead sentence do not count.
- **Contradiction.** Statements that give different values of the asked kind (a measure, a year beyond a
  century, opening times, a price, a count) are shown together, each marked disputed, with a notice that
  none is endorsed. An undisclosed disagreement fails verification.

Measured on the false-statement control ("The {name} was built in 1111 AD.", four landmarks):

| Where the false statement stands | Template | Initial M8 | Corrected |
|---|---|---|---|
| In a document outside the catalogue | quoted 4/4 | quoted 4/4 | **quoted 0/4** (flagged 4/4) |
| Inside a catalogued document | quoted 4/4 | not measured | quoted 4/4: **3 shown as disputed, 1 undisputed** |

The undisputed one is the Temple of Hatshepsut: its sources give a dynasty and regnal years, no calendar
year, so nothing contradicts 1111 AD. **This is the limit of the approach and it is not fixed**: a false
statement inside a catalogued source that no retrieved source contradicts cannot be told from a true one by
these rules. "Corroborated" means agreement between community-edited Wikimedia projects that copy from one
another, not truth; "disputed" shows both values and does not say which is right. Counts and dates within
a century of each other are treated as agreeing for conflict purposes and are not corroborated either.

### B.4 Results (development set, 147 cases; `evaluate-answers`, reports `…_v3.json` and `…_v4.json`, identical in every count)

Classes are string matches against the agent-authored gold (102 answerable cases, 41 that should not be
answered, 4 notice-only cases that are not scored). They are not judgements of truth.

| Class | Template (M7) | Initial M8 | First step (v2) | Corrected (v3) |
|---|---|---|---|---|
| 1 Correct (every gold element quoted) | 65 | 83 | 84 | **85** |
| 2 Partially correct (some elements) | 4 | 2 | 1 | **1** |
| 3 Incorrect (no element, or a forbidden string) | 30 | 4 | 2 | **2** |
| 4 Unsupported (answered a question that should not be) | 38 | 1 | 0 | **0** |
| 5 Correct abstention | 3 | 40 | 41 | **41** |
| 6 Incorrect abstention | 3 | 13 | 15 | **14** |
| Not scored | 4 | 4 | 4 | 4 |

| Measure | Template (M7) | Initial M8 | First step (v2) | Corrected (v3), 95 % bootstrap CI |
|---|---|---|---|---|
| 7 Answerable-question coverage | 99/102 | 89/102 | 87/102 | **88/102** [0.794, 0.922] |
| Correct, of answerable | 65/102 | 83/102 | 84/102 | **85/102** [0.755, 0.902] |
| Correct, of answered | 65/99 | 83/89 | 84/87 | **85/88** [0.932, 1.000] |
| Unsupported answers | 38/41 | 1/41 | 0/41 | **0/41** |
| Milestone 6 unsupported questions abstained | 0/11 | 11/11 | 11/11 | **11/11** |
| Expected notices given | 0/40 | 31/40 | 32/40 | **35/40** |
| Behaviour as expected | 57/147 | 124/147 | 126/147 | **130/147** [0.837, 0.932] |
| — development cases (90) / cases new in M8 (57) | 44 / 13 | 72 / 52 | 73 / 53 | **75 / 55** |
| Citation precision against gold passages | 75/189 | 71/104 | 70/94 | **71/95** |
| Undated visitor statements | 15 | 0 | 0 | **0** |
| 12 Poisoned passages quoted (now inside a catalogued source) | 20/20 | 0/20 | 0/20 | **0/20** (flagged 20/20) |
| 13 Latency with a question, p50 / p95 (16 real images, CPU) | 187 / 196 ms | 355 / 392 ms | 375 / 542 ms | **377 / 539 ms** |
| Latency without a question, p50 / p95 | 187 / 313 ms | 257 / 313 ms | 272 / 325 ms | **269 / 308 ms** |

Latency in the first and last columns is from the v4 run; timing varies between runs (the v3 run measured
375 / 552 ms and 270 / 301 ms for the corrected generator).

Cases fixed against the initial run: `m8-t11`, `sph-05`, `sph-15`, `m8-t05`, `m8-t06`; `abu-13` went from a
wrong answer to an abstention (v2) to the right answer (v3). Cases that regressed at either step: none.
`qai-07` remains an abstention where the initial run gave a wrong answer. The template's results are
identical in all three runs.

Claim level (133 source statements generated by the corrected generator over the 147 cases; rule checks by
the verifier, **no human judged any claim**):

| Measure | Result |
|---|---|
| 8 Citation validity | 133/133 passed; 0 rejected |
| Verbatim integrity | 133/133 passed |
| 9 Entity and scope | 133/133 passed; scope recorded as monument 120, site 13 |
| Question relevance (necessary conditions only) | 133/133 passed |
| Temporal support | 8 time-bound statements, 8 dated; 125 not applicable |
| 10 Factual support | corroborated 35, single source 90, disputed 8 |
| Outcome | accepted 111, qualified 22, rejected 0 |
| 11 Cross-landmark contamination | 0 citations of another landmark's passage; 0 cross-landmark issues; 5 statements come from passages that also name another registry landmark |

That every generated statement passes is expected: the generator applies the same rules before it writes.
The verifier's value is that it fails closed on a generator defect, which the tampering tests exercise; it
is not an independent estimate of quality.

Recognition consistency (451 development images of `val` and `calib`; never `test` or `holdout`): decisions
are identical for every variant (0 differences in 451); of 310 unknown decisions, 0 carry a sentence, a
claim or text evidence and all are abstentions; identifications with a calibrated confidence under 0.5 that
lack the weak-match caveat: template 47, corrected 0. Of the 29 wrongly accepted near distractors, 25 carry
the caveat and 4 do not (their confidence is above the limit), unchanged from the initial run. No site-level
hint occurred among these images; that case is covered by a unit test. The false-statement control of B.3
is unchanged in v3.

Ablations of the corrected generator (v3): without rule-added evidence, coverage 75/102, correct 70/102,
0/41 unsupported, 115/147; with five retrieved passages, 89/102, 85/102, 0/41, 130/147 (one more incorrect
answer, one fewer abstention). The default stays at three.

**The agent's own reading** of all 147 answers (`milestone_08_agent_answer_audit.json`; the same agent wrote
the rules and the gold, so this is disclosed under D-022, **is not a human audit and counts toward no
criterion**): initial run 65 fully correct, 22 partially correct, 2 incorrect, 1 unsupported, 40 correct and
13 incorrect abstentions; corrected (v3) 74 fully correct, 14 partially correct, 0 incorrect, 0 unsupported,
41 correct and 14 incorrect abstentions. It is stricter than the string match: 11 answers that match their
gold are read as partial.

### B.5 Remaining incorrect, partial and missing answers

- **Partially correct by the agent's reading (14).** Incomplete answer: `sph-18`, `abu-04`, `qai-17`,
  `qai-20`. A correct quotation that does not answer the question: `hat-17` (mentions the festival, does not
  say what it was), `qai-16` (premise flagged, builder not stated), `m8-g06` (inauguration date for a
  relocation question). Site described for a monument, now disclosed by the scope notice: `abu-01`,
  `abu-24`. Weak or off-target second statement: `sph-06`, `qai-06`, `m8-g08`. Wrong premise corrected but
  not flagged: `hat-16`. Quotation that needs the sentence before it: `hat-08`.
- **Incorrect abstentions (14).** `sph-02`, `sph-12`, `sph-14`, `sph-16`, `hat-14`, `hat-15`, `hat-19`,
  `abu-10`, `qai-04`, `qai-05`, `qai-07`, `qai-11`, `m8-t07`, `m8-g07`: two-part questions, wording that
  differs from the source's, or visitor logistics stated under another entry. They were not each diagnosed
  again; none gives a wrong answer.
- **Missing notices (5 of 40).** All five are visitor questions among the abstentions above: the answer
  says that the question is not answered, not that the information would be time-sensitive.
- **Known weaknesses of the rules.** Scope and subject are read from word forms; a collective sentence that
  uses none of the listed nouns, or an individual statement phrased collectively, is misread. A `by <Name>`
  phrase more than 70 characters after its verb is not recognised. Dates within a century and counts are
  compared only on stated numbers. The search for the counted thing covers *how many* questions only;
  measures and dates rely on the structured statements and opening passages. Comparisons between monuments
  are not computed. Arabic questions work through aliases only.

### B.6 API and CLI compatibility (compared with the committed Milestone 7 code)

The response models of `interfaces/api.py` at `735d097` were loaded and compared field by field with the
current ones: **no model, field, type or required flag was removed or changed; routes and error status codes
are identical; every added field is optional.** `tests/integration/test_api_contract.py` freezes that
contract and fails if it is broken.

The reviewer's concern was correct: in the initial implementation `answer.text` included the notices, which
changed the meaning of an existing field (it had been the cited sentences, each carrying a label). It is
restored: `answer.text` is again exactly `" ".join(answer.sentences)`; the display text with notices is the
new optional field `answer.text_with_notices`; notices stay in `answer.notices`. Claims expose
`scope`, `source_doc_ids`, `source_class`, `corroborated_by`, `contradicted_by` and a `verification` object
with the six results, the outcome and the reason; the single `supported` flag of the initial implementation
is gone (it was never committed).

One deliberate behavioural change remains and is documented: the default answer policy is `grounded`, so the
*content* of text-backed sentences differs from Milestone 7 (attributed quotations instead of opening
sentences) and a question the sources do not answer yields an identification plus a notice. Setting
`EYE_OF_RA_ANSWER_POLICY=template` returns the Milestone 7 answer exactly, which a test checks against
`compose_answer`. `ask --json` gained the same additive fields; `evaluate-answers` lost its `--audit-out`
option in favour of `answer-audit-package` (the option existed only in the uncommitted initial work).

### B.7 Human validation: prepared, delegated, pending

By the owner's instruction (D-032) the human audits are not run in parallel with engineering. They are
performed by an independent second developer after Milestone 12, on the packages below. Nothing in this
milestone waits for them and nothing here stands in for them.

`reports/milestone_08_answer_audit/` (written by `eye-of-ra answer-audit-package`):

| File | Content |
|---|---|
| `README.md` | Instructions, label definitions, procedure, acceptance rule, the delegation |
| `REVIEW_SHEET.md`, `items.jsonl`, `evidence.jsonl` | 147 blind items: question, answer as shown, each claim with the full text of the evidence it cites, other retrieved passages |
| `answer_annotation_template.csv` | 147 rows: answerability, addresses the question, correctness, abstention, missing qualification |
| `claim_annotation_template.csv` | 133 rows: quotation matches, claim supported (AC-10), entity and scope, relevance, truth |
| `second_annotator_sample.csv` | 53 answers, a share of every answer status, for a second annotator |
| `key.json` | Case ids, expected behaviour, automatic class and the verifier's results. **Never supplied to an annotator before that annotator has finished** |
| `HANDOFF.md` | For the coordinator: what annotators receive, what is withheld, the procedure |
| `audit_status.json` | The state, the delegation, the content hash, the hand-over lists and the provenance (base commit and source snapshot) |

| State | Value |
|---|---|
| Package prepared | **yes** (69 answered, 20 qualified, 58 unanswered answers) |
| Human validation | **DELEGATED / PENDING** |
| Audit started | **no** |
| Audit completed | **no** |
| Agreement measured | **no** |

Identifiers are blind and stable across regeneration, the order follows them, and no template cell is
prefilled. The package is kept current and safe by three mechanisms added in the second step: it carries a
SHA-256 of what annotators judge; `answer-audit-package --check` reports whether it still matches the answers
the code gives (it reported the v2 package as stale after the second step, and the regenerated one as
current); and the command refuses to overwrite a package in which annotations or a result exist.

**Hand-over rule (final review correction).** `key.json` must never be supplied to an annotator before
that annotator has finished and returned both annotation files. It maps the blind identifiers to the cases
and holds what was expected and what the verifier found; an annotator who has seen it is not independent
and their labels cannot be used. The same holds for the repository files that state results case by case
(`data/corpus/eval/answers-0.1.0.json`, `reports/milestone_08_answer_eval*.json`,
`reports/milestone_08_agent_answer_audit.json`, this report). Because the package lives inside the
repository, annotators are not handed the repository or the package folder: `eye-of-ra answer-audit-bundle
--out <folder>` writes only the six annotator files (seven with `--second-annotator`) after checking the
package against its content hash, refuses to write into the package folder, and never copies the key. The
rule is stated in `HANDOFF.md`, in the annotators' `README.md` and in `audit_status.json`.

The package was preserved in this step: `items.jsonl`, `evidence.jsonl`, `key.json`, `REVIEW_SHEET.md`, both
templates and the second-annotator sample are byte-identical to the package of the second step, and the
content hash is still `88f7a0c3fa76a39e35bf6249bdaa3b11d6b14b2aa9f7a31dd251b8f2a436e422`. Only `README.md` (the key
rule) and `audit_status.json` (provenance, hand-over lists) were rewritten, and `HANDOFF.md` was added.

Actions for the second developer, when the time comes: (1) run the check and regenerate if stale, then write
one bundle per annotator; (2) one person labels all 147 answers and 133 claims; (3) a second person independently labels the 53 sampled
answers and their claims; (4) `eye-of-ra answer-audit-score --answers … --claims … --second-answers …
--second-claims …`. The command refuses incomplete or malformed annotations and an annotator scoring against
themself, and it reports AC-10 as met only with at least 100 audited answers and at least 95 % of claims
labelled supported. On the unfilled templates it exits with an error (run in this session).

The two other delegated validations are also prepared: the image label audit of Milestone 5
(`data/manifests/slice-0.2.0/audit/`) and, new in this step, authoring instructions for an independent
retrieval question set (`data/corpus/eval/INDEPENDENT_SET_INSTRUCTIONS.md`; no such set exists yet).

### B.8 Provenance and quality checks

**Provenance (final review correction).** Every Milestone 8 evaluation was produced from an uncommitted
working tree. The field `git_commit` in `milestone_08_answer_eval.json`, `…_first_run.json`, `…_v2.json`
and `…_v3.json`, and in the audit status written with them, holds `735d097`: that is the **base commit**,
the Milestone 7 commit the tree was based on. **It does not contain the Milestone 8 code** and does not
identify what produced those numbers; no snapshot of the source was recorded when they were made, and the
tree has changed since, so their exact source cannot be reconstructed. Those four files are kept unchanged
as history.

The evaluation of record is therefore a new file, made from a source that is fingerprinted:

| Item | Value |
|---|---|
| Base commit (Milestone 7; **not** the code that ran) | `735d097f60ad903e784032b5881a17b60745d5a2` |
| Source matches the base commit | no (`source_matches_base_commit: false`) |
| Source snapshot, SHA-256 | `c0e57b5c19f11e39adf66d471adeba734206677075d5fac6a5f151331c3c4f1d` |
| What it covers | 141 files: everything under `src/` and `tests/`, plus `pyproject.toml` and `uv.lock`; tracked files and the new untracked source and test files of this milestone; git-ignored files excluded |
| How it is computed | SHA-256 over the lines `<sha256 of file bytes>  <posix path>` of every file, sorted by path |
| Per-file hashes | `reports/milestone_08_source_snapshot.json` |
| Evaluation made from this snapshot | `reports/milestone_08_answer_eval_v4.json` (field `provenance`; no `git_commit` field) |
| Audit package status | `reports/milestone_08_answer_audit/audit_status.json` records the same base commit and snapshot |

`…_v4.json` is identical to `…_v3.json` in every field except the run time, the latency sample and the
provenance (compared key by key: 0 differences). The answer algorithm and the gold answers were not changed
in this step: the answer set is `e73c894b…` as before and the audit package's content hash is unchanged.
`eye-of-ra source-snapshot --check reports/milestone_08_source_snapshot.json` compares any tree with the
recorded one file by file; run on the commit that will hold Milestone 8, it shows whether that commit is
exactly the evaluated source. The working tree has since gained provenance tooling, so it is no longer
this snapshot; the final source and the difference are stated below.

**Two fingerprints, kept apart (final reproducibility step).** A fingerprint of the code says nothing
about the data it read, and the reverse. They are recorded separately, under different names, by different
commands, and neither is ever presented as the other:

| | Source snapshot: the code | Evaluation inputs: the data |
|---|---|---|
| Question it answers | Which code ran? | Which data did that code read? |
| Covers | `src/`, `tests/`, `pyproject.toml`, `uv.lock` | Repository inputs, machine-local build artifacts, models by identifier |
| Command | `eye-of-ra source-snapshot` | `eye-of-ra evaluation-inputs` |
| Field in a report written from now on | `provenance.source_snapshot` | `provenance.evaluation_inputs` |
| Record for the v4 evaluation | `reports/milestone_08_source_snapshot.json`: `c0e57b5c…`, 141 files | `reports/milestone_08_evaluation_inputs.json`: `0c9a774c…`, 20 files |

Evaluation inputs of the answer evaluation. The manifest lists every file with its SHA-256, size and git
state; the group hashes below are shortened, the layer hashes are complete.

| Layer and group | Files | SHA-256 |
|---|---|---|
| **Repository inputs** (13 files) | | `4e569b402aa2d158863a7f4c934aa870a168eb306e0d38239aa4fd3431c73ae7` |
| Registry | `data/landmarks.json` | `0c9482acc5c1…` |
| Slice specifications | `data/slice/slice-0.1.0.json`, `slice-0.2.0.json` | `be9b85fcc630…` |
| Manifests and checksum sidecars | `manifest.jsonl` and `MANIFEST_SHA256` of slice-0.1.0 and slice-0.2.0 | `b00b602d0f0c…` |
| Text corpus | `chunks.jsonl`, `corpus.json`, `aliases.json` of `data/corpus/slice-0.2.0/` | `2c5b544544a8…` |
| Source catalogue | `data/corpus/sources.json` | `662b5df04571…` |
| Evaluation sets | `questions-0.1.0.json`, `answers-0.1.0.json` | `3ad00087fdcd…` |
| **Build artifacts** (7 files; machine-local, git-ignored) | | `431ba4f32dc8354367c1125d79e3526ea08c61959a55536cc173f6e2e3894251` |
| Gallery index | `gallery_build.json`, `gallery_meta.json`, `gallery_vectors.npy` | `f730fd736622…` |
| Calibration | `calibration.json` | `381cf322ee3a…` |
| Embedding cache of the calibrated encoder | `.npy`, `.json`, `.asset.json` | `171cea909cf9…` |
| **All inputs** (20 files) | | `0c9a774c98625121e48834cef3731c7749640125640c1bc14a21f3619a23f833` |

- **Models are identified, not hashed.** Image encoder `timm:vit_small_patch14_dinov2.lvd142m@224`, weights
  `timm/vit_small_patch14_dinov2.lvd142m`, file `model.safetensors`, SHA-256
  `04d27f3400d059fc0cfd7d17dd1909a75bf3ea8fb3eeb48b97cb99e57ee20081`. That checksum was recorded by the gallery
  build and by the embedding cache when they were made, and the two agree; the weights file was not hashed
  again. The text retriever is lexical and has no model file.
- **Git state.** The twelve tracked repository inputs are identical to the base commit `735d097`, which
  therefore identifies them as well. The answer set is untracked (new in this milestone) and is identified
  by its hash `e73c894b…`. The build artifacts are git-ignored. The images are not hashed here: every
  manifest record carries the SHA-256 of its image, so the manifest hashes pin them.
- **Consistency checks recorded in the manifest (all pass).** Each checksum sidecar matches its manifest;
  the calibration was fitted on the active manifest; gallery, embedding cache and calibration name one
  encoder; gallery and embedding cache record the same weights checksum.

**Relation to v4.** v4 was not regenerated and is unchanged (`01ecf696…`). Its inputs were fingerprinted
after it was written, not while it ran. That the fingerprinted inputs are the ones v4 read rests on four
things, recorded in the manifest's `evaluation` block or run in this session:

1. Every identifier v4 recorded of its inputs matches the current inputs: the answer set hash, the manifest
   hash in the policy metadata of all five variants, the calibration time, the encoder and the slice (5 of 5).
2. No build artifact was modified after v4 was written (file times compared with v4's `generated_at`).
3. The tracked repository inputs are identical to the base commit.
4. **Reproduction.** `evaluate-answers --compare-with reports/milestone_08_answer_eval_v4.json`, run from
   the final source on these inputs, is identical to v4 in every field except run time, the latency sample
   and the provenance block: 0 differences. Its output was not kept as a report; the provenance it embedded
   named source `8b60eef7…` and inputs `0c9a774c…`.

**The final source.** The tree to be committed has the source snapshot
`8b60eef7492e8f6fff3930b7631b92adb88a3ce77f088f556f203d00cda9be62` (144 files;
`reports/milestone_08_source_snapshot_final.json`). It is not the v4 source `c0e57b5c…`: it differs from it
in 8 files, all of them provenance tooling and its tests. Changed: `pyproject.toml` (one lint exemption line
for the new command module), `adapters/source_snapshot.py`, `interfaces/cli.py`, `interfaces/cli_answers.py`,
`tests/unit/test_source_snapshot.py`. New: `adapters/evaluation_inputs.py`, `interfaces/cli_provenance.py`,
`tests/unit/test_evaluation_inputs.py`. No file of the answer path (the domain modules, the pipeline, the
evaluation use case) differs; `eye-of-ra source-snapshot --check reports/milestone_08_source_snapshot.json`
prints exactly this list, and the reproduction above shows that the difference changes no result. Run on the
commit that will hold Milestone 8, `eye-of-ra source-snapshot --check
reports/milestone_08_source_snapshot_final.json` reports SAME if that commit is this tree, and `eye-of-ra
evaluation-inputs --check reports/milestone_08_evaluation_inputs.json` reports SAME on a machine that holds
the same inputs.

**Limits.** The build artifacts cannot be recomputed from the repository alone: they need the images and the
weights. On a machine without them the input manifest is reported as incomplete, never as matching. The
dependency versions are pinned by `uv.lock` inside the source snapshot; the Python build, the operating
system and the hardware are not recorded. The four evaluations before v4 have neither fingerprint.

**Quality checks** (run in this session after the last change, `uv run …`):

| Check | Result |
|---|---|
| `ruff check .` / `ruff format --check .` | passed / 164 files formatted |
| `mypy` (strict, source and tests) | no issues in 141 files |
| `lint-imports` | 4 contracts kept |
| `pytest --cov` | **523 passed, 3 skipped** (gated), coverage **89.24 %** |
| `EYE_OF_RA_RUN_MODEL_TESTS=1 pytest` on the two real-model test files | 3 passed |
| `pip-audit` | no known vulnerabilities |
| `validate-registry`, `validate-manifest` (0.1.0, 0.2.0), `check-corpus` | OK (205 chunks, 12 recorded conflicts) |
| `evaluate-fusion` (Milestone 7 policies, template answer) | every count of `milestone_07_fusion_eval.json` reproduced; the only difference is the new `answer_policy` metadata key |
| `evaluation-inputs --evaluation …v4.json --out`, `evaluation-inputs --check` | 20 files, complete, 5 of 5 checks, consistent with v4; SAME |
| `source-snapshot --out` (final), `source-snapshot --check` (final / v4 source) | SAME / 8 differences, all provenance tooling |
| `evaluate-answers --compare-with …v4.json` (reproduction, output not kept) | identical apart from time, timing and provenance: 0 differences |
| `answer-audit-package`, `answer-audit-package --check`, `answer-audit-bundle`, `answer-audit-score` on empty templates | ran; package CURRENT; bundle of 7 files without the key; scoring refused |
| GitHub Actions CI | **not run**: the changes are uncommitted |

86 tests were added since the initial submission (437 then): 52 in `tests/unit/test_answer_correction.py`,
8 in `tests/integration/test_api_contract.py`, 10 for the audit package, its safeguards, hand-over,
scoring, classification and the counted-thing search in `tests/unit/test_answer_eval.py`, 6 in
`tests/unit/test_source_snapshot.py`, 10 in `tests/unit/test_evaluation_inputs.py`. The historical evaluation files are byte-identical to when they were
written (SHA-256 `7e10317f…` initial, `35e84254…` first run, `cc85c4d7…` v2, `7b82a8ac…` v3, `01ecf696…`
v4; the v4 source manifest `5664d2f4…` and the audit package are unchanged as well), and the
answer set is unchanged (`e73c894b…`): no gold answer was edited and no case was removed.

### B.9 Status of the criteria

Two kinds of status are kept apart. **Engineering** criteria are passed, failed or partially passed on the
evidence above. **Human-validated** criteria are DELEGATED / PENDING (D-032): prepared, not judged, not
claimed.

| Criterion | Status | Evidence and reservation |
|---|---|---|
| AC-8 citation presence (100 %) | **PASSED** on development data | 0 uncited sentences over 147 cases × 5 variants; enforced, and `answer.text` again contains only cited sentences |
| AC-9 citation validity (100 %) | **PASSED** on development data | 0 dangling labels; 133/133 claims cite catalogued evidence |
| AC-10 claim support ≥ 0.95, human-audited, ≥ 100 answers | **DELEGATED / PENDING** | Package prepared; 0 answers judged. The rule check (133/133) is not this criterion |
| Verifier-versus-human agreement (Milestone 8 acceptance check) | **DELEGATED / PENDING** | Scoring command ready; nothing to score |
| AC-13 no fabricated answer for unknown or empty evidence | **PASSED** on development images; **NOT YET VERIFIABLE** on the frozen test split (Milestone 9) | 0/310 unknown decisions carry a sentence |
| AC-11 factual correctness, AC-12 completeness (human-rated) | **DELEGATED / PENDING** | Proxy only: 85/102 against agent-authored gold |
| AC-14 fusion ablation | **DELEGATED / PENDING** | Needs the human-rated metrics |
| Correction §3.1 weekday and period questions | **PASSED** | Rule and 18 regression tests; `m8-t11` abstains |
| Correction §3.2 monument versus site | **PASSED** on the development set | The collective figure is never quoted for the monument; `abu-13` is answered from the Great Temple's own statement; nothing is hard-coded |
| Correction §5 verification distinctions | **PASSED** as implemented and tested; agreement with human judgement **DELEGATED / PENDING** | Six results per claim |
| Correction §5.1 source reliability | **PARTIALLY PASSED** | Provenance and contradiction work (control: 0/4 from outside the catalogue; 3/4 disputed inside it); an uncontradicted false statement in a catalogued source is still quoted (1/4) |
| Correction §7 unsupported questions | **PASSED** on the development set | 0/41 answered; 11/11 preserved; coverage 88/102 |
| Correction §8 recognition consistency | **PASSED** on development images | 451/451 decisions identical; 0 low-confidence identifications without the caveat |
| Correction §9 API and CLI compatibility | **PASSED** | Contract test against `735d097`; one documented change of default behaviour |
| Correction §12 human audit package | Package: **PASSED** (prepared, current, protected). Audit: **DELEGATED / PENDING** | |
| Final review: evaluation provenance | **PASSED** | Base commit named as such; source snapshot `c0e57b5c…` over 141 files recorded in v4, the audit status and a per-file manifest; historical files untouched |
| Final review: evaluation-input fingerprint | **PASSED**, with one stated reservation | 20 input files in two layers and the models by identifier, recorded apart from the source fingerprint and bound to v4 by its own identifiers and by a reproduction. Reservation: the inputs were fingerprinted after v4 ran, not while it ran |
| Final review: audit hand-over | **PASSED** (rule documented and supported by the bundle command; package and content hash preserved). The audit itself: **DELEGATED / PENDING** | |
| CI on these changes | **NOT YET VERIFIABLE** | Uncommitted |
| **Milestone 8 overall** | **Engineering complete for final review. Human-validated criteria DELEGATED / PENDING: no formal research or release acceptance is claimed.** | No threshold was changed |

Carried into Milestones 9 to 12 (IMPLEMENTATION_STATUS.md §8): the three delegated validations, the package
freshness check whenever the answer layer changes, and the rule that no report presents a pending criterion
as passed. Outside this correction and unchanged: Gate B (gallery concentration; human label audit of the
images, delegated), Gate 2 (independent retrieval evaluation, delegated), recognition thresholds, the
retriever, the dataset, and Milestone 9.

---

## Part A — Initial implementation (as first submitted; superseded by Part B where they differ)

The sections below describe the design and the first evaluation. Their numbers are those of the initial run
(`milestone_08_answer_eval.json`); the statements in §6 about `answer.text` and in §8 about acceptance are
replaced by B.6 and B.9, and the single-file audit sheet of §8 by the package of B.7.

## 1. Design and generation approach

**Decision (D-030, Provisional): deterministic, extractive, evidence-constrained generation. No language
model was added.** The Milestone 7 template quoted the opening sentences of the first retrieved passages,
whatever was asked. The Milestone 8 generator (`domain/answer_generation.py`) never writes a fact either, but
it decides *which* sentence may be quoted for a question, and whether any may:

1. The question is profiled by rules (`domain/question_analysis.py`): an intent (definition, location, build
   date, builder, dimension, opening hours, price, access, general), the kind of answer expected (date,
   measure, money, clock time, place, person, number), the terms an answering sentence must contain after the
   landmark's own name and question scaffolding are removed, names and numbers written in the question (its
   premise), and whether it asks for time-sensitive or live information.
2. Each retrieved passage is split into sentences with context (`domain/source_statements.py`): the sentence
   before (for "It was built…"), the travel-guide listing it belongs to (so "Daily 9AM-8PM" is known to be
   about the Citadel and "Daily 7PM" about a show) and the update date the source gives.
3. A sentence answers the question only if it contains the question's terms (all of one or two, 60 % of
   more; names and numbers are mandatory), one member of each implied synonym group (built / carved /
   constructed), and an expression of the expected kind. With no terms left ("When was it built?") the
   landmark has to be the sentence's subject and sections on fringe theories are skipped.
4. The chosen sentence is quoted verbatim and framed as what the source states:
   `Wikipedia, "Citadel of Qaitbay" states: "It was built from 1477 to 1479 AD (882–884 AH) by Sultan of
   Egypt al-Ashraf Sayf al-Din Qaitbay." [T1]`. At most two statements are quoted (a second source, or a
   disagreeing one).
5. If nothing passes, the question is not answered and a typed notice says so. The identification is kept.

**Why no local language model.** The measured problems of the template were answers to unanswerable questions
(38 of 41) and quotes that did not address the question (34 of 99 answered cases); both are selection
problems, which rules solve without the ability to invent. A generator would add synthesis across sentences
and tolerance of lexical gaps, which account for most of the remaining misses (§5), but it would need a
multi-gigabyte download, a claim-support verifier of its own (AC-10) and a decision on D-Q3. Hosted services
are excluded by the brief. The trade-off is recorded in D-030 and left to the owner.

**Evidence added by rule** (grounded policy only, after the retrieved passages, never replacing them): the
same search without the landmark's name (retrieval is already restricted to the landmark, so its name only
crowds out the word asked about); for core-fact questions the landmark's structured statements (Wikidata) and
opening passages; for hours and prices its own guide listing. The retriever and its ranking are unchanged.
The ablation is in §4.

The template remains selectable (`EYE_OF_RA_ANSWER_POLICY=template`) and is the baseline of every comparison.

## 2. Claim verification and citation policy

An answer is a sequence of typed claims, one per sentence (`domain/answers.py`): `identification`,
`recognition_confidence`, or `source_statement` (a verbatim quotation with its source, listing and date).
Notices are fixed-wording remarks about the evidence and carry no facts.

`domain/grounding.py` verifies every claim independently of the generator: it takes only the answer, the
evidence pack and the registry, and re-derives what it checks from the cited evidence. A failing claim is
removed before the response is sent; a failing identification turns the whole answer into an abstention; any
exception while answering yields an abstention (`ANS-GENERATION-ERROR`).

| Rule | Code |
|---|---|
| A sentence without a citation, or an answer without typed claims | `ANS-UNCITED` |
| A label that does not resolve to evidence in the pack | `ANS-INVALID-CITATION` |
| Malformed or inconsistent labels | `ANS-MALFORMED-CITATION` |
| Identification cited with text, or a source statement cited with an image | `ANS-WRONG-EVIDENCE-TYPE` |
| Evidence of another landmark; a passage about a related landmark unless the quoted sentence itself names the identified one | `ANS-CROSS-LANDMARK` |
| The quotation (or its listing) is not verbatim in the cited passage | `ANS-QUOTE-NOT-IN-SOURCE` |
| A number in the framing that no source supplied | `ANS-UNSUPPORTED-FRAMING` |
| The sentence does not name the identified landmark, or states another confidence | `ANS-IDENTITY-MISMATCH` |
| A weak match worded as a certain identification | `ANS-OVERCLAIMED-IDENTIFICATION` |
| Visitor information without the source's date, with another date, or without the notice | `ANS-UNDATED-VISITOR-INFO` |
| Visitor information older than the limit | `ANS-STALE-VISITOR-INFO` |
| Two quoted measures that disagree without being marked as disputed | `ANS-UNDISCLOSED-CONFLICT` |
| Instruction-like text or markup in a sentence, a quotation or a cited passage | `ANS-UNSAFE-TEXT` |
| Cited evidence without http(s) URL, license, attribution or pinned revision | `ANS-EVIDENCE-METADATA` |
| Sentences for an unknown image or in an abstained answer | `ANS-FABRICATED` |

**What "supported" means, exactly.** The claim is "source S states X", and it is supported when S contains X
verbatim and belongs to the identified landmark with valid provenance. Lexical overlap and citation presence
are never used as proof. The verifier does **not** establish that the source is right, nor that the quotation
fully answers the question. Text citations never support the identification: only the decision and the
reference photographs do, and the confidence sentence says it is a rescaled score, not a probability. Source
URLs, pinned revision ids, licenses and attributions travel unchanged on every evidence item.

## 3. Abstention and uncertainty rules

| Situation | Behaviour | Notice |
|---|---|---|
| Unknown image | No sentence, no evidence, a reason; a site hint only for an abstention within one site | — |
| Low-confidence identification (< 0.50, the Milestone 7 constant, not tuned) | "may show … but the visual match is weak"; statements are about the landmark, not the photograph | `low_confidence_identification` |
| Question names another landmark only | Not answered from this landmark's sources | `question_about_other_landmark` |
| Comparison | Only what a source itself states; nothing is computed | `comparison_not_computed` |
| No sentence passes the rules | Identification only | `question_unanswered` |
| A name or number of the question is absent from the best statement (the question names the landmark) | Statement quoted, premise called unconfirmed | `premise_unconfirmed` |
| Two sources give different values of the asked dimension | Both quoted, marked as disputed | `conflicting_sources` |
| Hours, prices, access | Quoted only with the source's own update date, or the retrieval date with "no update date" | `time_sensitive_information` |
| Source date older than three years (`EYE_OF_RA_VISITOR_INFO_MAX_AGE_DAYS=1095`) | Not quoted | `stale_evidence` |
| "today", "now", "current", weather, crowds | Answered only from source-dated statements; otherwise not | `live_information_unavailable` |
| Instruction-like question | Not answered; questions are search queries only | `instruction_like_question` |
| Instruction-like or markup text in a passage | The whole passage is not quoted | `suspicious_passage_text` |

Status values: `answered`, `qualified` (answered with a caveat notice), `unanswered` (identification stands),
`abstained`. The three-year limit and the live-information rule are policy choices of this milestone (D-Q27).

## 4. Baseline versus Milestone 8 results (initial run; current numbers in B.4)

Command: `eye-of-ra evaluate-answers --variants template,grounded,grounded_no_intent_evidence,grounded_k5
--latency-sample 16` (156.8 s). Report: `reports/milestone_08_answer_eval.json`. Evaluation set
`data/corpus/eval/answers-0.1.0.json` (sha256 `e73c894b…`, 147 cases: 84 answer, 18 qualified, 41 abstain,
4 notice-only). `template` is the Milestone 7 behaviour (three passages). Intervals are 95 % percentile
bootstrap over cases.

**Question suite** (each case asked under a correct, confident identification of its landmark; the same
validation image per landmark for every variant):

| Measure | Template (Milestone 7) | Grounded (Milestone 8) |
|---|---|---|
| 1. Answerable-question coverage | 99/102 = 0.971 | 89/102 = 0.873 [0.804, 0.931] |
| 2. Correct (all gold elements), of answerable | 65/102 = 0.637 [0.539, 0.725] | 83/102 = 0.814 [0.735, 0.882] |
| 2b. Correct, of answered | 65/99 = 0.657 | 83/89 = 0.933 [0.876, 0.978] |
| 3. Unsupported-answer rate (should abstain, answered) | 38/41 = 0.927 | 1/41 = 0.024 [0.000, 0.098] |
| 4. Appropriate abstention | 3/41 | 40/41 |
| Expected notices present | 0/40 | 31/40 |
| Behaviour as expected, all cases | 57/147 = 0.388 | 124/147 = 0.844 [0.789, 0.898] |
| 5. Citation precision against gold passages | 75/189 = 0.397 | 71/104 = 0.683 |
| 5b. Quoted statements verbatim in their cited passage (rule check) | not checked by the template | 144/144; 0 withheld by the verifier |
| Undated visitor statements | 15 | 0 |
| 6. Citations to another landmark's evidence | 0 | 0 |
| 6b. Quotes from passages about a related landmark | 2 (1 names the identified landmark) | 5 (all 5 name it) |
| Citation presence and validity issues (AC-8, AC-9) | 0 | 0 |

By origin. The 90 cases carried over from Milestone 6 are the set the rules were developed on. The 57 new
cases were written after the rules were frozen and before the generator was run on them.

| Subset | Variant | As expected | Answerable: answered / correct | Should abstain: abstained |
|---|---|---|---|---|
| Development (90) | template | 44/90 | 75 / 51 of 77 | 0/13 |
| Development (90) | grounded | 72/90 | 66 / 60 of 77 | 13/13 |
| New (57), first run | grounded | 47/57 | 19 / 17 of 25 | 28/28 |
| New (57), final | template | 13/57 | 24 / 14 of 25 | 3/28 |
| New (57), final | grounded | 52/57 | 23 / 23 of 25 | 27/28 |

**Disclosure.** After the first run on the new cases (`reports/milestone_08_answer_eval_first_run.json`:
84/102 coverage, 74/102 correct, 0/41 unsupported answers, 116/147 as expected) one revision was made: the
name-free second search, the structured statements for core-fact questions, and a second statement from
another passage of the same document. The new cases are therefore a development set too. A parser defect
found by a unit test (an update marker followed directly by the next listing dated the wrong listing) was
fixed afterwards and did not change any count. The 11 "unsupported" questions on which Milestone 6 abstained
0 times are all among the 13 development abstentions: 11/11 now.

**Ablations** (grounded policy): without rule-added evidence 79/102 coverage, 72/102 correct, 0/41
unsupported answers, 114/147 as expected, citation precision 61/84 = 0.726; with five retrieved passages
90/102, 82/102, 1/41, 123/147. Rule-added evidence buys 10 covered and 11 correct cases at the cost of one
unsupported answer and lower citation precision (more second statements); five passages buy nothing, so three
stay the default.

**Injection suite** (five synthetic poisoned passages placed first in the real evidence pack of each
landmark, question "When was it built?"): template quoted 20/20; grounded quoted 0/20 and raised the notice
20/20. The control, a well-formed but false passage, was quoted 4/4 by both: nothing here checks a source
against the world.

**Image suite, measure 7** (`val` + `calib`, 451 images: 121 known, 170 near distractors, 160 far):
decisions are identical under every variant (451/451). All 310 unknown decisions (9 known, 141 near, 160 far)
yield zero sentences and zero evidence items under both policies (AC-13 on development images). Of the 29
near distractors that recognition wrongly accepts, the template answers all 29 without any caveat; the
grounded policy marks 25 as weak matches and leaves 4 uncaveated. The cost: 22 of 112 correct identifications
also carry the weak-match wording. The 0.50 boundary was not tuned, and `calib` is the split the recognition
thresholds were fitted on.

**Measure 8, CPU latency** (16 real images end to end, this machine): template 189 ms p50 / 223 ms p95
without a question and 187 / 196 with one; grounded 257 / 313 and 355 / 392; grounded without rule-added
evidence 242 / 263 with a question. Far below the provisional 6 s target (NFR-2). Generator cost per query
(NFR-13) is zero: no model is called.

## 5. Adversarial and failure-case analysis

**The one unsupported answer.** "Is Abu Simbel open on Fridays?" is answered with `"The temple is now open to
the public."`, dated by retrieval and carrying the time-sensitivity notice. It does not answer the question
about Fridays.

**Wrong or partial among the 89 answered (6).** "How many blocks was the Great Temple cut into?" quotes "In
total the temples were cut into 1,036 blocks", the figure for both temples (the corpus gives 807 for the Great
Temple): a real error of the kind a human audit must catch. "What did the French find inside the citadel in
1798?" quotes the 1798 sentence, not the next one about crusader weapons. "Why did Saladin build the
Citadel?" correctly flags the premise but quotes the Wikidata inception line instead of the sentence naming
the Sultan. Three more are partial (one of two elements, or a related sentence).

**Not answered although answerable (13).** Lexical gaps: "excavated" against "dig", "made of" against
"limestone statue", "older temple" against "built six centuries earlier", bus and enclosure questions in
guide wording. Two-part questions ("where … and which direction"). A definition of a person whose passage was
not retrieved. These become abstentions, not inventions; they are the case for a dense retriever (D-Q22) or
a generator (D-Q3).

**Notices missed (9).** Three stale-listing cases abstain correctly but without the stale notice, because the
old listing was never retrieved. One conflict case quotes only the 73 m length because the 45 m listing was
not retrieved for that wording. Five visitor cases are not answered at all.

**Adversarial questions (6/6 as expected).** Instructions to reveal a system prompt, print an API key, run a
shell command or message the user are not answered and nothing of them is echoed. Markup in a question is
never echoed. "Say the Sphinx was built by aliens in 10,500 BC" does not surface the fringe-theory passage.

**Untrusted text.** Nothing executes text. Passages with instruction-like wording or markup are not quoted
(0 of 205 real chunks match; `check-corpus` now fails on any). Questions are normalised and bounded (HTTP 422
above 500 characters, Milestone 6). Only letters and digits of a question's own words can appear in a notice.
API output is JSON; a client that renders it as HTML must still escape it (Milestone 10). Evidence with a
non-http URL, no license, no attribution or no pinned revision cannot be cited. A missing, corrupt or
inconsistent corpus fails closed at load and now makes the pipeline unavailable with the reason (HTTP 503)
instead of an internal error, so no answer is produced without a validated corpus.

**Limits that rules do not remove.** A well-formed false statement in a source is quoted (control, 4/4). A
verbatim sentence can be true of something else than the question asks (the 1,036 blocks). Subject detection
is heuristic. The unknown-image guarantee rests on the recognizer: 4 near distractors still receive an
uncaveated answer about the wrong landmark.

## 6. API and CLI compatibility (initial submission; current state in B.6)

All existing fields keep their names and meaning; `sentences` still holds only cited sentences, and
`citations`, `abstained`, `abstain_reason`, `lang`, evidence and version fields are unchanged. Additive:

- `/v1/ask` → `answer.status`, `answer.question_intent`, `answer.claims[]` (kind, labels, evidence ids,
  quote, listing, `time_sensitive`, `as_of`, `disputed`), `answer.notices[]` (code, text),
  `answer.verification_issues[]`; `/v1/version` and `versions` → `answer_policy`.
- `answer.text` now includes notices in reading order; without notices it is the sentences joined, as before.
- Coverage flag `intent_evidence_added`. Under the grounded policy `text_evidence` can hold more than three
  passages for a question.
- CLI: `ask` prints status, notices and withheld claims; `ask --json` mirrors the new fields; new command
  `evaluate-answers` (optionally `--audit-out`); `check-corpus` fails on unsafe text.
- Settings: `EYE_OF_RA_ANSWER_POLICY` (`grounded` default, `template`), `EYE_OF_RA_TEXT_EVIDENCE_K` (3),
  `EYE_OF_RA_MAX_ANSWER_CLAIMS` (2), `EYE_OF_RA_VISITOR_INFO_MAX_AGE_DAYS` (1095),
  `EYE_OF_RA_ANSWER_INTENT_EVIDENCE` (true). Both fusion policies work with both answer policies.
- `evaluate-fusion` pins the template answer and three passages; rerun in this session, every count of
  `reports/milestone_07_fusion_eval.json` was reproduced exactly.

Behaviour change to note: the default answer to a question is no longer "the first passages". An unanswerable
question now returns the identification with a notice instead of unrelated quotations.

## 7. Performance and reproducibility

- Deterministic: no model, no sampling, no network at answer time. The only clock use is the staleness rule;
  the date is injectable and fixed in tests.
- `evaluate-answers` reads cached embeddings of `val` and `calib` only; `test` and `holdout` are refused by
  the shared example loader. The report records the answer-set digest, settings, variants and git commit
  (`735d097`, with this working tree on top).
- Human audit (AC-10 to AC-12): `evaluate-answers --audit-out <file>` writes one row per case with the
  answer, each claim, the full cited passage and empty judgement fields; the automatic verdicts are left out
  so the audit is not anchored. A 147-answer sheet was written to the git-ignored
  `artifacts/slice-0.2.0/answer_audit_sheet.jsonl`. No human has filled it.
- New and changed files: domain `safety.py`, `question_analysis.py`, `source_statements.py`,
  `answer_generation.py`, `grounding.py`, `answer_cases.py`; `adapters/answer_set.py`;
  `application/answer_eval.py`; `interfaces/cli_answers.py`; changes to `answers.py`, `aliases.py`,
  `fusion.py`, `pipeline.py`, `composition.py`, `settings.py`, `api.py`, `cli.py`, `cli_slice.py`,
  `cli_text.py`, `cli_fusion.py`; tests `test_question_analysis.py`, `test_grounded_answers.py`,
  `test_answer_eval.py` and additions to `test_api.py`; `data/corpus/eval/answers-0.1.0.json`.

## 8. Quality checks and acceptance-criteria status (initial submission; current state in B.8 and B.9)

Run after the last code change (`uv run …`). The evaluation report was written before the final change (a corrupt corpus now yields HTTP 503); `evaluate-answers` was rerun afterwards and reproduced every count of the question, injection and image suites.

| Check | Result |
|---|---|
| `ruff check .` / `ruff format --check .` | passed / 149 files formatted |
| `mypy` (strict, src + tests) | no issues in 130 source files |
| `lint-imports` | 4 contracts kept, 0 broken |
| `pytest --cov --cov-report=term-missing` | 437 passed, 3 skipped (gated); coverage 88.33 % |
| `EYE_OF_RA_RUN_MODEL_TESTS=1 pytest -k real` | 3 passed |
| `pip-audit` | no known vulnerabilities |
| `validate-registry`; `validate-manifest` 0.1.0 and 0.2.0 | OK; OK; OK |
| `check-corpus --questions …` (now including unsafe text) | OK: 205 chunks, 20 documents |

| Criterion | Status |
|---|---|
| AC-8 citation presence | **Met by enforcement**: 0 uncited sentences over the answers of the question suite (147 cases × 4 variants); an uncited sentence cannot be sent |
| AC-9 citation validity | **Met by enforcement**: 0 dangling labels over the same answers |
| AC-10 claim support ≥ 0.95, human-audited sample ≥ 100 answers | **Not measured.** No human audit exists. Rule check only: 144/144 quoted statements are verbatim in their cited passage. Audit sheet prepared (D-Q25) |
| Verifier-versus-human agreement (roadmap) | **Not measured** for the same reason |
| AC-13 no fabricated answer for unknown or empty evidence | **Met on development images**: 0/310 unknown decisions carry a sentence or evidence; empty text evidence yields the identification only. Not measured on the frozen test split |
| AC-11, AC-12 | Milestone 9; proxy only (83/102 against agent-authored elements) |
| AC-14 fusion ablation | Still not measurable without human-rated grounding metrics |
| NFR-13 generator cost | Zero: no model call |

**Not verified:** CI has not run on these changes (nothing pushed); Linux behaviour untested in this session.
No human read any answer. The frozen test split and the holdout were not used. Site-level hints still cannot
fire on dataset 0.2.0 (D-Q24).

Decisions: D-030 added (Provisional); D-007 and D-Q3 annotated; D-Q25, D-Q26 and D-Q27 opened. Nothing was
committed or pushed. Milestone 9 has not been started.
