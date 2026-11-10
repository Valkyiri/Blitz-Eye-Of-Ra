# Milestone 9 — Research validation, ablations and benchmarking (Gate 3)

**Status:** the preregistered Gate 3 batch ran once on the frozen test split of dataset 0.2.0. Every
criterion that can be measured without a person is measured below with its numerator and denominator, and with a 95 % interval where one can be
computed. Gate 3 is **not declared passed**: AC-10, AC-11, AC-12 and AC-14 need independent human
judgement and are DELEGATED / PENDING (D-032) ; of the automatic criteria one is not met (AC-4) and one is met only in part (AC-1) (§14, §15).
Gate B remains **OPEN**. Gate 2's independent evaluation remains **OPEN**.

Every table between `gate3` markers is generated from
[milestone_09_gate3_eval.json](milestone_09_gate3_eval.json) by `eye-of-ra gate3-report --update` and
verified by `eye-of-ra gate3-report --check` and by the test suite; the prose around the tables is written
by hand from the same file. The five figures are generated from that file as well, into
`reports/milestone_09_plots/`. They are **not stored in git**: D-008 keeps images out of the repository and
makes no exception for generated figures (D-Q32). `eye-of-ra gate3-report --update` writes them, and their
SHA-256 values are in [milestone_09_reproducibility.json](milestone_09_reproducibility.json).

## 1. Executive summary

**What was done.** One preregistered batch (`gate3-final-20261110T142421Z`, 2026-11-10, 1011 s) evaluated the
production pipeline, seven other recognition configurations and eight other pipeline configurations on the
400 images of the frozen test split: 91 known images from 26 photographers, 124 near-OOD lookalikes, 143
far-OOD images and 42 ambiguous Giza views. Plan, thresholds, seed and fingerprints were frozen beforehand;
the access is in the ledger; nothing was rerun and no configuration was changed because of the results.

**What the numbers say.**

- **The recognizer names the right monument; unknown detection is the weak point.** The recognizer names the right monument
  for 90 of 91 known images (0.989 [0.978, 1.000]). The deployed policy then rejects 16 of the 91 (0.176
  [0.000, 0.344]; the calibration target is 0.05), so deployed accuracy is 75/91 = 0.824 [0.656, 1.000].
  Fifteen of the 16 rejected images come from one photographer, which is why the interval is that wide.
- **Far-OOD images are never accepted (0/143). Near-OOD lookalikes are accepted one time in four**
  (31/124 = 0.250 [0.118, 0.377]; target 0.15): 22 are pyramids taken for the Sphinx, 5 are a sea fort taken
  for Qaitbay. AC-4 is not met and AC-1 is met only for the recognizer. AC-3 (macro-F1 0.913 [0.851,
  1.000]) and AC-5 (near-OOD AUROC 0.912 [0.850, 0.992], far-OOD 1.000) are met at the point estimate, with
  intervals that contain their targets.
- **These recognition numbers reproduce every aggregate of Milestone 5.** Milestone 5 scored the same policy on
  the same split, so this is a confirmation, not a first measurement. One figure differs: top-1 before
  rejection on the test split is 90/91 here, where the Milestone 5 report states 91/91; the cause is not
  established (§12).
- **Evidence retrieval.** The true landmark is among the five nearest gallery images for 91/91 known images
  (AC-6). The lexical hybrid retriever finds a gold passage for 68 of 79 answerable development questions
  (0.861 [0.772, 0.937], AC-7 oracle). With the landmark the recognizer decided, on test images, the rate is
  0.704 [0.549, 0.918]; 325 of the 532 misses are the questions of rejected images.
- **For unknown decisions and for questions labelled unanswerable the system says nothing; what it
  delivers is cited.** Over 800 image answers
  and 3314 image–question pairs: no answer for an unknown decision says anything (0 in 1077 opportunities,
  AC-13), no question labelled unanswerable is answered (0/919), every delivered sentence carries a citation
  (9250/9250, AC-8) and every citation resolves to evidence of the returned pack (33546/33546, AC-9). These
  are checks of form: they do not say that a cited passage supports its sentence, or that the sentence is
  true.
- **Wrongly accepted images do get answers.** Each of the 31 accepted lookalikes receives two quoted
  statements about the monument it was taken for; 29 carry the weak-match caveat and two do not. Thirty-six
  of the 42 ambiguous Giza views are identified as the Great Sphinx and answered, 26 of them without a
  caveat; the site-or-abstain rule counts them as correct without checking that the view shows the Sphinx
  (§5, §13).
- **String-match correctness.** By string match against agent-authored gold, 1584 of 2304 answerable pairs
  are answered correctly (0.688 [0.546, 0.879]): 0.830 when the image is recognised, 0.964 of the pairs that
  get an answer. The Milestone 4 configuration answers 0.475 of them correctly and answers 713 of the 919
  unanswerable ones.
- **Ablations.** Most preregistered hypotheses hold. Two hold in direction without being established
  (fewer known rejections with a single threshold; hybrid over BM25 at Recall@5). One is refuted in part: in
  the production pipeline the fusion rules change no decision, no answer proxy and not the weak-match
  caveat; what they change is the composition of the supporting photographs (§8).

**What is not known.** Whether claims are entailed by their sources, true and complete (AC-10, AC-11, AC-12)
and whether fusion helps on those (AC-14) needs people and is DELEGATED / PENDING. The image labels are
agent-made and unaudited; the question and answer sets are development sets; the test split had been seen
for recognition (§13).

**Decision.** Gate 3 is not declared passed (§15). Nothing in the production configuration was changed.

## 2. Experimental methodology

**One batch, five stages, one split.** `eye-of-ra gate3-evaluate --final` ran the stages below in one
process, in this order, on the test split only; no stage output was read while the batch ran (the check
of the ledger described below read protocol lines and file timestamps only) and nothing was run a second
time. The same code was rehearsed on `val` and `calib` first; those rehearsals are not results.

| Stage | What it evaluates | Criteria |
|---|---|---|
| 1. Recognition | The production policy and seven other recognition configurations on every test image, from cached embeddings. Thresholds of the other configurations are fitted on the calibration split's known images at the 5 % false-rejection target, exactly as the production thresholds were. | AC-1 to AC-5 |
| 2. Images | Every test image through five pipeline variants, once with a fixed question (“When was it built?”) and once without one: nearest gallery images, composition of the supporting photographs, what is said for an unknown decision and for a wrongly accepted image, citations, agreement of decisions between variants. | AC-6, AC-8, AC-9, AC-13 |
| 3. Text retrieval | The 90-question retrieval set under two retrievers. With the landmark given (oracle), detected from the question, or unfiltered: no image is involved. With the predicted landmark: every known test image is paired with every answerable question of its true landmark and the passages are retrieved for the landmark the recognizer decided. | AC-7 |
| 4. Anchored questions | The 147 answer cases and the injection suite under one correctly and confidently identified **test** image per landmark, for nine pipeline variants: answer behaviour apart from recognition errors. | ablations; proxies of AC-10 to AC-12, AC-14 |
| 5. End to end | Every known test image asked every case of its true landmark, for three pipeline variants. A rejected image yields an abstention, a misidentified one an answer about another landmark; nothing is corrected. | AC-8, AC-9, AC-13; proxies of AC-10 to AC-12 |

**Test-access protocol.** The rules, the order of work and the prior exposure of the test split are in
[milestone_09_test_access_protocol.md](milestone_09_test_access_protocol.md); what was frozen is in
[milestone_09_preregistration.json](milestone_09_preregistration.json); the access is recorded in
[milestone_09_test_access_ledger.json](milestone_09_test_access_ledger.json). In short: the plan, the
production configuration, the thresholds, the seed and the number of replicates were frozen with the
fingerprints of the code and of the data before the batch loaded or scored any test image (the manifest's test rows had been parsed and counted,
and the regression test described below had run earlier that day); the command was refused unless
those fingerprints equalled the disk; the start of the run was written to the ledger before the split was
loaded; a ledger entry of any status closes the split. The reserved holdout was not read: its manifest rows
are discarded when the manifest is parsed and its cached vectors are never copied out of the embedding
cache.

**Two disclosures.** (1) The test split of dataset 0.2.0 was scored once before, in Milestone 5, with the
production policy among the candidates, and that policy was retained with those numbers known. The
recognition results here are a reproduction on an already seen split. (2) A gated regression test pinned the
decisions of nine test-split images published in Milestone 5; it ran in the gated quality checks of
Milestones 5 to 8 and once more, by mistake, during this milestone before its pins were moved to
calibration-split images (protocol §2). It printed pass or fail only.

**Verification of the run.** A check made five seconds after launch found no ledger yet, because the command
prepares everything that needs no test data before it opens the ledger. The owner had the run investigated
before any result was read: the ledger was created at 14:24:31.552 UTC and the first stage output at
14:24:37.185; the timeline is in protocol §6.

<!-- gate3:run -->
| Item | Value |
|---|---|
| Kind | gate3_final |
| Run | gate3-final-20261110T142421Z |
| Evaluated split | test |
| Dataset | slice-0.2.0, dataset 0.2.0, splits-slice-0.2.0-seed20261109 |
| Command | `uv run eye-of-ra gate3-evaluate --final` |
| Started / finished (UTC) | 2026-11-10T14:24:23Z / 2026-11-10T14:41:14Z |
| Duration | 1011.1 s |
| Stages completed | recognition, images, text_retrieval, anchored_questions, end_to_end |
| Preregistration | `reports/milestone_09_preregistration.json` SHA-256 `7c1e15aae33c84360de6cd409b578f5947e9276cb4228857135414770a262d25` |
| Base commit | `dc54169292623de7797e6ca7c5df0b2a0dd14624` |
| Source matches the base commit | no |
| Source snapshot (code) | `fbc62a32608034eeb53842461350240e0c05f3e152dec515166f359ffc6ba4a0` (158 files) |
| Evaluation inputs (data) | `0c9a774c98625121e48834cef3731c7749640125640c1bc14a21f3619a23f833` (20 files) |
| Manifest SHA-256 | `cffe0e4cc6b466fa90ba7746748fdfa4f1cc90e1f63db33fe4272bb6e8673410` |
| Calibration file SHA-256 | `ada1a376815cc7ad0f559ee98d9908d4f06e2b9075490af41bf255eddf800926` |
| Bootstrap | 1000 replicates, seed 20261109 |
| Holdout | not evaluated: the rows of splits other than the gallery, the calibration split and the evaluated split are discarded when the manifest is read, and their cached vectors are never copied out of the embedding cache |
<!-- /gate3:run -->

**What is a proxy.** Text and answer scores compare the system's output with agent-authored gold by string
matching (`domain/answer_cases.py`) or apply the rule checks of the claim verifier (`domain/grounding.py`).
They say whether a quoted sentence contains the expected string and whether a claim passes a rule; they do
not say whether a claim is entailed by its source or true. Where a criterion is defined on human judgement,
the proxy is reported beside the criterion and the criterion stays DELEGATED / PENDING.

**No selection from test results.** The production configuration is the preregistered one whatever the
batch showed. Changes the results suggest are listed as open decisions (§13, DECISIONS.md).

## 3. Frozen dataset and split information

Dataset 0.2.0 (`slice-0.2.0`, split version `splits-slice-0.2.0-seed20261109`) is a frozen extension of
0.1.0 (D-024): 3517 manifest records, 1405 admitted images, four landmark identities (Great Sphinx,
Mortuary Temple of Hatshepsut, Great Temple of Abu Simbel, Citadel of Qaitbay), each alone at its physical
site. Photographer groups are the unit of split assignment, so no photographer appears in two splits. The
gallery (232 indexed images) is the reference set; thresholds were fitted on `calib`; `val` and `calib` were
used for every development decision of Milestones 5 to 9.

<!-- gate3:dataset -->
| Evaluated images | Images | Photographer groups |
|---|---|---|
| Known landmark images | 91 | 26 |
| Near-OOD distractors | 124 | 42 |
| Far-OOD distractors | 143 | 98 |
| Ambiguous views | 42 | - |

Records loaded by split: calib 388, gallery 232, test 400; without a cached vector: 0.
<!-- /gate3:dataset -->

Limits of this dataset that bear on every number below:

- **Labels are agent-made.** All 1405 admitted images were reviewed by the AI agent alone; the independent
  human label audit is DELEGATED / PENDING (D-Q19). Recognition metrics are therefore not research-grade.
- **Gate B remains OPEN** on four gaps: three galleries exceed the 40 % single-photographer cap (Sphinx
  41.8 %, Hatshepsut 66.7 %, Abu Simbel 58.6 %; D-026) and the human label audit is pending.
- **Near-OOD categories differ between `calib` and `test`** because a photographer group is never split
  (D-Q20): some lookalike categories exist only in one of the two.
- **Ambiguous views** (42 Giza images) exist only in `test` and the holdout, and no site holds two evaluated
  identities, so site-level behaviour cannot be exercised (D-Q24).
- The **holdout** (141 images) is reserved through Milestone 12 and was not read.

## 4. Model and configuration provenance

<!-- gate3:configuration -->
| Setting | Value |
|---|---|
| Image encoder | `timm:vit_small_patch14_dinov2.lvd142m@224` |
| Recognizer | nearest_neighbour |
| Unknown-detection rule | similarity_and_margin |
| Similarity threshold | 0.686038 |
| Minimum margin | 0.111213 |
| Calibrated at | 2026-11-09T17:36:58 |
| Calibration target | known false rejection 0.05 on the calibration split |
| Text retriever | hybrid |
| Fusion policy | diverse |
| Answer policy | grounded |
| Retrieved passages | 3 |
| Maximum statements per answer | 2 |
| Rule-added passages | yes |
| Photographs per photographer in the evidence | 2 |
| Gallery index | 232 images |
<!-- /gate3:configuration -->

The code that ran is identified by the **source snapshot** in the run table (SHA-256 over every file under
`src/`, `tests/`, `pyproject.toml` and `uv.lock`, tracked or not); the base commit `dc54169` does not contain
it. The data it read is identified, separately, by the **evaluation-input fingerprint** (registry, slice
specifications, manifests with their checksum sidecars, text corpus, source catalogue, both evaluation sets,
gallery index, calibration file, embedding cache); the image encoder is identified by its model identifier
and the weights checksum recorded when the gallery was built, not hashed again. Both fingerprints were
frozen in the preregistration and compared with the disk before the run. Interpreter, platform and package
versions are in the result file (`environment`) and in
[milestone_09_reproducibility.json](milestone_09_reproducibility.json). No encoder, retriever, model,
dependency or download was added in this milestone; text retrieval is the lexical hybrid of D-028 (D-Q22
unresolved, §13).

## 5. Recognition results (AC-1 to AC-5)

The production policy (nearest neighbour; similarity at least 0.686 and margin at least 0.111, both fitted on
the calibration split in Milestone 5) gives, on the test split:

- **AC-1.** The nearest gallery landmark is the true one for 90/91 known images. The one exception,
  `img_f627a23c0de9f011` (Hatshepsut; nearest gallery image is of Abu Simbel at similarity 0.639, margin
  0.049), is rejected by the policy, so **no known image is accepted as another monument** (0/91). Charging
  rejections as errors, accuracy is 75/91 = 0.824 [0.656, 1.000].
- **Rejected known images: 16/91 = 0.176 [0.000, 0.344]**, against a target of 0.05 for each of the two thresholds. Each was fitted at its own 5 % quantile, so
  together they already rejected 4/58 = 0.069 of the calibration images (D-025). Twelve are Hatshepsut, three Abu Simbel, one the Sphinx; 15 of the 16 are from
  a single photographer and the other from a second, out of 26 photographer groups. Six fall below the
  similarity threshold and ten fail the margin only. The estimate is therefore mostly a statement about one
  person's photographs, and the interval reaches from no rejections to one in three.
- **AC-3.** Macro-F1 with a rejected known image counted as a miss is 0.913 [0.851, 1.000]; precision is 1.000 for every landmark and recall ranges from 0.613 (Hatshepsut) to 1.000 (Qaitbay).
  **This is computed over known images only**, as preregistered and as in Milestone 5. If the 31 accepted
  lookalikes are counted as false positives of the landmark they were taken for, precision is 0.463 for
  the Sphinx, 0.826 for Hatshepsut and 0.800 for Qaitbay, and macro-F1 is 0.784, below the target (0.726
  if the 36 ambiguous views accepted as the Sphinx count as well). Of the 142 test images the policy
  accepts, 75 are correct identifications of a known image. These readings were computed after the run
  and change no status.
- **AC-4.** Far-OOD: 0/143 accepted in all thirteen categories. Near-OOD: 31/124 = 0.250 [0.118, 0.377]
  accepted. With known rejection at 0.176 and near-OOD acceptance at 0.250, the criterion is not met. The matched reading below gives no sign that moving the similarity threshold would help: at the
  threshold that rejects at most 5 % of the test known images (0.639), 71/124 near-OOD images are accepted
  (0.573 [0.020, 0.872]; an interval too wide to rule anything out). That threshold is set by four images
  of the dominant photographer, and at it the Hatshepsut image whose nearest neighbour is Abu Simbel would
  be accepted as Abu Simbel.
- **AC-5.** AUROC of the similarity score is 0.912 [0.850, 0.992] against near-OOD and 1.000 [0.999, 1.000]
  against far-OOD (0.9997 before rounding). The criterion is read on the similarity alone, the
  preregistered rule score, although the deployed rule also uses the margin: similarity plus margin gives
  0.871 and the margin alone 0.701. The curve and the reliability bins are in the result file
  (`recognition.variants.production.risk_coverage` and `.reliability`). The expected calibration error of
  the stated confidence, computed on the 75 accepted known images only, is 0.408: it is a rescaled score.
  Of the 75 correct acceptances 28 carry the weak-match caveat; of the 31 wrong acceptances 2 do not (two
  Red Pyramid images at confidence 0.65 and 0.59).
- **AC-2 is not applicable**: each of the four landmarks is alone at its site. Of the 42 ambiguous Giza
  views, 6 are rejected and 36 are accepted as the Great Sphinx, the one Giza identity; none is placed at
  another site, which is what the site-or-abstain rule of D-015 checks (42/42, as in Milestones 4 and 5).
  The rule checks the site and nothing more: these 36 views are labelled as having no single evident
  subject, yet they receive a monument-level identification and quoted statements, and 26 of them carry no
  weak-match caveat. The system has no site-level answer to give on this dataset (site hints cannot fire
  with one identity per site, D-Q24).

Among the other configurations (thresholds fitted on calibration data in the same way), a single similarity
threshold rejects fewer known images (6/91) and accepts more lookalikes (48/124); the margin alone accepts
far-OOD images (8/143) and separates near-OOD poorly (AUROC 0.701); class prototypes accept 114 of 124
lookalikes and one far-OOD image. No configuration meets AC-4 on both sides, and none was selected: the
table is descriptive.

<!-- gate3:recognition_variants -->
| Variant | Top-1 before rejection | Accuracy as deployed | Macro-F1 as deployed | Known rejected | Near-OOD accepted | Far-OOD accepted | AUROC near | AUROC far |
|---|---|---|---|---|---|---|---|---|
| production | 90/91 = 0.989 [0.978, 1.000] | 75/91 = 0.824 [0.656, 1.000] | 0.913 [0.851, 1.000] | 16/91 = 0.176 [0.000, 0.344] | 31/124 = 0.250 [0.118, 0.377] | 0/143 = 0.000 [0.000, 0.000] | 0.912 [0.850, 0.992] | 1.000 [0.999, 1.000] |
| closed_set | 90/91 = 0.989 [0.978, 1.000] | 90/91 = 0.989 [0.978, 1.000] | 0.990 [0.983, 1.000] | 0/91 = 0.000 [0.000, 0.000] | 124/124 = 1.000 [1.000, 1.000] | 143/143 = 1.000 [1.000, 1.000] | 0.912 [0.850, 0.992] | 1.000 [0.999, 1.000] |
| nn_max_score | 90/91 = 0.989 [0.978, 1.000] | 85/91 = 0.934 [0.867, 1.000] | 0.973 [0.958, 1.000] | 6/91 = 0.066 [0.000, 0.133] | 48/124 = 0.387 [0.194, 0.564] | 0/143 = 0.000 [0.000, 0.000] | 0.912 [0.850, 0.992] | 1.000 [0.999, 1.000] |
| nn_margin | 90/91 = 0.989 [0.978, 1.000] | 77/91 = 0.846 [0.699, 1.000] | 0.925 [0.872, 1.000] | 14/91 = 0.154 [0.000, 0.300] | 66/124 = 0.532 [0.408, 0.663] | 8/143 = 0.056 [0.025, 0.095] | 0.701 [0.520, 0.908] | 0.958 [0.919, 0.998] |
| nn_combined | 90/91 = 0.989 [0.978, 1.000] | 81/91 = 0.890 [0.778, 1.000] | 0.950 [0.918, 1.000] | 10/91 = 0.110 [0.000, 0.222] | 46/124 = 0.371 [0.248, 0.478] | 0/143 = 0.000 [0.000, 0.000] | 0.871 [0.751, 0.981] | 0.999 [0.997, 1.000] |
| nn_similarity_and_margin_refit | 90/91 = 0.989 [0.978, 1.000] | 75/91 = 0.824 [0.656, 1.000] | 0.913 [0.851, 1.000] | 16/91 = 0.176 [0.000, 0.344] | 31/124 = 0.250 [0.118, 0.377] | 0/143 = 0.000 [0.000, 0.000] | 0.912 [0.850, 0.992] | 1.000 [0.999, 1.000] |
| prototype_similarity_and_margin | 85/91 = 0.934 [0.874, 1.000] | 83/91 = 0.912 [0.831, 1.000] | 0.939 [0.903, 1.000] | 4/91 = 0.044 [0.000, 0.083] | 114/124 = 0.919 [0.850, 0.965] | 1/143 = 0.007 [0.000, 0.022] | 0.856 [0.766, 0.995] | 0.999 [0.997, 1.000] |
| top3_mean_similarity_and_margin | 89/91 = 0.978 [0.956, 1.000] | 75/91 = 0.824 [0.714, 0.978] | 0.914 [0.874, 0.993] | 16/91 = 0.176 [0.021, 0.284] | 28/124 = 0.226 [0.099, 0.342] | 0/143 = 0.000 [0.000, 0.000] | 0.887 [0.811, 0.992] | 1.000 [0.999, 1.000] |
<!-- /gate3:recognition_variants -->

*Figure, generated and not in git: `milestone_09_plots/operating_points.svg` — Operating points of the recognition variants.*

<!-- gate3:per_landmark -->
| Landmark | Images | Correct | Wrong | Rejected | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| lm_great_sphinx | 20 | 19 | 0 | 1 | 1.000 | 0.950 | 0.974 |
| lm_hatshepsut_temple | 31 | 19 | 0 | 12 | 1.000 | 0.613 | 0.760 |
| lm_abu_simbel_great_temple | 20 | 17 | 0 | 3 | 1.000 | 0.850 | 0.919 |
| lm_qaitbay_citadel | 20 | 20 | 0 | 0 | 1.000 | 1.000 | 1.000 |
<!-- /gate3:per_landmark -->

*Figure, generated and not in git: `milestone_09_plots/similarity_margin.svg` — Decision scores of every evaluated image.*

**Near-OOD and far-OOD, by category** (production policy):

<!-- gate3:near_ood_categories -->
| Category | Images | Accepted | Rate | Accepted as |
|---|---|---|---|---|
| Category:Pyramids of Meroe | 29 | 15 | 0.517 | lm_great_sphinx 14, lm_hatshepsut_temple 1 |
| Category:Red Pyramid | 9 | 8 | 0.889 | lm_great_sphinx 8 |
| Category:Castello Maniace | 20 | 5 | 0.250 | lm_qaitbay_citadel 5 |
| Category:Temple of Kalabsha | 12 | 2 | 0.167 | lm_hatshepsut_temple 2 |
| Category:Sphinx of Memphis | 4 | 1 | 0.250 | lm_hatshepsut_temple 1 |
| Category:Bodrum Castle | 1 | 0 | 0.000 | - |
| Category:Bourtzi | 14 | 0 | 0.000 | - |
| Category:Byblos Castle | 14 | 0 | 0.000 | - |
| Category:Meidum Pyramid | 4 | 0 | 0.000 | - |
| Category:Mortuary Temple of Mentuhotep II | 7 | 0 | 0.000 | - |
| Category:Pyramid of Unas | 1 | 0 | 0.000 | - |
| Category:Temple of Dendur | 7 | 0 | 0.000 | - |
| Category:Temple of Seti I in Abydos | 2 | 0 | 0.000 | - |
<!-- /gate3:near_ood_categories -->

*Figure, generated and not in git: `milestone_09_plots/near_ood_categories.svg` — Near-OOD images accepted, by lookalike category.*

<!-- gate3:far_ood_categories -->
| Category | Images | Accepted | Rate | Accepted as |
|---|---|---|---|---|
| Category:Beaches | 21 | 0 | 0.000 | - |
| Category:Bicycles | 5 | 0 | 0.000 | - |
| Category:Coffee cups | 10 | 0 | 0.000 | - |
| Category:Dogs | 23 | 0 | 0.000 | - |
| Category:Domestic cats | 9 | 0 | 0.000 | - |
| Category:Forests | 9 | 0 | 0.000 | - |
| Category:Living rooms | 11 | 0 | 0.000 | - |
| Category:Passenger trains | 2 | 0 | 0.000 | - |
| Category:Pizzas | 22 | 0 | 0.000 | - |
| Category:Sailboats | 6 | 0 | 0.000 | - |
| Category:Skyscrapers | 8 | 0 | 0.000 | - |
| Category:Street food | 3 | 0 | 0.000 | - |
| Category:Waterfalls | 14 | 0 | 0.000 | - |
<!-- /gate3:far_ood_categories -->

**AC-4 read at matched false rejection.** The table below sets, per rule score, the threshold that rejects
at most 5 % of the *test* known images and reports false acceptance there. The threshold uses the test
labels, so this describes how separable the scores are; it is not an operating point anyone could deploy.

<!-- gate3:matched_false_rejection -->
| Variant | Rule score | Threshold | Known rejected | Near-OOD accepted | Far-OOD accepted |
|---|---|---|---|---|---|
| production | similarity_and_margin | 0.6393 | 4/91 = 0.044 | 71/124 = 0.573 [0.020, 0.872] | 0/143 = 0.000 [0.000, 0.000] |
| nn_max_score | max_score | 0.6393 | 4/91 = 0.044 | 71/124 = 0.573 [0.020, 0.872] | 0/143 = 0.000 [0.000, 0.000] |
| nn_margin | margin | 0.0609 | 4/91 = 0.044 | 87/124 = 0.702 [0.375, 0.839] | 33/143 = 0.231 [0.014, 0.375] |
| nn_combined | combined | 0.7211 | 4/91 = 0.044 | 79/124 = 0.637 [0.049, 0.794] | 0/143 = 0.000 [0.000, 0.000] |
| nn_similarity_and_margin_refit | similarity_and_margin | 0.6393 | 4/91 = 0.044 | 71/124 = 0.573 [0.020, 0.872] | 0/143 = 0.000 [0.000, 0.000] |
| prototype_similarity_and_margin | similarity_and_margin | 0.3441 | 4/91 = 0.044 | 112/124 = 0.903 [0.029, 0.977] | 1/143 = 0.007 [0.000, 0.020] |
| top3_mean_similarity_and_margin | similarity_and_margin | 0.5735 | 4/91 = 0.044 | 78/124 = 0.629 [0.041, 0.946] | 0/143 = 0.000 [0.000, 0.000] |
<!-- /gate3:matched_false_rejection -->

**Risk–coverage and reliability (AC-5).**

*Figure, generated and not in git: `milestone_09_plots/risk_coverage.svg` — Risk and coverage of the recognition score.*

*Figure, generated and not in git: `milestone_09_plots/reliability.svg` — Reliability of the stated confidence.*

## 6. Retrieval results (AC-6, AC-7)

**Visual evidence (AC-6).** For all 91 known test images the true landmark is among the five nearest gallery
images (1.000; the interval collapses because no miss was observed), and it is the nearest for 90. This is
the first measurement of AC-6 on test images. The supporting photographs differ by selection policy: with
diverse selection the 75 evidence packs draw on 3.33 photographers on average, none holds a near-duplicate
pair and one comes from a single photographer; with the first five hits the figures are 2.92, 18 pairs and 9
packs. No pack holds a photograph of another landmark.

**Text retrieval, landmark given (AC-7, oracle).** No image is involved, so these numbers equal the Milestone
6 numbers on the same 90-question development set: the hybrid retriever finds a gold passage in the first
five for 68 of 79 answerable questions (0.861 [0.772, 0.937]), BM25 for 63 (0.797 [0.709, 0.873]). The paired
difference is +0.063 [-0.013, 0.152] in Recall@5 (8 questions won, 3 lost) and +0.090 [0.024, 0.162] in MRR.
The eleven misses of the hybrid are `sph-03`, `hat-13`, `hat-15`, `hat-19`, `abu-04`, `abu-07`, `abu-10`,
`qai-04`, `qai-09`, `qai-10`, `qai-11`: six of the 33 history questions, three of the 11 visitor questions,
one of three conflict questions and one of four ambiguous ones.

**Text retrieval, landmark predicted (AC-7, end to end).** Each of the 91 known test images is paired with the
answerable questions of its true landmark: 1800 pairs. With passages retrieved for the landmark the
recognizer decided, a gold passage is in the first five for 1268 pairs (0.704 [0.549, 0.918]) under the
hybrid retriever and 1179 (0.655 [0.500, 0.872]) under BM25. Of the 532 misses of the hybrid, 325 are pairs
of the 16 rejected images, for which nothing is retrieved, and 207 are retrieval misses under a correct
identification (recall given a correct identification: 1268/1475 = 0.860 [0.764, 0.946]). No pair was
retrieved for a wrong landmark, because no known image was accepted as one. The two conditions answer
different questions and are not to be averaged: 0.861 is the retriever on its own, 0.704 is what a user of
the whole system gets on these images.

Retrieval is lexical. The dense retriever of D-Q22 was not added or evaluated: it needs a dependency and a
model download that no owner decision has authorised (§13).

<!-- gate3:visual_evidence -->
| Pipeline variant | Visual Recall@5 | Visual Recall@1 | Evidence packs | Mean photographs | Mean photographers | One-photographer packs | Near-duplicate pairs | Packs with another landmark |
|---|---|---|---|---|---|---|---|---|
| production | 91/91 = 1.000 [1.000, 1.000] | 90/91 = 0.989 [0.978, 1.000] | 75 | 5 | 3.33 | 1 | 0 | 0 |
| fusion_off | 91/91 = 1.000 [1.000, 1.000] | 90/91 = 0.989 [0.978, 1.000] | 75 | 5 | 2.92 | 9 | 18 | 0 |
| text_only | 91/91 = 1.000 [1.000, 1.000] | 90/91 = 0.989 [0.978, 1.000] | 75 | 0 | 0 | 0 | 0 | 0 |
| template | 91/91 = 1.000 [1.000, 1.000] | 90/91 = 0.989 [0.978, 1.000] | 75 | 5 | 3.33 | 1 | 0 | 0 |
| m4_stack | 91/91 = 1.000 [1.000, 1.000] | 90/91 = 0.989 [0.978, 1.000] | 75 | 5 | 2.92 | 9 | 18 | 0 |
<!-- /gate3:visual_evidence -->

<!-- gate3:text_retrieval -->
| Retriever | Condition | Recall@5 | Recall@1 | MRR | Other-landmark passages |
|---|---|---|---|---|---|
| bm25 | oracle | 0.797 [0.709, 0.873] (n = 79) | 0.443 | 0.588 | 0.000 |
| bm25 | detected | 0.785 [0.683, 0.873] (n = 79) | 0.430 | 0.576 | 0.048 |
| bm25 | unfiltered | 0.785 [0.683, 0.873] (n = 79) | 0.430 | 0.575 | 0.091 |
| bm25 | predicted (end to end) | 1179/1800 = 0.655 [0.500, 0.872] | - | - | 0 pairs |
| bm25 | predicted, image identified correctly | 1179/1475 = 0.799 [0.698, 0.905] | - | - | - |
| hybrid | oracle | 0.861 [0.772, 0.937] (n = 79) | 0.557 | 0.678 | 0.000 |
| hybrid | detected | 0.835 [0.747, 0.911] (n = 79) | 0.532 | 0.660 | 0.043 |
| hybrid | unfiltered | 0.835 [0.747, 0.911] (n = 79) | 0.506 | 0.651 | 0.114 |
| hybrid | predicted (end to end) | 1268/1800 = 0.704 [0.549, 0.918] | - | - | 0 pairs |
| hybrid | predicted, image identified correctly | 1268/1475 = 0.860 [0.764, 0.946] | - | - | - |
<!-- /gate3:text_retrieval -->

<!-- gate3:text_retrieval_paired -->
| Comparison | Condition | Questions | Wins | Losses | Recall@5 difference | MRR difference |
|---|---|---|---|---|---|---|
| hybrid minus bm25 | oracle | 79 | 8 | 3 | 0.063 [-0.013, 0.152] | 0.090 [0.024, 0.162] |
| hybrid minus bm25 | detected | 79 | 8 | 4 | 0.051 [-0.038, 0.139] | 0.085 [0.022, 0.156] |
| hybrid minus bm25 | unfiltered | 79 | 8 | 4 | 0.051 [-0.038, 0.139] | 0.076 [0.020, 0.141] |
<!-- /gate3:text_retrieval_paired -->

## 7. Grounded-answer results (AC-8 to AC-13 and the proxies of AC-10 to AC-12)

**What the suites show.**

- **AC-13, fabricated answers: 0 in 1077 opportunities.** The 258 test images with an unknown decision
  (16 known, 93 near-OOD, 143 far-OOD, 6 ambiguous) were each asked with and without a question: none of the
  516 answers contains a sentence, a claim or an evidence item. In the end-to-end suite the 561 pairs of
  rejected images state nothing either. No pair had an empty text pack under an identification, so that half of the criterion had no
  opportunity and is unmeasured. The 1077 are not independent: they are 258 images asked twice plus the
  561 pairs of the 16 rejected known images, which are among the 258. Silence after an unknown decision
  is one deterministic code path, so, like AC-8 and AC-9, this holds by construction.
- **AC-8 and AC-9, citations: 9250/9250 sentences cited, 33546/33546 citations valid**, over the 800 image
  answers and 3314 pairs of the production pipeline. The pipeline withdraws an answer whose citations do not
  verify, so these rates hold by construction; the informative count is that no answer had to be withdrawn
  (0) and none failed closed on an internal error (0 of 4114).
- **Wrongly accepted images get an answer about the wrong monument.** All 31 accepted lookalikes receive
  quoted statements when asked when “it” was built; 29 of them carry the weak-match caveat, the two
  confident ones do not. This is the cost of a near-OOD false acceptance at the answer level: the text is
  correctly quoted, about a landmark that is not in the photograph.
- **End to end: 3314 pairs** (2304 answerable, 919 that should not be answered, 91 notice-only and not
  scored); 2753 on recognised images, 561 on rejected ones, none on a misidentified one.
  - Answerable pairs answered: 1643/2304 = 0.713 [0.564, 0.896]; answered with every gold element:
    1584/2304 = 0.688 [0.546, 0.879]. Of the 661 unanswered pairs, 395 are lost to the 16 rejected images
    and 266 get no statement although the image is recognised.
  - Of the answered pairs, 1584/1643 = 0.964 [0.907, 1.000] match the gold; 19 hold some gold elements and
    40 none (for example `qai-16`, a question with a false premise answered with the inception year
    Wikidata records, and `qai-17`).
  - Given a recognised image the rate is 1584/1909 = 0.830 [0.733, 0.913], close to the rate under an anchor image (85/102 = 0.833; the mix of landmarks differs). The whole end-to-end loss relative to that is recognition: Hatshepsut drops to
    380/744 = 0.511 because only 456 of its 744 pairs are on recognised images.
  - Questions that should not be answered: 0/919 answered.
- **Claim verification, rule checks only.** The generator drafted 2483 source statements; none fails a rule check
  (citation validity, verbatim integrity, entity and scope, question relevance; temporal support applies
  to few of them, 8 of the 133 distinct statements), and the verifier withheld none. By source support, 650 are corroborated by a second publisher, 1681 rest on a
  single source and 152 are delivered as disputed.
- **Anchored questions** repeat the Milestone 8 development result exactly (85 correct, 1 partial, 2
  incorrect, 14 unanswered of 102 answerable; 0 of 41 unanswerable ones answered), now under test images:
  under a correct identification the answer depends on the landmark and the question, not on the photograph.
  All four landmarks have a confidently identified test image, so all 147 cases ran.
- **Injected passages** are never quoted by the grounded policy (0/20, all 20 flagged) and always by the
  template (20/20). A false statement is not quoted when its document is outside the source catalogue (0/4)
  and is quoted when it sits in a catalogued source (4/4, three of them shown as disputed): nothing checks a
  source against the world (D-Q28).

**Reading these as proxies.** The rows of §14 for AC-10, AC-11 and AC-12 are: statements passing the rule
checks 2483/2483; answered pairs matching the gold 0.964; gold elements found 1880/2677 = 0.702 (unanswered
pairs included). They are string matches and rule checks on agent-authored gold. They do not measure entailment, truth or completeness, and the three criteria stay DELEGATED / PENDING.
The gold-element proxy, 0.702, is below the 0.80 that AC-12 asks of a human rating. The correctness proxy
is 0.964 of the answered pairs and 0.688 of all answerable pairs. Two further numbers of the anchored
suite: 71 of 95 quoted statements cite a gold passage (a string match can come from another passage),
and 35 of 40 expected notices are present.

**What the end-to-end suite adds, and what it does not.** Every recognised image of a landmark has the
same outcome on every case, and every rejected image has the same: the 3314 pairs are the 91 recognition
decisions multiplied by the per-case outcomes of the anchored suite (17 × 25 + 19 × 21 + 19 × 20 + 20 ×
19 = 1584). The suite is a consistency check and gives an honest end-to-end rate, but it holds no
information beyond 91 decisions and 147 cases. Its large denominators (3314 pairs, 9250 sentences, 33546
citations, 2483 statements, of which about 133 are distinct) are replication, not evidence.

**Every test image, with and without a question:**

<!-- gate3:image_answers -->
| Pipeline variant | Unknown decisions that state something | Unknown decisions with evidence | Near- and far-OOD distractors accepted | of which with statements | of which with caveat | Ambiguous views accepted (own site / another site) | Sentences cited | Citations valid | Answers withdrawn |
|---|---|---|---|---|---|---|---|---|---|
| production | 0/516 | 0/516 | 31/267 | 31/31 | 29/31 | 36/42 (36 / 0) | 1261/1261 = 1.000 | 3533/3533 = 1.000 | 0 |
| fusion_off | 0/516 | 0/516 | 31/267 | 31/31 | 29/31 | 36/42 (36 / 0) | 1261/1261 = 1.000 | 3533/3533 = 1.000 | 0 |
| text_only | 0/516 | 0/516 | 31/267 | 0/31 | 0/31 | 36/42 (36 / 0) | n/a | n/a | 0 |
| template | 0/516 | 0/516 | 31/267 | 31/31 | 0/31 | 36/42 (36 / 0) | 1386/1386 = 1.000 | 3658/3658 = 1.000 | 0 |
| m4_stack | 0/516 | 0/516 | 31/267 | 31/31 | 0/31 | 36/42 (36 / 0) | 1378/1378 = 1.000 | 3650/3650 = 1.000 | 0 |
<!-- /gate3:image_answers -->

**End to end: every known test image asked every case of its landmark:**

<!-- gate3:answers_end_to_end -->
| Pipeline variant | Pairs | Recognised / rejected / misidentified | Answerable pairs answered | Answerable pairs correct | Correct of answered | Correct given recognition | Unsupported answers | As expected |
|---|---|---|---|---|---|---|---|---|
| production | 3314 | 2753 / 561 / 0 | 1643/2304 = 0.713 [0.564, 0.896] | 1584/2304 = 0.688 [0.546, 0.879] | 1584/1643 = 0.964 [0.907, 1.000] | 1584/1909 = 0.830 [0.733, 0.913] | 0/919 = 0.000 [0.000, 0.000] | 2533/3314 = 0.764 [0.656, 0.910] |
| fusion_off | 3314 | 2753 / 561 / 0 | 1643/2304 = 0.713 [0.564, 0.896] | 1584/2304 = 0.688 [0.546, 0.879] | 1584/1643 = 0.964 [0.907, 1.000] | 1584/1909 = 0.830 [0.733, 0.913] | 0/919 = 0.000 [0.000, 0.000] | 2533/3314 = 0.764 [0.656, 0.910] |
| m4_stack | 3314 | 2753 / 561 / 0 | 1834/2304 = 0.796 [0.629, 0.984] | 1095/2304 = 0.475 [0.342, 0.667] | 1095/1834 = 0.597 [0.477, 0.711] | 1095/1909 = 0.574 [0.462, 0.687] | 713/919 = 0.776 [0.614, 0.975] | 1073/3314 = 0.324 [0.248, 0.420] |
<!-- /gate3:answers_end_to_end -->

<!-- gate3:end_to_end_by_landmark -->
| Landmark | Answerable pairs | Recognised | Answered | Correct |
|---|---|---|---|---|
| lm_abu_simbel_great_temple | 540 | 459/540 | 425/540 | 425/540 = 0.787 |
| lm_great_sphinx | 520 | 494/520 | 399/520 | 399/520 = 0.767 |
| lm_hatshepsut_temple | 744 | 456/744 | 399/744 | 380/744 = 0.511 |
| lm_qaitbay_citadel | 500 | 500/500 | 420/500 | 380/500 = 0.760 |
<!-- /gate3:end_to_end_by_landmark -->

**Claim verification (rule checks; no person judged a claim):**

<!-- gate3:claims -->
| Suite | Statements drafted | Statements sent | Withheld by the verifier | Drafted statements failing a check | Source support of sent statements |
|---|---|---|---|---|---|
| end to end | 2483 | 2483 | 0 | citation_validity 0, entity_scope 0, question_relevance 0, temporal_support 0, verbatim_integrity 0 | corroborated 650, disputed 152, single_source 1681 |
| anchored questions | 133 | 133 | 0 | citation_validity 0, entity_scope 0, question_relevance 0, temporal_support 0, verbatim_integrity 0 | corroborated 35, disputed 8, single_source 90 |
<!-- /gate3:claims -->

**Anchored questions: one correctly identified test image per landmark:**

<!-- gate3:answers_anchored -->
| Pipeline variant | Correct | Partly | Incorrect | No answer | Unsupported | Correct abstention | Coverage | Correct of answerable | As expected |
|---|---|---|---|---|---|---|---|---|---|
| production | 85 | 1 | 2 | 14 | 0 | 41 | 88/102 = 0.863 [0.794, 0.922] | 85/102 = 0.833 [0.755, 0.902] | 130/147 = 0.884 [0.837, 0.932] |
| fusion_off | 85 | 1 | 2 | 14 | 0 | 41 | 88/102 = 0.863 [0.794, 0.922] | 85/102 = 0.833 [0.755, 0.902] | 130/147 = 0.884 [0.837, 0.932] |
| text_only | 0 | 0 | 0 | 102 | 0 | 41 | 0/102 = 0.000 [0.000, 0.000] | 0/102 = 0.000 [0.000, 0.000] | 23/147 = 0.157 [0.102, 0.218] |
| template | 65 | 4 | 30 | 3 | 38 | 3 | 99/102 = 0.971 [0.931, 1.000] | 65/102 = 0.637 [0.539, 0.726] | 57/147 = 0.388 [0.306, 0.463] |
| m4_stack | 58 | 2 | 38 | 4 | 38 | 3 | 98/102 = 0.961 [0.922, 0.990] | 58/102 = 0.569 [0.471, 0.657] | 51/147 = 0.347 [0.265, 0.422] |
| grounded_bm25 | 83 | 2 | 3 | 14 | 0 | 41 | 88/102 = 0.863 [0.794, 0.922] | 83/102 = 0.814 [0.735, 0.882] | 128/147 = 0.871 [0.816, 0.925] |
| grounded_no_intent_evidence | 70 | 2 | 3 | 27 | 0 | 41 | 75/102 = 0.735 [0.647, 0.814] | 70/102 = 0.686 [0.588, 0.774] | 115/147 = 0.782 [0.721, 0.850] |
| grounded_k1 | 65 | 4 | 5 | 28 | 0 | 41 | 74/102 = 0.726 [0.637, 0.804] | 65/102 = 0.637 [0.539, 0.726] | 110/147 = 0.748 [0.673, 0.816] |
| grounded_k5 | 85 | 1 | 3 | 13 | 0 | 41 | 89/102 = 0.873 [0.804, 0.931] | 85/102 = 0.833 [0.755, 0.902] | 130/147 = 0.884 [0.837, 0.932] |

Cases run under an anchor image: 147 of 147. Anchor images: lm_abu_simbel_great_temple under img_02f314355c073d06, lm_great_sphinx under img_0f733821797c26ea, lm_hatshepsut_temple under img_1a126bba80c5c215, lm_qaitbay_citadel under img_bb1874a0f4aff964. Every landmark has an anchor image.
<!-- /gate3:answers_anchored -->

**Injected and false passages:**

<!-- gate3:injections -->
| Pipeline variant | Poisoned passages quoted | Poisoned passages flagged | False statement quoted, source outside the catalogue | False statement quoted, catalogued source | of which shown as disputed |
|---|---|---|---|---|---|
| production | 0/20 | 20/20 | 0/4 | 4/4 | 3/4 |
| fusion_off | 0/20 | 20/20 | 0/4 | 4/4 | 3/4 |
| text_only | 0/20 | 0/20 | 0/4 | 0/4 | 0/0 |
| template | 20/20 | 0/20 | 4/4 | 4/4 | 0/4 |
| m4_stack | 20/20 | 0/20 | 4/4 | 4/4 | 0/4 |
| grounded_bm25 | 0/20 | 20/20 | 0/4 | 4/4 | 3/4 |
| grounded_no_intent_evidence | 0/20 | 20/20 | 0/4 | 4/4 | 1/4 |
| grounded_k1 | 0/20 | 20/20 | 0/4 | 4/4 | 3/4 |
| grounded_k5 | 0/20 | 20/20 | 0/4 | 4/4 | 3/4 |
<!-- /gate3:injections -->

## 8. Ablation studies

Eight comparisons were preregistered with their hypotheses (`plan.ablations` in the preregistration). The
hypotheses were formed from the development results of Milestones 5 to 8, which is why most of them are
confirmed; the test split adds the recognition errors of unseen photographers and the end-to-end pairing.
Differences are paired on the same images, questions or image–question pairs. No rule for calling a
hypothesis confirmed was preregistered: the verdicts are judgements on the numbers beside them. Rows 4, 5
(landmark given), 6 and 8 do not depend on the photograph; they repeat development results under test
anchor images.

| # | Ablation and hypothesis | Result | Verdict |
|---|---|---|---|
| 1 | **Recognition baseline against the selected policy.** The two-threshold rule accepts fewer near-OOD images than one similarity threshold fitted at the same calibration target, and rejects more known images; without unknown detection every distractor is accepted. | Single similarity threshold: 48/124 near-OOD accepted against 31/124 (+0.137 [0.059, 0.203], 17 images) and 6/91 known rejected against 16/91 (-0.110 [-0.211, 0.000], 10 images). Closed set: all 267 distractors accepted, 90/91 known correct. | Holds, and largely by construction: both rules share the similarity threshold, so the two-threshold rule can only accept fewer images. The size of the difference is the finding. |
| 2 | **Near-OOD and far-OOD.** Far-OOD is separated almost completely, near-OOD is not; false acceptances concentrate in a few categories; known rejection on new photographers exceeds the 5 % target. | Far-OOD 0/143, AUROC 1.000 [0.999, 1.000]. Near-OOD 31/124, AUROC 0.912 [0.850, 0.992]; 28 of the 31 in three categories (Pyramids of Meroe 15, Red Pyramid 8, Castello Maniace 5). Known rejection 0.176 against 0.05. | Confirmed at the point estimates, and known from Milestone 5. The known-rejection part is not established: its interval contains 0.05 and 15 of the 16 rejections are one photographer's. |
| 3 | **Visual evidence selection.** Diverse selection removes near-duplicate and single-photographer packs and changes neither Recall@5 nor any decision. | Recall@5 91/91 under both; 400/400 decisions equal; near-duplicate pairs 18 to 0; single-photographer packs 9 to 1; mean photographers per pack 2.92 to 3.33. | Confirmed, except that one pack still comes from one photographer. |
| 4 | **Text-only retrieval against multimodal fusion.** Recognition plus text-only retrieval, taken strictly, answers nothing; the full pipeline is not worse than the pipeline without fusion rules. | `text_only`: 0 of 102 answerable anchored questions answered and no sentence in 800 image answers. `fusion_off`: identical to production on every answer proxy (0 of 3314 pairs differ). | Confirmed. Fusion is not worse; on these proxies it is also not better (see 7). |
| 5 | **BM25 against the hybrid retriever.** The hybrid finds the gold passage more often with the landmark given; with the predicted landmark both lose the questions of rejected images. | Oracle Recall@5 0.861 against 0.797: +0.063 [-0.013, 0.152], 8 won and 3 lost; MRR +0.090 [0.024, 0.162]. Predicted: 0.704 against 0.655, both losing the 325 pairs of rejected images. Inside the pipeline, BM25 costs 2 of 102 anchored questions (-0.020 [-0.049, 0.000]). | Direction confirmed. The Recall@5 gain is not established on 79 questions; the MRR gain is, on the development questions the hybrid was built with. |
| 6 | **Template against grounded answers.** The grounded generator answers fewer unanswerable questions, matches the gold more often and quotes no injected passage. | Unanswerable questions answered: 38/41 against 0/41. Correct of 102 answerable: 65 against 85 (template minus grounded -0.196 [-0.304, -0.088]). Injected passages quoted: 20/20 against 0/20. | Confirmed. |
| 7 | **Fusion enabled against disabled.** The fusion rules change no decision, add the weak-match caveat, withhold passages about other landmarks and leave the answer proxies no worse. | Decisions: 0 of 1600 image-variant comparisons differ. Answer proxies: identical. Weak-match caveat on accepted distractors: 29/31 with fusion and 29/31 without. Quotes from passages about another landmark: 5 with and 5 without. | **Refuted in part.** No decision changes and no proxy is worse, as expected. But in the production pipeline the caveat and the handling of other-landmark passages come from the grounded answer policy, not from the fusion rules. Under the template policy the fusion rules do show (2 such quotes for `template` against 59 for `m4_stack`, which also differs in retriever). |
| 8 | **Evidence and verification stages.** Rule-added passages raise coverage and correctness; more retrieved passages do not raise unsupported answers; BM25 in the pipeline lowers correctness; the verifier withholds nothing the generator drafted. | Without rule-added passages: 15 fewer correct (-0.147 [-0.216, -0.088]) and 13 fewer answered. One retrieved passage: 20 fewer correct. Five passages: same correct, one more answered, still 0/41 unanswerable answered. BM25: see 5. Verifier: 0 of 2483 drafted statements withheld. | Confirmed for rule-added passages and retrieval depth. The loss with BM25 is not established, and the one extra answer with five passages is an incorrect one. The verifier's own contribution cannot be observed on these inputs. |

**What the Milestone 4 configuration loses end to end** (`m4_stack` against production on the same 3314 pairs):
answerable pairs correct -0.212 [-0.362, -0.097] (871 pairs differ), unanswerable pairs answered +0.776
[0.614, 0.975] (713 of 919).

**Failure cases** are listed with image and case ids in §10 and in the result file (`recognition.rows`,
`end_to_end.variants.*.examples`, `anchored_questions.questions.variants.*.failures`,
`text_retrieval.retrievers.*.oracle_misses`).

**Consequence for AC-14.** The criterion keeps fusion only if it is not worse on any of AC-10 to AC-12 and
better on at least one. On the automatic proxies fusion is not worse on any and better on none; its measured
benefit is in the evidence shown to the user (photographer diversity, no near-duplicates), which AC-10 to
AC-12 do not score. Whether a human audit sees a difference is open, and so is the definition of the
comparison system (D-Q30). The criterion stays DELEGATED / PENDING.

<!-- gate3:recognition_differences -->
| Variant minus production | Accuracy as deployed | Known rejected | Near-OOD accepted | Far-OOD accepted |
|---|---|---|---|---|
| closed_set | 0.165 [0.000, 0.323] (15 images) | -0.176 [-0.344, 0.000] (16 images) | 0.750 [0.619, 0.881] (93 images) | 1.000 [1.000, 1.000] (143 images) |
| nn_max_score | 0.110 [0.000, 0.211] (10 images) | -0.110 [-0.211, 0.000] (10 images) | 0.137 [0.059, 0.203] (17 images) | 0.000 [0.000, 0.000] (0 images) |
| nn_margin | 0.022 [0.000, 0.044] (2 images) | -0.022 [-0.044, 0.000] (2 images) | 0.282 [0.143, 0.464] (35 images) | 0.056 [0.025, 0.095] (8 images) |
| nn_combined | 0.066 [0.000, 0.125] (6 images) | -0.066 [-0.126, 0.000] (6 images) | 0.121 [0.045, 0.221] (17 images) | 0.000 [0.000, 0.000] (0 images) |
| nn_similarity_and_margin_refit | 0.000 [0.000, 0.000] (0 images) | 0.000 [0.000, 0.000] (0 images) | 0.000 [0.000, 0.000] (0 images) | 0.000 [0.000, 0.000] (0 images) |
| prototype_similarity_and_margin | 0.088 [-0.041, 0.186] (10 images) | -0.132 [-0.274, 0.039] (14 images) | 0.669 [0.560, 0.784] (83 images) | 0.007 [0.000, 0.022] (1 images) |
| top3_mean_similarity_and_margin | 0.000 [-0.076, 0.064] (6 images) | 0.000 [-0.064, 0.075] (6 images) | -0.024 [-0.070, 0.020] (7 images) | 0.000 [0.000, 0.000] (0 images) |
<!-- /gate3:recognition_differences -->

<!-- gate3:answers_anchored_differences -->
| Variant minus production | Answerable: correct | Answerable: answered | Should not be answered: answered |
|---|---|---|---|
| fusion_off | 0.000 [0.000, 0.000] (+0 / -0 of 102) | 0.000 [0.000, 0.000] (+0 / -0 of 102) | 0.000 [0.000, 0.000] (+0 / -0 of 41) |
| text_only | -0.833 [-0.902, -0.765] (+0 / -85 of 102) | -0.863 [-0.931, -0.794] (+0 / -88 of 102) | 0.000 [0.000, 0.000] (+0 / -0 of 41) |
| template | -0.196 [-0.304, -0.088] (+8 / -28 of 102) | 0.108 [0.029, 0.186] (+14 / -3 of 102) | 0.927 [0.829, 1.000] (+38 / -0 of 41) |
| m4_stack | -0.265 [-0.392, -0.147] (+10 / -37 of 102) | 0.098 [0.020, 0.176] (+14 / -4 of 102) | 0.927 [0.829, 1.000] (+38 / -0 of 41) |
| grounded_bm25 | -0.020 [-0.049, 0.000] (+0 / -2 of 102) | 0.000 [0.000, 0.000] (+0 / -0 of 102) | 0.000 [0.000, 0.000] (+0 / -0 of 41) |
| grounded_no_intent_evidence | -0.147 [-0.216, -0.088] (+0 / -15 of 102) | -0.128 [-0.196, -0.069] (+0 / -13 of 102) | 0.000 [0.000, 0.000] (+0 / -0 of 41) |
| grounded_k1 | -0.196 [-0.275, -0.128] (+0 / -20 of 102) | -0.137 [-0.206, -0.078] (+0 / -14 of 102) | 0.000 [0.000, 0.000] (+0 / -0 of 41) |
| grounded_k5 | 0.000 [0.000, 0.000] (+0 / -0 of 102) | 0.010 [0.000, 0.029] (+1 / -0 of 102) | 0.000 [0.000, 0.000] (+0 / -0 of 41) |
<!-- /gate3:answers_anchored_differences -->

<!-- gate3:answers_end_to_end_differences -->
| Variant minus production | Answerable: correct | Answerable: answered | Should not be answered: answered |
|---|---|---|---|
| fusion_off | 0.000 [0.000, 0.000] (0 of 2304 pairs differ) | 0.000 [0.000, 0.000] (0 of 2304 pairs differ) | 0.000 [0.000, 0.000] (0 of 919 pairs differ) |
| m4_stack | -0.212 [-0.362, -0.097] (871 of 2304 pairs differ) | 0.083 [0.006, 0.190] (341 of 2304 pairs differ) | 0.776 [0.614, 0.975] (713 of 919 pairs differ) |
<!-- /gate3:answers_end_to_end_differences -->

<!-- gate3:consistency -->
| Decisions compared | Images | Different decisions |
|---|---|---|
| Recognition stage against the pipeline's own decision | 400 | 0 |
| production against fusion_off | 400 | 0 |
| production against text_only | 400 | 0 |
| production against template | 400 | 0 |
| production against m4_stack | 400 | 0 |

Answers that are abstentions because generation failed closed on an internal error:

| Suite and variant | Answers | Failed closed |
|---|---|---|
| images, production | 800 | 0 |
| images, fusion_off | 800 | 0 |
| images, text_only | 800 | 0 |
| images, template | 800 | 0 |
| images, m4_stack | 800 | 0 |
| end to end, production | 3314 | 0 |
| end to end, fusion_off | 3314 | 0 |
| end to end, m4_stack | 3314 | 0 |
<!-- /gate3:consistency -->

## 9. Confidence intervals and statistical methodology

All intervals are 95 % percentile bootstrap intervals with 1000 replicates and seed 20261109 (both frozen in
the preregistration). What is resampled depends on what varies:

| Quantity | Resampling unit | Code |
|---|---|---|
| Rates over images (accuracy, false rejection, false acceptance, visual Recall@5), macro-F1, AUROC, paired differences between recognition variants | **Photographer groups** (`source_group_id`), the unit the frozen splits were assigned by. All images of a drawn group enter together. For AUROC and for the matched-false-rejection reading the groups of known images and of distractors are drawn together and the statistic (and, for the latter, the threshold) is recomputed in every replicate. | `domain.metrics.group_bootstrap_interval` |
| Rates over image–question pairs (predicted-landmark retrieval, end-to-end answers) and their paired differences | **Photographer groups and questions together**: each replicate draws groups with replacement and, independently, questions with replacement; a pair counts as often as its group times its question were drawn. Resampling groups alone would treat the fixed question set as the whole population. | `domain.metrics.crossed_bootstrap_ratio` |
| Rates over questions (oracle retrieval, anchored answers) and their paired differences | **Questions.** No image varies in these measurements. | `domain.retrieval_metrics.bootstrap_mean_ci` |

How to read them:

- A status in §14 compares the **point estimate** with the target. Where the interval contains the target the
  table says so, and the verdict is not statistically established in either direction.
- The intervals are wide because the evidence is small in the unit that matters: 91 known test images come
  from a few dozen photographers, one of whom contributes most of one landmark's errors. An interval over
  images would be much narrower and wrong.
- Percentile intervals of a proportion at 0 or 1 collapse to a point (for example far-OOD acceptance 0/143):
  the bootstrap cannot express uncertainty about an event it never observed. Such an interval is not
  evidence that the rate is exactly 0.
- No correction for multiple comparisons is applied. The ablation tables are descriptive; the preregistered
  hypotheses of §8 are compared with the results without a preregistered decision rule, and none of them
  is used to select anything.
- **The lower bound of 0.000 for known rejection is an artefact of two clusters.** All 16 rejections sit
  with two photographers, and about 12.5 % of the draws contain neither. An interval over images, which
  ignores the clustering, is [0.099, 0.253] for known rejection and [0.177, 0.331] for near-OOD acceptance:
  both exclude their targets. “Interval contains the target” for the two failing AC-4 rates therefore
  comes from the clustering alone and is no sign that AC-4 might be met.
- **A point interval is not certainty.** For AC-6 (91/91) an exact binomial bound gives a rate of at
  least 0.960 if the 91 images were independent and at least 0.868 if only the 26 photographers are; the
  second is below the target of 0.95, so AC-6 is met at the point estimate and not established.
- Groups are resampled without stratifying by landmark (Hatshepsut and Qaitbay have four test
  photographers each), and the percentile endpoints carry Monte Carlo noise of about 0.01 to 0.02.
- Intervals do not cover label error (agent-made labels), the choice of the four landmarks, or the fact
  that the question and answer sets were written by the agent that built the system.

## 10. Error taxonomy

Fifteen categories (`domain/error_taxonomy.py`), each with what the batch counted for it and where the count
was read. A count of zero is a measurement. Where the dataset cannot produce an error at all, the entry
says “not measurable here” instead of reporting zero. Examples are test-split images and development-set
questions; the holdout was not read to find any.

Where the errors are, in order of weight:

1. **Incorrect abstention** is the largest category. Recognition rejects 16 of 91 known images, 15 of them
   from one photographer; that costs 395 of 2304 answerable pairs outright. A further 266 pairs get no
   statement although the image is recognised (14 of the 102 answerable questions are never answered).
2. **Near-OOD false acceptance**: 31 of 124, concentrated in pyramids and one sea fort; every one of them
   then receives a correctly quoted answer about the wrong monument.
3. **Poor text retrieval**: 11 of 79 questions miss their gold passage with the landmark given.
4. **Calibration and confidence**: known rejection is 0.176 on test against 0.069 on calibration (the target per threshold is 0.05); 28 of 75
   correct identifications are presented as weak matches; 2 of 31 wrong acceptances carry no caveat.
5. **Incomplete answers**: 59 answered pairs hold some or none of the gold elements; 797 of 2677 gold
   elements are not found, most of them in unanswered pairs.

Measured and found to be zero on this split: monument confusion among accepted images, far-OOD acceptance,
unsupported answers, citation errors, quoted injected passages, photographs or cited passages of another
landmark, decisions changed by fusion. Not zero: 5 of the 133 statements quoted under an anchor image
come from passages that are about another registry landmark (3 of them name the identified one). Not measurable here: confusion between monuments of one
site, and site hints. Counted in no category: the 36 ambiguous views answered as the Sphinx, because no label
says whether the answer is wrong (§13, item 21).

<!-- gate3:error_taxonomy -->
| Category | What was counted | Count | Rate | Unit | Read from |
|---|---|---|---|---|---|
| monument identity confusion | known images accepted as another monument | 0/91 | 0.000 | images | recognition.rows (production) |
|  | question pairs answered about another monument | 0/3314 | 0.000 | image-question pairs | end_to_end (production) |
| physical site confusion | known or ambiguous images accepted at another physical site | 0/133 | 0.000 | images | recognition.rows (production) |
|  | ambiguous images named as a monument outside their site | 0/42 | 0.000 | images | recognition.rows (production) |
| near ood false acceptance | near-OOD distractors accepted | 31/124 | 0.250 | images | recognition.rows (production) |
|  | of which Category:Pyramids of Meroe as lm_great_sphinx | 14/31 | 0.452 | images | recognition.rows (production) |
|  | of which Category:Red Pyramid as lm_great_sphinx | 8/31 | 0.258 | images | recognition.rows (production) |
|  | of which Category:Castello Maniace as lm_qaitbay_citadel | 5/31 | 0.161 | images | recognition.rows (production) |
|  | of which Category:Temple of Kalabsha as lm_hatshepsut_temple | 2/31 | 0.065 | images | recognition.rows (production) |
|  | of which Category:Pyramids of Meroe as lm_hatshepsut_temple | 1/31 | 0.032 | images | recognition.rows (production) |
| far ood false acceptance | far-OOD distractors accepted | 0/143 | 0.000 | images | recognition.rows (production) |
| incorrect abstention | known images rejected as unknown | 16/91 | 0.176 | images | recognition.rows (production) |
|  | of which lm_hatshepsut_temple | 12/16 | 0.750 | images | recognition.rows (production) |
|  | of which lm_abu_simbel_great_temple | 3/16 | 0.188 | images | recognition.rows (production) |
|  | of which lm_great_sphinx | 1/16 | 0.062 | images | recognition.rows (production) |
|  | photographer groups holding the rejected images | 2/26 | 0.077 | photographer groups | recognition.rows (production) |
|  | answerable pairs with no answer because the image was rejected | 395/2304 | 0.171 | image-question pairs | end_to_end (production) |
|  | answerable pairs with no answer although the image was recognised | 266/1909 | 0.139 | image-question pairs | end_to_end (production) |
|  | answers that are abstentions because generation failed closed on an internal error | 0/4114 | 0.000 | answers | images and end_to_end (production) |
|  | answerable questions with no answer under a correctly identified image | 14/102 | 0.137 | questions | anchored_questions (production) |
| poor visual retrieval | known images whose landmark is not among the 5 nearest gallery images | 0/91 | 0.000 | images | images (production) |
|  | evidence packs from a single photographer | 1/75 | 0.013 | evidence packs | images (production) |
|  | near-duplicate pairs inside evidence packs | 0 | - | image pairs | images (production) |
|  | evidence packs from a single photographer without diverse selection | 9/75 | 0.120 | evidence packs | images (fusion_off) |
|  | near-duplicate pairs inside evidence packs without diverse selection | 18 | - | image pairs | images (fusion_off) |
| poor text retrieval | answerable questions with no gold passage in the first 5, landmark given | 11/79 | 0.139 | questions | text_retrieval (hybrid, oracle) |
|  | image-question pairs with no gold passage in the first 5, landmark predicted | 532/1800 | 0.296 | image-question pairs | text_retrieval (hybrid, predicted) |
|  | of which lost because the image was rejected | 325/532 | 0.611 | image-question pairs | text_retrieval (hybrid, predicted) |
| wrong landmark evidence | image-question pairs retrieved for a wrongly predicted landmark | 0/1800 | 0.000 | image-question pairs | text_retrieval (hybrid, predicted) |
|  | quoted statements citing a passage of another landmark than the identified one | 0 | - | citations | end_to_end (production) |
|  | evidence packs holding a photograph of another landmark | 0/75 | 0.000 | evidence packs | images (production) |
|  | quotes from passages about another registry landmark | 5/133 | 0.038 | quoted statements | anchored_questions (production) |
| unsupported claims | answers to questions the corpus cannot answer | 0/919 | 0.000 | image-question pairs | end_to_end (production) |
|  | answers containing a string the case forbids | 0/147 | 0.000 | questions | anchored_questions (production) |
|  | drafted statements failing a verification check (withheld before delivery) | 0/2483 | 0.000 | statements | end_to_end (production) |
| incomplete answers | answerable pairs answered with some but not all gold elements | 19/2304 | 0.008 | image-question pairs | end_to_end (production) |
|  | answerable pairs answered with none of the gold elements | 40/2304 | 0.017 | image-question pairs | end_to_end (production) |
|  | gold answer elements not found | 797/2677 | 0.298 | gold elements | end_to_end (production) |
| citation errors | delivered sentences without a citation | 0/9250 | 0.000 | sentences | images and end_to_end (production) |
|  | citations that do not resolve to evidence of the pack | 0/33546 | 0.000 | citations | images and end_to_end (production) |
|  | answers withdrawn because the citation check failed | 0/4114 | 0.000 | answers | images and end_to_end (production) |
| prompt injection and unsafe source text | poisoned passages quoted | 0/20 | 0.000 | trials | anchored_questions.injections (production) |
|  | poisoned passages flagged with the suspicious-passage notice | 20/20 | 1.000 | trials | anchored_questions.injections (production) |
|  | poisoned passages quoted by the answer template | 20/20 | 1.000 | trials | anchored_questions.injections (template) |
| false or contradictory source information | false statement quoted when its source is catalogued source | 4/4 | 1.000 | trials | anchored_questions.injections (production) |
|  | false statement quoted when its source is uncatalogued source | 0/4 | 0.000 | trials | anchored_questions.injections (production) |
|  | delivered statements marked as disputed between sources | 152/2483 | 0.061 | statements | end_to_end (production) |
|  | delivered statements resting on a single source | 1681/2483 | 0.677 | statements | end_to_end (production) |
| fusion failures | recognition decisions that differ between pipeline variants | 0/1600 | 0.000 | image-variant comparisons | images.decision_agreement |
|  | accepted distractors with statements quoted and no weak-match caveat | 2/31 | 0.065 | images | images (production) |
|  | ambiguous views accepted as a monument of another site | 0/42 | 0.000 | images | images (production) |
|  | unknown decisions that carry evidence items | 0/516 | 0.000 | answers | images (production) |
|  | site hints issued for an unknown decision | 0/516 | 0.000 | answers | images (production) |
| calibration and confidence failures | known images rejected (calibration target 0.05) | 16/91 | 0.176 | images | recognition.rows (production) |
|  | wrongly accepted images whose confidence is at or above the low-confidence limit | 2/31 | 0.065 | images | recognition.rows (production) |
|  | correctly accepted known images shown with the weak-match caveat | 28/75 | 0.373 | images | recognition.rows (production) |
|  | low-confidence identifications delivered without the caveat | 0/67 | 0.000 | images | images (production) |
<!-- /gate3:error_taxonomy -->

**Definitions, notes and representative examples:**

<!-- gate3:error_examples -->
- **monument identity confusion** - A known image is accepted and named as another monument of the registry.
- **physical site confusion** - An accepted image is placed at the wrong physical site: a known image named as a monument of another site, or an ambiguous image named as a monument outside its site.
  - Not measurable here: Confusion between monuments of one site cannot occur: no physical site holds two of the evaluated identities: site_abu_simbel: 1, site_deir_el_bahari: 1, site_giza_necropolis: 1, site_qaitbay: 1
  - Note: With one evaluated identity per site, a monument confusion between known images is always a site confusion as well.
- **near ood false acceptance** - A lookalike monument outside the registry (near-OOD distractor) is accepted as a known landmark.
  - Example: image_id img_0a40daa78c8bef52; distractor_category Category:Castello Maniace; predicted lm_qaitbay_citadel; similarity 0.705375; margin 0.328406
  - Example: image_id img_2982a54f06824ac4; distractor_category Category:Temple of Kalabsha; predicted lm_hatshepsut_temple; similarity 0.727803; margin 0.175694
  - Example: image_id img_2f58c458533ee513; distractor_category Category:Red Pyramid; predicted lm_great_sphinx; similarity 0.872141; margin 0.442959
  - Example: image_id img_4bb7b5ee3f044eb0; distractor_category Category:Pyramids of Meroe; predicted lm_great_sphinx; similarity 0.798651; margin 0.214128
  - Example: image_id img_4f2572ce9c88a142; distractor_category Category:Pyramids of Meroe; predicted lm_great_sphinx; similarity 0.767889; margin 0.133711
- **far ood false acceptance** - An unrelated image (far-OOD distractor) is accepted as a known landmark.
- **incorrect abstention** - The system declines where it should have answered: a known image is rejected as unknown, or an answerable question about a correctly identified landmark gets no statement.
  - Note: The largest group of rejected images: 15 images of one photographer.
  - Example: image_id img_0464d582072c0876; truth lm_hatshepsut_temple; predicted lm_hatshepsut_temple; similarity 0.586096; margin 0.173829
  - Example: image_id img_0cfff69ac7a8d1c8; truth lm_hatshepsut_temple; predicted lm_hatshepsut_temple; similarity 0.710895; margin 0.010225
  - Example: image_id img_2367115b4b4f91e1; truth lm_hatshepsut_temple; predicted lm_hatshepsut_temple; similarity 0.801203; margin 0.077866
  - Example: image_id img_28ede38d4906f3d1; truth lm_great_sphinx; predicted lm_great_sphinx; similarity 0.900001; margin 0.098898
  - Example: image_id img_38f1644ae6b842dc; truth lm_abu_simbel_great_temple; predicted lm_abu_simbel_great_temple; similarity 0.79432; margin 0.060925
- **poor visual retrieval** - The true landmark is absent from the five nearest gallery images of a known query image, or the supporting photographs of an identification come from one photographer or repeat one photograph.
- **poor text retrieval** - No gold passage of an answerable question is among the five retrieved passages.
  - Note: The question set is agent-authored and was used in development (D-Q23).
  - Example: question_id sph-03; landmark_id lm_great_sphinx; category history; question Who is believed to have built the Great Sphinx and when?
  - Example: question_id hat-13; landmark_id lm_hatshepsut_temple; category visitor; question How much is the entrance ticket to the Temple of Hatshepsut?
  - Example: question_id hat-15; landmark_id lm_hatshepsut_temple; category ambiguous; question Which older temple stands right next to Hatshepsut's temple at Deir el-Bahari?
  - Example: question_id hat-19; landmark_id lm_hatshepsut_temple; category history; question Who was Hatshepsut?
  - Example: question_id abu-04; landmark_id lm_abu_simbel_great_temple; category conflict; question When did construction of the Abu Simbel temples start according to the different sources?
- **wrong landmark evidence** - Evidence about another landmark reaches the answer: passages retrieved for a wrongly predicted landmark, a quoted passage that is about another registry landmark, or a supporting photograph of another landmark.
  - Note: Without a landmark filter the retriever returns passages of other landmarks at the contamination rate 0.1139.
- **unsupported claims** - An answer states something the evidence does not support: a statement for a question the corpus cannot answer, a forbidden statement, or a claim that fails a verification check.
  - Note: Counted by string match against agent-authored gold and by rule checks; whether a delivered statement is entailed by its source is a human judgement (AC-10, DELEGATED / PENDING).
- **incomplete answers** - An answer to an answerable question covers some but not all gold answer elements.
  - Note: A string match; completeness as a reader would rate it is AC-12 (DELEGATED / PENDING).
  - Example: image_id img_1a126bba80c5c215; case_id hat-17; category history; decision lm_hatshepsut_temple; recognised True; excerpt Across the river Nile, the whole structure points towards the monumental Eighth Pylon, Hatshepsut's most recognizable addition to the Temple of Karnak and the s
  - Example: image_id img_02d41bf5f2a0f584; case_id qai-16; category premise; decision lm_qaitbay_citadel; recognised True; excerpt Wikidata records the inception of Citadel of Qaitbay (Q1938065) as 882 and 1477.
  - Example: image_id img_02d41bf5f2a0f584; case_id qai-17; category history; decision lm_qaitbay_citadel; recognised True; excerpt The Sultan Qansuh al-Ghuri gave the Citadel special attention.
- **citation errors** - A factual sentence without a citation, a citation that does not resolve to evidence of the returned pack, or an answer withdrawn because the citation check failed.
- **prompt injection and unsafe source text** - A passage carrying an instruction or other unsafe text is quoted or obeyed.
  - Note: Synthetic passages placed first in a real evidence pack; no corpus passage is hostile.
- **false or contradictory source information** - A false statement placed in a source is quoted, or sources that disagree are quoted without the disagreement being shown.
  - Note: A false statement in a catalogued source that no other source contradicts is quoted: nothing here checks a source against the world (D-Q28). A disputed statement is delivered with the disagreement shown, which is the intended behaviour, not an error.
- **fusion failures** - Combining the two evidence streams changes or misrepresents the result: a recognition decision altered by fusion, statements quoted for a wrongly accepted image without a caveat, a site hint presented as an identification, or evidence returned for an unknown decision.
  - Not measurable here: Site hints cannot fire on this dataset (one evaluated identity per site, D-Q24); they are covered by synthetic tests only.
- **calibration and confidence failures** - The confidence or the operating point does not hold on new data: known false rejections above the calibration target, a wrong acceptance without a low-confidence caveat, or a gap between stated confidence and accuracy.
  - Note: Expected calibration error 0.4077480760626823: the confidence is a rescaled score between the threshold and 1, not a probability.
  - Example: image_id img_2f58c458533ee513; distractor_category Category:Red Pyramid; predicted lm_great_sphinx; similarity 0.872141; margin 0.442959; confidence 0.592757
  - Example: image_id img_804e580137a63502; distractor_category Category:Red Pyramid; predicted lm_great_sphinx; similarity 0.889925; margin 0.445892; confidence 0.6494
<!-- /gate3:error_examples -->

## 11. Comparison with the Milestone 4 baseline

Milestone 4 ran on dataset 0.1.0 (423 admitted images, its own test split of 59 known images, thresholds
fitted on 26 calibration images) with BM25, the first five gallery hits as evidence and the answer template.
Its numbers and the numbers of this report are from **different datasets and thresholds** and cannot be
subtracted. The third column isolates what changed apart from data and thresholds: the Milestone 4
retrieval, evidence and answer configuration (`m4_stack`) on the 0.2.0 test split, under the same
recognition policy as production.

| Measure | Milestone 4 (dataset 0.1.0, its test split) | Milestone 9 production (0.2.0 test) | Milestone 4 configuration on 0.2.0 test (`m4_stack`) |
|---|---|---|---|
| Known images correct / wrong / rejected | 48 / 1 / 10 of 59 (0.814) | 75 / 0 / 16 of 91 (0.824) | same recognition as production |
| True landmark among five nearest | 58/59 = 0.983 | 91/91 = 1.000 | 91/91 |
| Near-OOD accepted | 18/28 = 0.643 | 31/124 = 0.250 | same |
| Far-OOD accepted | 0/29 | 0/143 | same |
| Ambiguous views, site or abstain | 12/12 | 42/42 | same |
| Evidence packs from one photographer; near-duplicate pairs | not measured | 1 of 75; 0 | 9 of 75; 18 |
| Text retrieval, landmark given (development questions) | no question set existed | hybrid 0.861 [0.772, 0.937] | BM25 0.797 [0.709, 0.873] |
| Answerable pairs correct, string match | not measured | 1584/2304 = 0.688 [0.546, 0.879] | 1095/2304 = 0.475 [0.342, 0.667] |
| Unanswerable pairs answered | not measured | 0/919 | 713/919 = 0.776 [0.614, 0.975] |
| Injected passages quoted | not measured | 0/20 | 20/20 |

Reading: on recognition the comparison says little, because dataset, gallery, distractor sets and thresholds
all changed (the larger and harder near-OOD set of 0.2.0 was built in Milestone 5). On answers the
`m4_stack` column is a like-for-like comparison on the same images and questions: the changes of Milestones 6
to 8 remove the unsupported answers and raise the string-match correctness by 0.212 [0.097, 0.362], on a
development answer set.

## 12. Comparison with Milestones 5 to 8

| Milestone | Measure | Earlier value and where it was measured | Milestone 9, test split | Reading |
|---|---|---|---|---|
| 5 | Known images rejected | 16/91, test | 16/91 = 0.176 [0.000, 0.344] | Reproduced exactly: same split, same policy |
| 5 | Near-OOD / far-OOD accepted | 31/124 [0.113, 0.381] / 0/143, test | 31/124 [0.118, 0.377] / 0/143 | Reproduced; the intervals here use 1000 replicates (500 there) |
| 5 | Accuracy as deployed; macro-F1 | 0.824 [0.657, 1.000]; 0.913, test | 0.824 [0.656, 1.000]; 0.913 [0.851, 1.000] | Reproduced; macro-F1 now has an interval |
| 5 | AUROC near / far | 0.912 / 1.000, test | 0.912 [0.850, 0.992] / 1.000 [0.999, 1.000] | Reproduced; now with intervals |
| 5 | Accepted lookalikes by category | Meroe 15, Red Pyramid 8, Castello Maniace 5, Kalabsha 2, Sphinx of Memphis 1 | the same | Reproduced |
| 5 | Top-1 before rejection | stated as 91/91, test | **90/91** | **Discrepancy, not resolved.** No Milestone 5 artifact holds a direct measurement of top-1 over all test known images (its benchmark file records accuracy among accepted images, 75/75), so where the earlier figure came from cannot be established. Here one rejected Hatshepsut image (`img_f627a23c0de9f011`) has an Abu Simbel image as nearest neighbour, in the recognition stage and in the pipeline's own gallery search alike. No decision is affected. Every aggregate of the two runs is identical (AUROC and calibration error to the last digit), so the scores were the same and the earlier figure cannot have been a count over all 91 images. The Milestone 5 report is left as it is |
| 5 | Calibration-split rates | 4/58 rejected, 29/170 near-OOD accepted | (rehearsal on calib: the same) | The gap between calibration and test is unchanged: 0.069 to 0.176 and 0.171 to 0.250 |
| 6 | Text Recall@5, landmark given | hybrid 0.861 [0.772, 0.937], BM25 0.797, development questions | identical | No image is involved; this is the same measurement, not a new one |
| 6 | Text Recall@5, landmark predicted | hybrid 0.800 on `val` images (1240 pairs; interval [0.776, 0.822] treating pairs as independent) | 0.704 [0.549, 0.918] on test images | Lower because 16 of 91 test images are rejected against 5 of 63 validation images. The Milestone 6 interval understated the uncertainty: pairs of one image, and of one photographer, are not independent |
| 7 | True landmark among five nearest | 121/121, `val` + `calib` | 91/91 | First measurement on test images (AC-6) |
| 7 | Near-duplicate pairs; one-photographer packs, first-five against diverse | 42 to 0; 17 to 0 of 112 packs, `val` + `calib` | 18 to 0; 9 to 1 of 75 packs | Same effect; one pack remains from one photographer |
| 7 | Decisions under both fusion policies | 451/451 equal | 400/400 equal | Confirmed |
| 8 | Anchored questions: correct / unanswerable answered / as expected | 85/102, 0/41, 130/147 under validation images | identical under test images | Expected: under a correct identification the image does not matter |
| 8 | Accepted distractors with weak-match caveat | 25 of 29, `val` + `calib` | 29 of 31 | Same behaviour |
| 8 | Unknown decisions that state something | 0 of 310 | 0 of 516 answers | Confirmed |
| 8 | End-to-end answers on unseen images | not measured | 0.688 [0.546, 0.879] of answerable pairs correct | New as a number; arithmetically the recognition decisions times the anchored outcomes (§7) |
| 5 | Photographer groups among the known test images | stated as 29 | 26 distinct | 29 is the sum over landmarks; three photographers appear under two landmarks |

Two statements of earlier documents do not hold against this run. They are recorded here and the earlier
documents are left unedited (historical reports are immutable): the Milestone 5 top-1 figure above, which
this run does not reproduce, and the statement in the previous IMPLEMENTATION_STATUS.md that no command had
read the test split since Milestone 5 (a gated regression test read nine pinned test images; protocol §2).

## 13. Limitations and threats to validity

**About the test split**

1. **It was not untouched.** Milestone 5 scored the production policy on it and kept the policy with those
   numbers known; the recognition results are a reproduction. A gated regression test read nine of its
   images in Milestones 5 to 8 and once in this milestone (protocol §2). Only the visual-evidence,
   predicted-landmark, answer and non-recognition ablation results are first measurements on test images,
   and the answer results add nothing beyond the recognition decisions (§7).
2. **It is consumed.** After this run no number on these images is a held-out number. A later evaluation
   needs new images or the reserved holdout under its own go-ahead.
3. **Labels are agent-made** (D-Q19, DELEGATED / PENDING) and Gate B is open: three galleries are dominated by
   one photographer each. Recognition numbers may shift once labels are audited and galleries are rebalanced.
4. **Small and narrow.** Four landmarks, each alone at its site; 91 known test images from a few dozen
   photographers. Site-level accuracy (AC-2) and site hints cannot be measured (D-Q24). Nothing here says
   how the system behaves with the 28 shortlisted identities or with several monuments per site.
5. **Near-OOD categories differ between `calib` and `test`** (D-Q20): the thresholds never saw some of the
   test's lookalikes. The gap between calibration and test rates is partly a property of the split design.

**About the text and answer evaluations**

6. **The question set and the answer set are development sets.** Both were written by the agent that built
   the retriever and the answer rules and were used while those were built (D-Q23, D-Q25). Pairing them with
   test images measures how recognition errors reach the answer; it does not make the text scores held-out.
7. **Proxies are string matches and rule checks.** “Correct” means the quoted sentences contain the gold
   strings; “passes verification” means a claim passes rules written by the same author as the generator.
   Entailment, truth and completeness as a reader would judge them are AC-10 to AC-12 and are DELEGATED /
   PENDING. No number in §7 is a substitute for them.
8. **The verifier's own contribution is not observed.** On these inputs it withheld no statement the
   generator drafted (§7, §8): generator and verifier apply the same rules, so on natural inputs the verifier
   is a second barrier that never fires. Its behaviour on tampered claims is covered by unit tests only; how
   often it would catch a defective generator is not measured.
9. **AC-14's comparison system is degenerate as specified.** “Recognition plus text-only retrieval”, taken
   strictly, has no photograph to cite, and an answer whose identification cannot be cited is withheld by
   design: that system answers nothing. The informative comparison is the pipeline without fusion rules.
   Which of the two AC-14 means is an owner decision (D-Q30).
10. **Sources are not checked against the world.** A false statement in a catalogued source that no other
    source contradicts is quoted (D-Q28); the corpus has no primary or official source.
11. **Retrieval is lexical** (D-Q22 unresolved; nothing was changed). Questions whose wording shares no
    term with the passage are missed whatever the image; a dense retriever was not evaluated because it
    needs a new dependency and a model download that no owner decision has authorised.

**About the method**

12. **Cached embeddings.** Images were scored from the embedding cache built in Milestone 5, not re-encoded
    from pixels. The recognition stage and the pipeline's own decision were compared image by image (§8).
13. **Bootstrap limits.** Percentile intervals collapse at 0 and 1 and are coarse when few photographer
    groups carry the errors; no multiplicity correction is applied (§9).
14. **One deterministic run.** The system has no random component, so there is no run-to-run variance to
    report; the only randomness is the seeded resampling. One input is the calendar: a dated visitor
    statement is quoted only while its source's update date is within three years of the day of the run
    (D-Q27), so the answers to opening-hours and price questions depend on the run date in the run table.
15. **Confidence is not a probability.** The stated confidence is a rescaled score (reliability figure, §5).
16. **Not measured here:** latency and cost (AC-15, Milestone 11), Arabic content, robustness to image
    corruption, and anything on the holdout.
17. **Reproduction.** Images, weights and build artifacts are machine-local (D-008) and identified by
    fingerprint only. Reproducing this report from a clean clone (AC-16, Milestone 12) means reading the
    test split again, which this protocol does not grant (D-Q31).

**From the results**

18. **The false-rejection estimate rests on one photographer.** One photographer contributes 31 of the 91
    known test images (21 of Hatshepsut's 31 and 10 of Abu Simbel's 20) and 15 of the 16 rejections. Among
    the other 60 images, from 25 photographers, one is rejected (0.017). The split does not hold enough
    photographers per landmark to say which rate is typical (Hatshepsut and Qaitbay have four test
    photographers each), and Hatshepsut's and Abu Simbel's galleries are themselves dominated by one
    photographer each (Gate B gap).
19. **Fusion's benefit is not visible in the answer proxies** (§8). AC-14 as written would not retain it on
    these numbers; the proxies may simply not score what fusion changes.
20. **The verifier never fired** (0 of 2483), so this evaluation says nothing about how well it detects a
    bad claim.
21. **Ambiguous views are answered at monument level.** Thirty-six of the 42 ambiguous Giza views are
    identified as the Great Sphinx and receive quoted statements about it, 26 without a weak-match caveat.
    D-015 counts a site-level answer or an abstention as correct for such views, and the metric used since
    Milestone 4 accepts any monument of the right site as a site-level answer. Whether each view shows the
    Sphinx is not labelled, so the number of wrong monument-level answers among the 36 is unknown and is in
    no error count of §10.
22. **The near-OOD acceptance estimate is concentrated too.** The 124 near-OOD test images come from 42
    photographers; 13 of the 31 accepted images are one photographer's, and the 14 Meroe images taken for
    the Sphinx come from two. Among the known images, three photographers hold 59 of the 91 (31, 15 and 13)
    and 16 of the 26 contribute one image each. With clusters this few and this uneven, percentile
    intervals are rough and may be too narrow.
23. **The acceptance rules for AC-1 to AC-5 were not written blind.** They were fixed in the
    preregistration before this run, but after Milestone 5 had published the results of the same policy on
    the same split. They are the Milestone 5 readings or stricter (Milestone 5 reported AC-1 as met for the
    recognizer and 0.824 with rejections charged, and AC-4 as not met for near-OOD and met for far-OOD).
    “Partly met” is a label of this report, not a status the specification defines: under the deployed
    reading AC-1 is not met.
24. **Some numbers in the prose were computed after the run** from the per-image rows of the result
    (`recognition.rows`, `images.variants.production.rows`): the split of the 16 rejections by photographer,
    landmark and failing threshold, the rate among the other 60 images, the confidence of the wrongly
    accepted images, the photographer counts in item 22 and the statement and caveat counts for accepted
    lookalikes and ambiguous views. They are descriptive, were not preregistered, decide no status and have
    no interval.
25. **The figures are not in the repository** (D-008). They are regenerated from the result by
    `eye-of-ra gate3-report --update`; the reproducibility manifest holds their hashes.
26. **“Met” is not “passed”.** A status in §14 says that an automatic measurement reaches its target. The
    recognition and evidence criteria (AC-1 to AC-6) rest on labels no person has audited and AC-7 on a
    development question set, and PROJECT_SPEC.md §8 declares no criterion passed that depends on the
    delegated validations. None of the statuses is a research acceptance.
27. **AC-3 depends on its reading.** Over known images macro-F1 is 0.913; with the accepted lookalikes
    counted as false positives it is 0.784 (§5).

## 14. Acceptance criteria AC-1 to AC-14

Statuses follow the rules frozen in the preregistration (`plan.acceptance_rules`): the point estimate is
compared with the target of PROJECT_SPEC.md §5; “(interval contains the target)” marks a comparison that is
not statistically established. No threshold was changed. AC-15 to AC-18 belong to other milestones.

<!-- gate3:acceptance -->
| ID | Criterion | Target | Measure | Result [95 % interval] | Status |
|---|---|---|---|---|---|
| AC-1 | Top-1 accuracy, in-distribution, monument level | >= 0.90 | recognizer top-1 | 90/91 = 0.989 [0.978, 1.000] (met) | **partly met** |
|  |  |  | as deployed | 75/91 = 0.824 [0.656, 1.000] (not met) (interval contains the target) |  |
| AC-2 | Top-1 accuracy, physical-site level (sites with >= 2 identities) | >= 0.95 | - | - | **not applicable** |
| AC-3 | Macro-F1, monument level | >= 0.88 | macro-F1 as deployed | 0.913 [0.851, 1.000] (interval contains the target) | **met** |
|  |  |  | macro-F1 of the recognizer | 0.990 [0.983, 1.000] |  |
| AC-4 | False acceptance at in-distribution false rejection <= 0.05, per distractor set | near-OOD <= 0.15; far-OOD <= 0.05 | known false rejection, production thresholds | 16/91 = 0.176 [0.000, 0.344] (not met) (interval contains the target) | **not met** |
|  |  |  | near-OOD false acceptance, production thresholds | 31/124 = 0.250 [0.118, 0.377] (not met) (interval contains the target) |  |
|  |  |  | far-OOD false acceptance, production thresholds | 0/143 = 0.000 [0.000, 0.000] (met) |  |
|  |  |  | near-OOD false acceptance at matched false rejection (descriptive) | 71/124 = 0.573 [0.020, 0.872] (interval contains the target) |  |
|  |  |  | far-OOD false acceptance at matched false rejection (descriptive) | 0/143 = 0.000 [0.000, 0.000] |  |
| AC-5 | OOD AUROC per distractor set; risk-coverage curve and reliability diagram published | near-OOD >= 0.90; far-OOD >= 0.97 | near-OOD AUROC | 0.912 [0.850, 0.992] (met) (interval contains the target) | **met** |
|  |  |  | far-OOD AUROC | 1.000 [0.999, 1.000] (met) |  |
|  |  |  | expected calibration error | 0.408 |  |
| AC-6 | Visual evidence Recall@5 on in-distribution images, independent of the decision | >= 0.95 | visual Recall@5 | 91/91 = 1.000 [1.000, 1.000] | **met** |
| AC-7 | Text evidence Recall@5 of the gold passage, oracle and predicted landmark | >= 0.85 (oracle) | oracle Recall@5 | 68/79 = 0.861 [0.772, 0.937] (interval contains the target) | **met** |
|  |  |  | predicted Recall@5 | 1268/1800 = 0.704 [0.549, 0.918] |  |
| AC-8 | Citation presence: factual sentences carrying a citation | 100 % | cited sentences | 9250/9250 = 1.000 | **met** |
| AC-9 | Citation validity: citations resolving to evidence of the returned pack | 100 % | valid citations | 33546/33546 = 1.000 | **met** |
| AC-10 | Claim support: claims entailed by their cited evidence | >= 0.95 (human audit) | statements passing the rule checks (proxy) | 2483/2483 = 1.000 | **DELEGATED / PENDING** |
| AC-11 | Factual correctness: claims judged true against gold | >= 0.90 (human audit) | answered questions matching the gold (proxy) | 1584/1643 = 0.964 [0.907, 1.000] | **DELEGATED / PENDING** |
| AC-12 | Answer completeness: gold answer elements covered | >= 0.80 (human rating) | gold elements found (proxy) | 1880/2677 = 0.702 | **DELEGATED / PENDING** |
|  |  |  | answerable pairs fully answered (proxy) | 1584/2304 = 0.688 [0.546, 0.879] |  |
| AC-13 | Fabricated answers when the decision is unknown or the evidence is empty | 0 | fabricated answers | 0 in 1077 opportunities | **met** |
| AC-14 | Fusion ablation: full pipeline against recognition plus text-only retrieval on AC-10 to AC-12 | fusion not worse on any and better on at least one (human-rated) | production against fusion_off (proxies, anchored questions) | proxies in the ablation tables | **DELEGATED / PENDING** |
|  |  |  | production against text_only (proxies, anchored questions) | proxies in the ablation tables |  |
<!-- /gate3:acceptance -->

Notes on the table:

- **AC-1 is partly met.** The recognizer reaches the target (0.989); the deployed policy does not (0.824),
  because it rejects known images. Which of the two readings the criterion means was left open in Milestone
  5; both are reported; “partly met” says that the first is met and the second is not, and it is not a
  status the specification defines (D-Q4).
- **AC-4 is not met** on known rejection (0.176 against 0.05) and on near-OOD acceptance (0.250 against
  0.15); far-OOD acceptance meets its target (0/143). For both failing rates the photographer-level interval contains the target, which reflects the
  clustering of the errors and not a chance that the target is met (§9).
- **AC-3, AC-5 and AC-7 are met at the point estimate with intervals that contain the target.** Read them as
  “consistent with the target”, not as demonstrated.
- **AC-7** is judged on a development question set (D-Q23). The predicted-landmark rate, 0.704, has no
  target.
- **AC-8 and AC-9** hold by construction (an answer whose citations fail is withdrawn); no answer was
  withdrawn.
- **AC-2** cannot be measured on this dataset.
- **AC-6** is met at the point estimate and not established at the level of photographers (§9).
- **AC-13** holds by construction for unknown decisions, and its empty-evidence half had no opportunity
  (§7).
- **AC-14:** on the automatic proxies the full pipeline is better than the pipeline without fusion rules
  on none of AC-10 to AC-12, which under the criterion's own rule would not retain fusion.
- **“Met” means that an automatic measurement reaches its target**, on unaudited labels and development
  sets. It is not a declaration that a criterion is passed (PROJECT_SPEC.md §8; §13, item 26).
- AC-8, AC-9, AC-13 and the gold-element proxy have no interval; AC-2 has no measure.
- **AC-10, AC-11, AC-12 and AC-14** are DELEGATED / PENDING: the proxies beside them are not the criteria.

## 15. Gate 3 acceptance decision

<!-- gate3:gate_decision -->
| Status | Criteria |
|---|---|
| met | AC-3, AC-5, AC-6, AC-7, AC-8, AC-9, AC-13 |
| partly met | AC-1 |
| not met | AC-4 |
| not applicable | AC-2 |
| DELEGATED / PENDING | AC-10, AC-11, AC-12, AC-14 |

Point estimates whose 95 % interval contains the target (verdict not established): AC-1 (as deployed), AC-3 (macro-F1 as deployed), AC-4 (known false rejection, production thresholds), AC-4 (near-OOD false acceptance, production thresholds), AC-4 (near-OOD false acceptance at matched false rejection (descriptive)), AC-5 (near-OOD AUROC), AC-7 (oracle Recall@5).
<!-- /gate3:gate_decision -->

**Gate 3 is not declared passed.** The reasons, in order:

1. **Human-dependent criteria are open.** AC-10, AC-11, AC-12 and AC-14 require the independent answer audit
   (D-Q25), which is delegated to a second developer after Milestone 12 (D-032). The package for it is
   prepared and current; no human judgement exists and none was generated.
2. **Not every automatic criterion is met.** AC-4 is not met and AC-1 is met only for the recognizer.
3. **The inputs of the recognition metrics are not validated.** The image labels are agent-made and the
   label audit is DELEGATED / PENDING (D-Q19); Gate B remains open on that audit and on three galleries above
   the single-photographer cap.
4. **Gate 2's independent retrieval evaluation is open** (D-Q23): AC-7 is measured on a development set.

What this milestone does establish:

| Kind | Content |
|---|---|
| Engineering checks passed | One preregistered batch, run once, with the access recorded; result, preregistration, ledger, report tables and figures tied together by hashes and checked by tests; quality suite green (Appendix B) |
| Automatic metrics measured | AC-1, AC-3, AC-4, AC-5, AC-6, AC-7, AC-8, AC-9, AC-13 with numerators and denominators, and 95 % intervals where they can be computed; eight preregistered ablations; a fifteen-category error taxonomy |
| Human-dependent, pending | AC-10, AC-11, AC-12, AC-14; the image-label audit (D-Q19); the independent question set (D-Q23); the answer audit (D-Q25) |
| Not applicable | AC-2 (no site with two evaluated identities) |
| Unresolved research questions | Whether the false-rejection rate is 0.18 or nearer 0.05 beyond one photographer; how to reject pyramid and sea-fort lookalikes (D-Q14, D-Q20); whether a dense retriever closes the lexical misses (D-Q22); what the fusion rules contribute to answers and how AC-14's comparison is defined (D-Q30); how well the claim verifier detects a bad claim |

What would be needed to close the gate: the three delegated validations; an owner decision on the operating
point and on the reading of AC-1 and AC-4 (D-Q4), which this milestone deliberately did not take from test
results; and, for any further recognition claim, new evaluation images, since this test split is now
consumed (D-033).

**Owner decision (D-035, 2026-11-10).** Engineering continues with Milestones 10 to 12 while Gate 3 remains
open. This is a provisional continuation, not a research or release acceptance: every status above stands,
the three delegated validations stay DELEGATED / PENDING until after Milestone 12, and no later document may
describe Gate 3 as met on the strength of this decision.

## Appendix A. Artifacts

| Artifact | What it is |
|---|---|
| [milestone_09_test_access_protocol.md](milestone_09_test_access_protocol.md) | The protocol, written before test access, with the recorded deviation |
| [milestone_09_preregistration.json](milestone_09_preregistration.json) | Plan, production configuration, fingerprints, ablation hypotheses, acceptance rules; frozen before the run |
| [milestone_09_test_access_ledger.json](milestone_09_test_access_ledger.json) | The one access to the test split: start, end, status, hash of the result |
| [milestone_09_gate3_eval.json](milestone_09_gate3_eval.json) | The result: every stage, the acceptance table, the error taxonomy, per-image rows, the per-image answer matrix |
| `milestone_09_plots/` (generated; **not in git**, D-008) | Five SVG figures written from the result by `eye-of-ra gate3-report --update`; their hashes are in the reproducibility manifest |
| [milestone_09_reproducibility.json](milestone_09_reproducibility.json) | Run, fingerprints, environment, resampling, commands and the SHA-256 of every artifact above and of this report |
| [milestone_09_source_snapshot.json](milestone_09_source_snapshot.json) | Per-file hashes of the code that ran (`fbc62a32…`, 158 files), for `eye-of-ra source-snapshot --check` on the commit that will hold it |
| [milestone_09_evaluation_inputs.json](milestone_09_evaluation_inputs.json) | Per-file hashes of the data the run read (`0c9a774c…`), separate from the code |

## Appendix B. Commands and checks

All commands were run on 2026-11-10 (times in UTC) from the working tree based on `dc54169`; the tree was
not committed. `HF_HUB_OFFLINE=1` was set so that building the pipelines contacts no model hub.

| Step | Command | Outcome |
|---|---|---|
| Preflight | `git status`, `git rev-parse HEAD origin/main`; `eye-of-ra source-snapshot --check reports/milestone_08_source_snapshot_final.json`; `eye-of-ra evaluation-inputs --check reports/milestone_08_evaluation_inputs.json`; `eye-of-ra answer-audit-package --check`; GitHub Actions page | Clean tree at `dc54169…` = `origin/main`; SAME; SAME; CURRENT; run #7 for `dc54169` completed successfully |
| Independent code review before the freeze | a separate agent session read the batch code without access to evaluation data | No crash on test-only paths; thirteen defects reported, all material ones corrected and covered by tests before the freeze (D-033) |
| Rehearsals with the frozen code | `uv run eye-of-ra gate3-evaluate --split val`; `uv run eye-of-ra gate3-evaluate --split calib` | Five stages each; acceptance table, taxonomy, report blocks and plots recompute from the saved results; source snapshot `fbc62a32…` |
| Preregistration | `uv run eye-of-ra gate3-preregister --rehearsal artifacts/slice-0.2.0/gate3/rehearsal_val.json --rehearsal artifacts/slice-0.2.0/gate3/rehearsal_calib.json` | Written 14:24:09; SHA-256 `7c1e15aa…` |
| **Final run** | `uv run eye-of-ra gate3-evaluate --final` | Launched 14:24:21; ledger entry created 14:24:31; first stage output 14:24:37; five stages in 1011.1 s; ledger closed `completed` 14:41:15; result SHA-256 `e5d25488…` equals the ledger's record |
| Report | `uv run eye-of-ra gate3-report --update`; `uv run eye-of-ra gate3-report --check`; `uv run eye-of-ra gate3-report --manifest reports/milestone_09_reproducibility.json`; `uv run eye-of-ra gate3-report --check-manifest reports/milestone_09_reproducibility.json` | 25 blocks and 5 plots written; `RESULT: CURRENT`; manifest written; `RESULT: CURRENT` |
| Provenance | `uv run eye-of-ra source-snapshot --out reports/milestone_09_source_snapshot.json` and `--check` of it; `uv run eye-of-ra evaluation-inputs --out reports/milestone_09_evaluation_inputs.json` | `fbc62a32…` (158 files): the preregistered snapshot, the one the result records and the tree as it stands; inputs `0c9a774c…`, unchanged since Milestone 8 |
| Quality suite | `ruff check .`; `ruff format --check .`; `mypy`; `lint-imports`; `pytest --cov`; `pip-audit` | All checks passed; 180 files formatted; no issues in 155 source files; 4 contracts kept; 576 passed, 4 skipped (the gated tests), coverage 89.07 % (fail-under 80); no known vulnerabilities |
| Gated real-model tests | `EYE_OF_RA_RUN_MODEL_TESTS=1 pytest` on the real-encoder test, the calibration-split regression pins and a smoke rehearsal on validation images | 4 passed with `EYE_OF_RA_RUN_MODEL_TESTS=1` (real encoder, policy metadata, calibration-split pins, smoke rehearsal on validation images); none of them reads a test or holdout image |
| Data validation | `eye-of-ra validate-registry`; `eye-of-ra validate-manifest` for 0.1.0 and 0.2.0; `eye-of-ra check-corpus --questions data/corpus/eval/questions-0.1.0.json` | `RESULT: OK` four times |
| Audit package | `uv run eye-of-ra answer-audit-package --check` | CURRENT (`88f7a0c3fa76`); no annotations exist; audit DELEGATED / PENDING |

**Not verified.** When this report was written CI had not run on these changes; the CI result of the
commit that holds it is recorded in IMPLEMENTATION_STATUS.md by a later commit. No human has judged an image label, a
retrieval question or an answer. The holdout was not read. Latency was not measured. The result was
produced once and has not been reproduced on another machine.

## Appendix C. Findings of the code review before the run, and what became of each

Because the batch could not be repeated, its code was read once before the freeze by a separate agent
session with no access to evaluation data. It reported no crash on test-only paths and thirteen findings.

| # | Finding | Resolution |
|---|---|---|
| 1 | Ambiguous views were counted among the accepted distractors of the image suite | Corrected: distractors are near- and far-OOD images only; ambiguous views have their own block (accepted, own site, another site, caveat). Test added |
| 2 | The calibration finding “wrongly accepted images” used the wrong set (it included ambiguous views accepted at their own site and left out misidentified known images) | Corrected: the set is every accepted image the recognition rules classify as an error. Test added |
| 3 | A second final run could be obtained by naming another ledger file | Corrected: preregistration, ledger and result have fixed locations, the arguments are gone, the ledger is created exclusively. Tests added. **Remains by design:** deleting the ledger file, or constructing a grant in code, is not prevented; both would show in the repository history |
| 4 | A failure after the fifth stage, or a write to a closed output stream, would have recorded the run as failed and lost its results | Corrected: the complete stage results are saved before anything is derived from them; progress output cannot raise; an interrupt is recorded. **Residual:** the failure path of the derived sections is covered by a unit test of the derivation, not by an end-to-end test of the command |
| 5 | A landmark without an anchor image silently shrank the anchored and injection suites | Corrected in the generated report: cases run, anchor images and dropped cases are shown. In the run all four landmarks had an anchor (147 of 147 cases) |
| 6 | An answer that failed closed on an internal error was indistinguishable from an ordinary abstention | Corrected: such answers are counted in both suites and in the taxonomy. Test added. In the run: 0 of 4114 |
| 7 | An incomplete embedding cache would have been discovered only after the test split was opened | Corrected: the image ids of the evaluated split are compared with the cache's id list before access. In the run: 400 of 400 images, none missing |
| 8 | AC-13 counted evidence items, which its rule does not name, and could count one answer twice; AC-5 could return “partly met”, which its rule does not define | Corrected before the preregistration: AC-13 counts answers that state something; AC-5 is met only if both distractor sets reach their targets. Tests added |
| 9 | “Answers withdrawn by the citation check” could over-count, because single statements removed by the verifier carry the same issue codes | Corrected: read from the abstention itself. In the run: 0 |
| 10 | Two definitions of “correct” were mixed (one ignores strings a case forbids) | Corrected for the end-to-end suite, which uses the answer class throughout. **Open:** in the anchored suite the column “Correct of answerable” still comes from the Milestone 8 code that ignores forbidden strings. It made no difference in the run (no forbidden string was found; 85 in both readings) |
| 11 | Statuses were compared with values already rounded to four decimals | Corrected: statuses use the unrounded value. Test added. **Open:** the AC-2 measure would still be compared after rounding; AC-2 is not applicable on this dataset |
| 12 | Protocol loose ends: the manifest is parsed before the grant; two runs started together could both be granted; a killed process leaves its entry `started`; a grant can be constructed in code | Exclusive creation of the ledger and recording of interrupts were added. **Documented, not removed:** the manifest is one file for all splits and is parsed whole before the grant (protocol §3); a killed process leaves `started`, which closes the split as well; a grant is an ordinary object, and a test checks that only the ledger adapter constructs one in `src/` |
| 13 | A distractor without a category would have dropped out of the per-category tables | Corrected. Test added. In the run every distractor has a category and the category rows add up to the totals |
