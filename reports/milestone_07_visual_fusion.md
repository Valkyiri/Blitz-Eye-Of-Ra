# Milestone 7 — Visual Evidence Retrieval and Multimodal Fusion

Date: 2026-11-10. Base commit `06dc3d3` (Milestone 6 reviewed, committed, CI #5 green). This milestone's
changes were committed on `main` on 2026-11-10 as `feat: complete milestone 7 visual evidence and fusion`
after independent review. Author of the work and of this report: the AI agent (Claude),
on the owner's Milestone 7 brief. Every number comes from commands run in this session; the commands are
named.

> **Standing limitations, unchanged by this milestone.** Gate B remains OPEN: three galleries of dataset
> 0.2.0 exceed the 40 % single-photographer cap (Sphinx 41.8 %, Hatshepsut 66.7 %, Abu Simbel 58.6 %) and no
> independent human label audit exists (D-026, D-Q19). Gate 2's independent question/evidence evaluation
> remains pending: the question set is agent-authored (D-Q23). Near-OOD recognition is not solved (29 of
> 170 near distractors on `calib` are accepted by the unchanged Milestone 5 policy). Unsupported-question
> abstention remains weak (D-028). The reserved image holdout was not read; the frozen test split was not
> read by any Milestone 7 command (the pre-existing gated regression test from Milestone 5 still pins nine
> test-image decisions and was run unchanged).

## 1. Design and implementation summary

Milestone 4 presented the first five gallery hits of the identified landmark as "visual evidence" and quoted
the first three retrieved passages. Milestone 7 keeps the recognizer, the thresholds, the gallery index, the
corpus and the hybrid retriever exactly as they are and adds two typed layers between them and the answer:

- `domain/visual_evidence.py` — *supporting visual evidence* is selected from the *gallery matches* under a
  named `FusionPolicy` (`baseline` = Milestone 4 order; `diverse` = production default). Selection validates
  provenance, suppresses near-duplicates, enforces photographer diversity and flags weak sets. Evidence items
  carry `source_group_id` and `rank`.
- `domain/fusion.py` — fusion rules: the decision is final; evidence of both streams is restricted to the
  identified landmark; passages *about* another registry landmark are annotated and withheld from quoting
  unless asked about; low confidence, duplicate suppression, single-photographer sets and site-level
  abstentions raise flags; an abstention between monuments of one physical site yields a typed `site_hint`.
- `domain/answers.py` — the answer's second sentence now states the calibrated confidence as "a rescaled
  score, not a probability" together with the number of photographs and photographers that support the
  match, cited with the same `[V#]` labels. A gallery similarity never reads as certainty.
- `application/pipeline.py` — `answer_embedding` runs the pipeline from a cached embedding (evaluation);
  `_fuse` applies the policy; `interfaces/composition.py` validates every gallery record's provenance at load
  time (`load_provenance`, fail closed per record) and wires `EYE_OF_RA_FUSION_POLICY`.
- `application/fusion_eval.py` + `eye-of-ra evaluate-fusion` — the evaluation described in §4.
- API (additive only): `source_group_id`, `rank` on visual evidence; `related_landmark_ids` on text evidence;
  `site_hint` and `coverage_flags` on `/v1/identify`; `fusion_policy` in `/v1/version`. `ask --json` mirrors
  them. No route, field or status code changed.

Not built, on purpose: geometric verification (Milestone 5 showed no confusable-group error that global
features cannot separate: 0 wrong identifications among 112 identified development images here), joint
image–text retrieval, caption-based query expansion and rerankers (D-016; ARCHITECTURE §5.5 options (b), (c)).

## 2. Visual retrieval strategy and provenance safeguards

**Three things are kept apart.** *Gallery matches* are the twenty nearest gallery vectors and drive
recognition. *Supporting visual evidence* is the subset a reader can check, selected as below. *Recognition
confidence* is the calibrated decision score from Milestone 5 and is never derived from how many or how
similar the evidence images are.

**Selection (`select_visual_evidence`)**, over the hits of the identified landmark in rank order:

1. A hit whose image is not a validated gallery record is skipped and flagged `stale_gallery_reference`; one
   excluded at load time is skipped and flagged `invalid_image_metadata`.
2. (`diverse`) A hit that is a near-duplicate of an already chosen image is suppressed: embedding cosine
   ≥ 0.97 or perceptual-hash Hamming distance ≤ 8 (the rule `assign-splits` already applies across splits).
   Thresholds come from the real gallery: of 6625 same-landmark gallery pairs, 13 have cosine ≥ 0.97 (11 by
   one photographer; the top pair is an exact duplicate at 0.999 with hash distance 0), 97 have cosine ≥ 0.95
   (64 by one photographer), and 4 pairs have hash distance ≤ 8. 0.95 would start merging different views by
   the same photographer; 0.97 removes bursts and crops.
3. (`diverse`) At most two images per photographer (`source_group_id`) in a first pass; when fewer than k
   remain the cap is relaxed in rank order and `visual_evidence_group_cap_relaxed` is raised (the Abu Simbel
   gallery has two photographers, D-026).
4. Flags: `near_duplicates_suppressed`, `visual_evidence_single_group` (one photographer),
   `weak_visual_evidence` (fewer than two images).

Why diversity matters here: for 90 of the 232 gallery images, all five nearest gallery neighbours come from a
single photographer, so rank order alone shows one person's shots.

**Provenance safeguards.** `load_provenance` accepts a gallery record only with a landmark id, an absolute
http(s) `source_url` (RFC 3986 normalised), an admissible license class from the license table, attribution
text unless the license is public domain, and a known view type; it records the reason for every exclusion
(0 of 232 records excluded on dataset 0.2.0, so `excluded_gallery_images: 0` in `/v1/version` metadata).
Every evidence item keeps the Commons page URL, license, attribution text, photographer group, view type,
similarity and rank; `ImageEvidence` still refuses non-public-domain items without attribution.

## 3. Fusion policy and uncertainty handling

Rules (`domain/fusion.py`, D-029), in words:

1. **The recognition decision is final.** Text or metadata never upgrade an `Unknown` or change the identified
   landmark; the evaluator verifies that both policies produce identical decisions (451/451).
2. **One identity per pack.** Visual and text evidence are restricted to the identified landmark. A passage
   that names another registry landmark is *about* it when it comes from a site- or mention-scoped document
   or does not name the identified landmark; such a passage gets `related_landmark_ids` and is withheld from
   quoting unless the question asked about that landmark (`passage_names_other_landmark` is raised). A
   landmark-scoped passage that names its own monument and mentions another in passing (Karnak in a
   procession, Khufu as the Great Pyramid's builder) stays quotable. A strict first version withheld every
   passage naming another landmark; it removed 138 of 1008 quotes on the development set (13.7 %), the same
   count the refined rule removes here because the affected chunks are mention-scoped Nubia-campaign and
   Giza-complex paragraphs; the refined rule keeps the three landmark-scoped chunks that name both.
3. **Uncertainty is explicit.** `low_confidence_identification` when the calibrated confidence is below 0.5
   (47 of 112 identified development images); the answer's confidence sentence; `weak_visual_evidence`,
   `visual_evidence_single_group`, `low_support`, `conflicting_evidence`, `wider_scope_evidence` from
   Milestone 6; `question_names_other_landmark`.
4. **Ambiguous site, no monument claim.** An `Unknown(low_margin)` whose hypotheses within the margin all share
   one physical site yields a `SiteHint` (site id, competing hypotheses, reason) and nothing else; the
   abstention message names the site and the candidates and says the monument could not be determined
   (D-015: a site-level answer counts as correct for ambiguous images). Low-similarity abstentions get no
   hint because the image may show nothing in the registry. On dataset 0.2.0 this path never fires (every
   slice identity is alone at its site; the 42 ambiguous Giza images are in the frozen test split); it is
   verified by synthetic tests only (D-Q24).
5. **Abstained packs are empty by construction** (`EvidencePack` raises otherwise).

Fusion is simple and explainable; no reranking was introduced (brief §4).

## 4. Evaluation datasets and methodology

Command: `eye-of-ra evaluate-fusion --out artifacts/slice-0.2.0/fusion_eval.json` (copied to
`reports/milestone_07_fusion_eval.json`; 31 s plus the latency sample).

- **Images:** every admitted image of the `val` and `calib` splits of dataset 0.2.0 that has a cached embedding
  of the production encoder (`timm:vit_small_patch14_dinov2.lvd142m@224`, Milestone 5 cache): 451 images
  from 181 photographer groups — 121 known (Sphinx 36, Hatshepsut 34, Abu Simbel 24, Qaitbay 27; `val` 63
  + `calib` 58), 170 near-OOD and 160 far-OOD distractors (all `calib`). The use case refuses `test` and
  `holdout`. `calib` images were used to fit the Milestone 5 thresholds, so recognition outcomes on them are
  optimistic; selection and fusion fit nothing, so the evidence metrics are not tuned on them.
- **Questions:** the Milestone 6 question set (`questions-0.1.0.json`, SHA-256 `c6e760d0…`), up to three
  answerable questions per correctly identified known image → 336 runs. The set is agent-authored (D-Q23).
- **Policies:** `baseline` (Milestone 4 fusion behaviour: first five hits of the identified landmark, first
  three retrieved passages quoted) and `diverse` (Milestone 7). Same recognizer, thresholds, gallery,
  corpus and retriever; the only differences are selection, annotation and flags.
- **Metrics and denominators:** visual Recall@5 and Recall@1 of the raw gallery hits against the true
  identity, independent of the decision (121 known images; 95 % photographer-group bootstrap interval, 500
  resamples, seed 20261109); recognition outcomes; evidence count, distinct photographers,
  single-photographer packs and near-duplicate pairs inside packs (112 identified images); abstention
  preservation on distractors (330 images; an `Unknown` must yield an empty pack); text recall of a gold
  passage among the three returned, cross-landmark contamination of returned passages, quoted passages,
  quoted passages naming another landmark not asked about, unsupported citations (a citation to a passage
  with support below 0.3 or to no passage), verification issues (336 runs); decision agreement across
  policies (451); end-to-end wall time on 16 real `val`/`calib` images per policy (encode, recognise, fuse,
  compose), with and without a question.
- **Not measured:** AC-14 (fusion vs text-only on claim support, correctness, completeness) needs
  human-rated grounding metrics that exist only from Milestone 8; §5 reports proxies and says so. The
  ambiguous-image path (§3 rule 4) has no development images (D-Q24).

Procedure summary: for each image, `answer_embedding(vector)` once for the overview and once per question;
raw hits, decision, pack and answer are inspected; nothing is re-fitted.

## 5. Baseline versus improved results

| Metric (denominator) | `baseline` (M4 fusion) | `diverse` (M7) |
|---|---|---|
| Visual Recall@5 of raw hits (121 known images) | 121/121 = 1.000 [1.000, 1.000] | same (selection does not change hits) |
| Visual Recall@1 (121) | 1.000 | same |
| Identified correctly / wrongly / abstained (121) | 112 / 0 / 9 | 112 / 0 / 9 (decisions identical, 451/451) |
| Abstention preserved with empty pack (far 160, near 170) | 160/160; 141/170 abstained, all empty | same |
| Near-OOD false accepts (170) | 29 (0.171) | 29 (unchanged recognizer) |
| Mean distinct photographers per evidence pack (112) | 3.05 | 3.46 |
| Single-photographer packs (112) | 17 | 0 |
| Near-duplicate pairs inside packs (112) | 42 | 0 (64 hits suppressed) |
| Packs with cap relaxed (112) | — | 38 (Abu Simbel: two photographers) |
| Packs with wrong-identity images (112) | 0 | 0 |
| Text recall of a gold passage (336 runs) | 239/336 = 0.711 [0.621, 0.791] | same (retrieval unchanged) |
| Returned passages of another landmark (1008) | 0 | 0 |
| Quoted passages (336 runs) | 1008 | 870 (138 withheld, 13.7 %) |
| Quoted passages naming another landmark, not asked about | 138 | 0 |
| Unsupported citations (quoted) | 0/1008 | 0/870 |
| Citation-verification issues | 0 | 0 |
| `low_confidence_identification` raised (112) | not available | 47 |
| End-to-end p50 / p95, overview (16 real images) | 142 / 159 ms | 185 / 227 ms |
| End-to-end p50 / p95, with question (16) | 145 / 205 ms | 185 / 194 ms |

Per landmark (both policies): Abu Simbel 24/24 identified, Sphinx 33/36 (3 abstained), Hatshepsut 32/34
(2 abstained), Qaitbay 23/27 (4 abstained); visual Recall@5 1.0 for each.

Reading: `diverse` is not worse than `baseline` on any measured metric except latency (+43 ms p50, from
provenance checks, pairwise duplicate tests and alias detection on three passages) and the number of quoted
passages (fewer by design, each withheld quote being a passage about another monument), and it is better on
photographer diversity, duplicate suppression, cross-landmark quoting and stated uncertainty. Recognition and
retrieval quality are identical by construction. This is a proxy for AC-14, not the AC-14 measurement.

## 6. Failure cases and limitations

- **Near-OOD acceptance is untouched.** 29 of 170 near distractors on `calib` are identified (Red Pyramid,
  Meroë, Castello Maniace and similar, D-025); fusion then attaches genuine evidence of the wrong monument to
  the pack. The policy flags cannot see this error; only recognition can fix it (D-Q20, Milestone 9).
- **Low confidence is common among correct identifications.** 47 of 112 correct identifications carry
  confidence below 0.5 because confidence is a rescaled similarity above the calibrated threshold; the flag
  is honest, not a defect, and Milestone 8 must render it without over- or under-claiming.
- **The near-duplicate rule is a heuristic.** Cosine ≥ 0.97 on DINOv2 CLS embeddings catches bursts and
  crops; hash distance ≤ 8 catches recompressions; neither catches the same view by two photographers, and
  both could merge two genuinely different photographs taken from the same spot. The suppressed pairs are
  recorded per pack (`suppressed`) but not shown to the user.
- **Diversity has a ceiling set by the data.** Abu Simbel has two photographers in the gallery (Gate B gap),
  so 38 packs relax the cap; one pack still ends with a single photographer.
- **Related-landmark withholding is alias-based.** "Sphinx" and "Great Pyramid" are generic words as well as
  aliases, so a Hatshepsut passage about sphinx-lined causeways can be withheld; conversely a passage about
  Khafre's pyramid that never uses an alias is not detected. Withheld passages stay in the pack with
  `related_landmark_ids`, so nothing is hidden from Milestone 8.
- **Lexical text failures persist** (text recall 0.711 under the predicted identity; Milestone 6 §5).
- **Site hints are untested on real data** (D-Q24).
- **Evaluation partitions.** `calib` was used for Milestone 5 thresholds; results on it are optimistic for
  recognition; the question set is agent-authored and was a development set in Milestone 6; no human
  relevance or grounding judgement exists anywhere in this report.

## 7. Reproducibility and quality-check results

Reproduction: `eye-of-ra evaluate-fusion` (needs the Milestone 5 embedding cache, the built gallery and the
calibration file under `artifacts/slice-0.2.0/`); `eye-of-ra ask photo.jpg --question "…" --json` shows
`source_group_id`, `rank`, `related_landmark_ids`, `site_hint` and the flags; `EYE_OF_RA_FUSION_POLICY=baseline`
reproduces the Milestone 4 evidence. The report records git commit, package version, encoder, gallery size,
excluded gallery images, policy metadata (thresholds, dataset identifiers), question-set digest and
bootstrap seed.

Checks run on 2026-11-10 after the last code change, all with `uv run` (the CI commands):

| Check | Result |
|---|---|
| `ruff format --check` / `ruff check` | 135 files already formatted; all checks passed |
| `mypy` (strict) | no issues in 118 source files |
| `lint-imports` | 4 contracts kept, 0 broken |
| `pytest --cov` | 373 passed, 3 skipped (gated), coverage 86.90 % (threshold 80 %) |
| gated real-model tests (`EYE_OF_RA_RUN_MODEL_TESTS=1`) | 3 passed |
| `pip-audit` | no known vulnerabilities found |
| `validate-registry`; `validate-manifest` 0.1.0 and 0.2.0 | OK; OK; OK (expected mixed-versions warning) |
| `check-corpus --questions …` | RESULT: OK |

Tests added: `tests/unit/test_visual_evidence_fusion.py` (hash distance, baseline order, photographer cap and
relaxation, duplicate suppression by hash and by embedding, stale and invalid references, weak and
single-group flags, site hints and their invariants, evidence-pack invariants, related-landmark annotation
by scope and self-mention, quotability when asked, confidence flags, the confidence sentence and the site
hint in the abstention message), `tests/unit/test_fusion_pipeline_and_eval.py` (gallery vector access, both
policies on synthetic images: same decision, different evidence, withheld and asked-about passages, low
confidence flag, empty packs for unknown images, provenance loading fail-closed per record, refusal of frozen
splits, near-duplicate pair counting, the evaluation report's denominators and agreement), and the API test
for the additive fields. Five Milestone 4/6 tests were updated for the new confidence sentence. Changed files:
`src/eye_of_ra/domain/{visual_evidence,fusion,evidence,answers,ports,aliases}.py`,
`application/{pipeline,fusion_eval}.py`, `adapters/numpy_gallery.py`, `config/settings.py`,
`interfaces/{composition,api,cli,cli_slice,cli_fusion}.py`, `pyproject.toml`, `.env.example`, docs and
this report.

## 8. Acceptance-criteria status

PROJECT_SPEC.md §8, Milestone 7: *Reference-image retrieval with provenance; geometric verification only if
M5 errors justify it; typed evidence pack; fusion ablation against text-only retrieval. Acceptance: AC-6;
AC-14 ablation.*

| Criterion | Status | Evidence |
|---|---|---|
| Reference-image retrieval with provenance | **Passed** | validated provenance per gallery record, photographer group and rank on every item, flags for stale or invalid references (§2) |
| Geometric verification only if justified | **Not added, justified** | 0 wrong identifications among 112 identified development images; Milestone 5 errors are near-OOD acceptances, not confusable-group confusions |
| Typed evidence pack | **Passed** | `EvidencePack` with decision, visual and text evidence, flags and `site_hint`; invariants enforced; additive API fields |
| AC-6 visual evidence Recall@5 ≥ 0.95 on in-distribution test images | **Met on development images; test split untouched** | 121/121 on `val` + `calib`; the frozen test split is scored once in Milestone 9 |
| AC-14 fusion ablation (not worse on any, better on at least one) | **Not yet measurable; proxies favour fusion** | AC-10..12 need Milestone 8 grounding metrics and human rating; on proxies `diverse` is not worse on any retrieval or abstention metric and better on diversity, duplicates and cross-landmark quoting (§5) |
| Preserve recognition thresholds and unknown behaviour | **Passed** | decisions identical across policies, 451/451; thresholds unchanged |
| Abstention preservation | **Passed** | 301/301 abstentions yield an empty pack |
| CLI and `/v1` contracts preserved | **Passed** | additive fields only; existing tests pass unchanged except the confidence sentence |
| Gate B | **OPEN, unchanged** | D-026, D-Q19 |
| Gate 2 independent evaluation | **Pending, unchanged** | D-Q23 |

Not done in this milestone: AC-14 measurement (Milestone 8/9), site-hint evaluation on real ambiguous images
(D-Q24), any change to recognition (D-Q20), any change to the image dataset or Gate B. Milestone 8 has not
been started.
