# Answer audit: handing the package over

For the person who coordinates the audit, not for annotators.

## The rule

**`key.json` must never be supplied to an annotator before that annotator has finished and returned both
annotation files.** It maps the blind identifiers to the evaluation cases and holds what each case expected,
how the answer was classified automatically and what the system's own verifier found. An annotator who has
seen it is no longer independent: their labels cannot be used for claim support (AC-10), for correctness or
for agreement, and the audit has to be repeated by someone else.

## What an annotator receives

- `README.md`
- `REVIEW_SHEET.md`
- `items.jsonl`
- `evidence.jsonl`
- `answer_annotation_template.csv`
- `claim_annotation_template.csv`

The second annotator receives the same files and `second_annotator_sample.csv`, and never the first
annotator's files. `eye-of-ra answer-audit-bundle --out <folder>` writes exactly these files to a folder
outside the package (add `--second-annotator` for the second person) after checking that the package is
intact; it never copies `key.json`.

## What no annotator receives before finishing

- `key.json`
- `data/corpus/eval/answers-0.1.0.json`
- `reports/milestone_08_answer_eval*.json`
- `reports/milestone_08_agent_answer_audit.json`
- `reports/milestone_08_grounded_answers.md`

These repository files state, case by case, what was expected or found. The package lives inside the
repository, so do **not** hand an annotator the repository, or the whole package folder, while they are
annotating: hand them the bundle. If the project is handed over together with the audit, the bundle goes
first and the rest follows when the annotation files are back.

## Procedure

1. `eye-of-ra answer-audit-package --check` reports CURRENT (this package: 147 answers,
   133 claims, content hash `88f7a0c3fa76a39e35bf6249bdaa3b11d6b14b2aa9f7a31dd251b8f2a436e422`). If it reports STALE,
   regenerate the package before anyone starts.
2. Write a bundle for each annotator and give each only their bundle.
3. Collect each annotator's two files into `annotations/` of this package.
4. Only now is `key.json` used: `eye-of-ra answer-audit-score` reads it to compare the labels with the
   verifier's results. Annotators may see it after their files are in.
5. If `key.json` or one of the files above reached an annotator early, record that in `annotations/` and do
   not use that annotator's labels.
