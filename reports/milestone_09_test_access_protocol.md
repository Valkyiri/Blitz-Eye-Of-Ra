# Milestone 9 — Test-access protocol

**Sections 1 to 5 were written before the frozen test split was accessed; section 6 records the run.** (This rests on the author's account: the file was untracked at the time and is not hashed in the preregistration, whose own `protocol` list is.) This document states the rules; the machine-readable
record of what was frozen is [milestone_09_preregistration.json](milestone_09_preregistration.json) and the
record of the access itself is [milestone_09_test_access_ledger.json](milestone_09_test_access_ledger.json).
Decision D-033 records the protocol; the code is `src/eye_of_ra/domain/split_access.py` (rules),
`src/eye_of_ra/adapters/split_access_ledger.py` (ledger) and `src/eye_of_ra/interfaces/cli_gate3.py`
(commands). The protocol makes access explicit, single and recorded. It is not a security boundary: a
person can delete the ledger or construct a grant in code, and both would show in the repository history.

## 1. What is protected

| Split | Rule | Enforced by |
|---|---|---|
| `holdout` | Never read, sampled, scored, visualised or inspected, through Milestone 12. No grant opens it. | `require_access` refuses it with or without a grant; `gate3-evaluate` accepts only `val`, `calib` or `--final`; the loader drops holdout manifest rows and never copies holdout vectors out of the embedding cache (`load_embedding_subset`) |
| `test` | Scored once, by the preregistered Gate 3 batch. | Every scoring path (`fit_and_score`, `run_benchmark`, `evaluate_slice`, `evaluate_policy`, `evaluation_examples`, `run_gate3`, the predicted-landmark retrieval condition) refuses `test` without a `FrozenSplitGrant`; only the ledger adapter issues one |
| `val`, `calib` | Development, selection, tuning, debugging, rehearsals. | Default of every evaluation command |

The commands that scored the test split in Milestones 4 and 5 (`evaluate-slice`, `benchmark --phase final`,
`evaluate-retrieval --predicted-split test`) no longer do: `evaluate-slice` takes `--split val|calib`, the
other two refuse. Their earlier outputs under `reports/` are unchanged.

## 2. Prior exposure, stated plainly

The test split of dataset 0.2.0 is **not untouched**. Milestone 5 scored four recognition candidates on it
once (D-025, [milestone_05_slice_eval.json](milestone_05_slice_eval.json)), among them the production
policy evaluated here, and the production policy was retained with those numbers known. The recognition
results of Gate 3 are therefore a **reproduction on an already seen split**, not a first look. What has not
been run on the test split before: visual evidence retrieval, text retrieval under the predicted landmark,
answers, and every ablation other than the recognition rules. Apart from the gated
regression test described below, no command read test images after Milestone 5 or during Milestone 9 before
the final run.

The text question set (90 questions) and the answer set (147 cases) are agent-authored and were used during
development (D-Q23, D-Q25). They are not a held-out test set. The frozen part of the evaluation is the
image split; every text and answer score is a string match or a rule check against that gold.

### Deviation recorded before the freeze

A gated regression test, `tests/integration/test_pipeline_real.py`, had pinned since Milestone 5 the
decisions of **nine test-split images** (four accepted known images, three rejected near-OOD images, one
rejected far-OOD image, one ambiguous Giza view), all of them published in the Milestone 5 report. It ran in
the gated quality checks of Milestones 5 to 8, so the statement in IMPLEMENTATION_STATUS.md §7 that no
command had read the test split since Milestone 5 was not exact. During Milestone 9 it was run **once more
by mistake**, on 2026-11-10 at about 13:08 UTC, while its pins were being moved to calibration-split images
(the script that rewrote the file had failed, and the unchanged test ran). The run loaded those nine images
through the production pipeline and printed pass or fail only: no metric was computed, nothing was inspected
and nothing was changed because of it. The pins are now calibration-split images, checked against the
manifest before any image is loaded, and the ambiguous-view pin is dropped. The Gate 3 batch had not started
and the ledger was empty. This is disclosed as a deviation from the rule in §3.1; it gives no information
that Milestone 5 had not already published.

## 3. Order of work

1. **Develop on `val` and `calib` only.** The batch is rehearsed with
   `eye-of-ra gate3-evaluate --split val` and `--split calib`; rehearsal output goes to the git-ignored
   `artifacts/<slice>/gate3/` and is never a result. Unit tests run the whole batch, the test split and
   ambiguous images included, on synthetic data.
2. **Freeze.** When the code is final and the quality checks are green, the rehearsals are run once more with
   that code, the batch code is read once by an independent reviewer for defects that only test data could
   trigger, and `eye-of-ra gate3-preregister` writes the preregistration: the plan (variants, suites, seed,
   number of bootstrap replicates, the eight ablations with their hypotheses, the acceptance rules), the
   production configuration (recognizer, rule, thresholds, encoder, retriever, fusion and answer policy), and
   four fingerprints: the source snapshot (code), the evaluation-input fingerprint (data, artifacts and models
   by identifier), the manifest and the calibration file.
3. **Run once.** `eye-of-ra gate3-evaluate --final`:
   - takes no path: the preregistration, the ledger and the result have one fixed location each
     (`reports/milestone_09_preregistration.json`, `…_test_access_ledger.json`, `…_gate3_eval.json`), so a
     second ledger or a second result file cannot be named to get a second run;
   - builds everything that does not depend on the test split first (pipelines, corpus, question sets,
     gallery index, the gallery and calibration vectors), so that a missing artifact is found before the
     split is opened;
   - is refused unless the plan and the production configuration in the code equal the preregistered ones
     and the four fingerprints equal the disk; a refusal leaves no ledger entry;
   - writes the start of the run to the ledger **before any test image is loaded or scored**. The ledger
     file is created exclusively, so of two runs started together only one is granted;
   - runs the five stages in one process (recognition, images, text retrieval, anchored questions, end to
     end), saving each stage's result as soon as it exists; only stage names are printed while it runs;
   - saves the complete stage results, and only then derives the comparison of the two decision paths, the
     error taxonomy and the acceptance table from them. These are pure functions of the stage results: a
     defect in them cannot cost the evaluation and needs no second read of the test split;
   - writes the result to `reports/milestone_09_gate3_eval.json` (refused if the file exists) and closes the
     ledger entry with the SHA-256 of that file.

   What is touched before the grant, stated exactly: the manifest is one JSON Lines file for all splits and
   is parsed whole (by the pipeline builder for the gallery's provenance, and by the loader); the
   preregistration records how many test images of each label status it lists; and the image ids of the
   test rows are compared with the id list of the embedding cache, so that an incomplete cache is found
   before the split is opened. No vector, score, decision or label of a test image is used before the
   ledger entry exists. Holdout rows are discarded when the manifest is parsed.
4. **No second run.** A ledger entry of any status closes the test split. If the run fails or is
   interrupted after access, the failure is recorded in the ledger with the stages that completed, and the
   work stops: nothing is rerun, repaired and rerun, or rerun "to improve results". A process that is killed
   outright leaves its entry as `started`; that closes the split as well.
5. **No selection from test results.** The production configuration stays as preregistered whatever the
   batch shows. Changes suggested by the results are recorded as open decisions for a later dataset version.

## 4. What may change after the run

The result file, the preregistration and the ledger are immutable. The report and its figures are rendered
from the result file (`eye-of-ra gate3-report --update`, verified by `--check` and by the test suite). If any
file under `src/`, `tests/`, `pyproject.toml` or `uv.lock` has to change after the run, the result keeps the
source snapshot it was made with, and the report states both snapshots and lists the changed files.

## 5. Reproduction at Gate 4 (Milestone 12)

AC-16 asks for a reproduction of this report from a clean clone. That is a second read of the test split and
is **not** covered by this protocol's single grant: it needs an explicit owner go-ahead, its own ledger entry,
the unchanged preregistration, and a comparison with the recorded result that replaces nothing. It is not
implemented in Milestone 9.

## 6. Record of the run (added after it)

| Time (UTC, 2026-11-10) | Event | Evidence |
|---|---|---|
| 14:24:09.401 | Preregistration written (SHA-256 `7c1e15aa…`) | file timestamp; `registered_at` |
| 14:24:20.969 | `uv run eye-of-ra gate3-evaluate --final` launched | creation time of the run log; run id `gate3-final-20261110T142421Z` |
| 14:24:31.552 | Ledger created with the entry of the run, status `started` | file creation time; `started_at`; first line of the run log |
| 14:24:37.185 | First stage output (recognition) saved | file creation time |
| 14:41:15 | Ledger entry closed as `completed` with the SHA-256 of the result (`e5d25488…`) | ledger; hash of the result file |

A check of the ledger made five seconds after launch found no ledger file, because the command first builds
everything that needs no test data and opens the ledger only then. The owner asked for an investigation
before anything else was done. It was carried out with read-only operations while the run was still in its
last stage and without reading any stage output: the process was running; the ledger held one entry whose
preregistration hash and four fingerprints equalled the preregistration; the ledger's creation time precedes
the first stage output by 5.6 seconds; in the frozen source the ledger entry is written
(`interfaces/cli_gate3.py`, `load_inputs`, the call to `authorize`) before the test rows are selected and
their vectors loaded. The run was therefore not marked protocol-invalid, and the owner approved reading the
result. The source snapshot after the run is still `fbc62a32…`.

Nothing was rerun. The test split of dataset 0.2.0 is closed.

Three times belong to the start of the run and are easily confused: the command was launched at 14:24:21 (the run id), the result file's `started_at` is 14:24:23 (the command began to prepare what needs no test data), and the ledger's `started_at` is 14:24:31 (test access opened).
