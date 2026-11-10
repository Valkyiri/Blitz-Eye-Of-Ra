# Independent question set: instructions for the person who writes it

Status: **DELEGATED / PENDING** (DECISIONS.md D-032, D-Q23). Nothing in this directory was written or
checked by a person yet. `questions-0.1.0.json` and `answers-0.1.0.json` were written by the AI agent that
also wrote the retrieval and answer rules, and the rules were developed on them, so they are development
sets. Gate 2's independent retrieval evaluation and every research-grade claim about retrieval or answers
need a set that the agent has never seen. This file says how to produce one. It is preparation only.

## What to produce

1. **A held-out question set**, `questions-independent-0.1.0.json`, in the format of `questions-0.1.0.json`:
   - at least 15 questions for each of the four slice landmarks (`lm_great_sphinx`, `lm_hatshepsut_temple`,
     `lm_abu_simbel_great_temple`, `lm_qaitbay_citadel`), 60 or more in all;
   - spread over the categories listed in the header of `questions-0.1.0.json` (identity, description,
     location, history, visitor, alias, ambiguous, premise, conflict, unsupported);
   - at least three `unsupported` questions per landmark: questions a visitor would plausibly ask whose
     answer is **not** in the corpus (`"expected": "abstain"`, empty `gold_chunk_ids`).
2. **A relabelling of a sample of the existing set**: for every fifth question of `questions-0.1.0.json`
   (18 questions), your own list of the chunk ids that state the answer, written without looking at the
   `gold_chunk_ids` already in the file. Save it as `questions-0.1.0-relabel.json` with the same entries
   and your ids.

## How to write the questions

- Write each question **before** running the system on it and before reading the existing question files.
  Use your own wording; do not paraphrase the existing questions.
- Write from what a visitor would ask, then look for the answer in the corpus
  (`data/corpus/slice-0.2.0/chunks.jsonl`, one JSON object per line with `chunk_id`, `landmark_id`,
  `section` and `text`). Gold passages are the chunk ids whose text *states* the answer; a chunk that only
  mentions the topic is not gold.
- If no chunk states the answer, the question is `unsupported`. Do not drop it: those questions measure
  whether the system declines to answer.
- Include questions that name the landmark by another name or spelling, questions with a wrong premise,
  and questions about a neighbouring monument.
- Record in `notes` anything a later reader needs: why a passage is gold, or what trap the question sets.

## Format of one entry

```json
{
  "question_id": "ind-sph-01",
  "question": "…",
  "landmark_id": "lm_great_sphinx",
  "gold_chunk_ids": ["chk_…"],
  "category": "history",
  "expected": "answer",
  "notes": ""
}
```

The file header needs `version`, `created`, `corpus`, `method` (who wrote it and how, in your own words) and
`categories`, as in `questions-0.1.0.json`. Use a pseudonym in `method` if you prefer.

## Checking and running

```bash
uv run eye-of-ra check-corpus --questions data/corpus/eval/questions-independent-0.1.0.json
```

```bash
uv run eye-of-ra evaluate-retrieval --questions data/corpus/eval/questions-independent-0.1.0.json --out reports/retrieval_eval_independent.json
```

The first command fails if a gold id does not exist in the corpus. The second writes Recall@k, MRR and nDCG
with confidence intervals for the independent set; report it next to the development-set numbers, never in
their place. Agreement between your relabelling and the existing gold is the share of the 18 questions on
which the two lists overlap, reported with the questions on which they do not.

## What this does not cover

The answers the system gives are audited separately with the blind package in
`reports/milestone_08_answer_audit/`, and the image labels with the package in
`data/manifests/slice-0.2.0/audit/`. IMPLEMENTATION_STATUS.md lists all delegated validations and their
state.
