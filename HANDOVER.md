# Blitz: Eye of Ra — Handover

For the engineer who takes this repository over. It explains the system and where each truth lives, and
links to the authoritative files instead of repeating them. Operating it: [RUNBOOK.md](RUNBOOK.md). Evidence of
the handover milestone: [reports/milestone_12_reproducibility_handover.md](reports/milestone_12_reproducibility_handover.md).
Machine-readable record: [reports/milestone_12_release_manifest.json](reports/milestone_12_release_manifest.json).

**Status at handover (2026-11-14), unchanged by engineering:** Gate 3 NOT PASSED · AC-1 partly met · AC-4 not
met · AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING · Gate B OPEN · Gate 2's independent evaluation OPEN
· AC-15 PENDING (D-Q35) · AC-16 NOT MET (D-Q31) · AC-18 NOT MET · NFR-3 NOT MET · container BLOCKED / NOT
VERIFIED · upstream model provenance NOT VERIFIED (D-Q36) · Gate 4 NOT PASSED. This is a research
demonstration, not a product: nothing here is production-ready or approved for a network.

## 1. Purpose

Identify which of a set of Egyptian landmarks a tourist photograph shows, or say that it is unknown, then
answer questions about it only from cited, licensed sources, and abstain when the evidence does not support an
answer. Scope, requirements and acceptance criteria: [PROJECT_SPEC.md](PROJECT_SPEC.md). The current dataset
version covers four landmarks (Great Sphinx, Hatshepsut Temple, Abu Simbel Great Temple, Qaitbay Citadel); the
registry describes 37.

## 2. System architecture

Layers `domain` (standard library only) ← `application` ← `interfaces`, with `adapters` implementing I/O;
import-linter and `tests/architecture` enforce them. The pipeline: image → decoder → encoder → nearest
neighbour over the gallery → abstention rule → visual evidence → text retrieval → evidence fusion → grounded
answer with citations → claim checks. Details: [ARCHITECTURE.md](ARCHITECTURE.md); decisions and their status:
[DECISIONS.md](DECISIONS.md); where each milestone stands: [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md);
module map: [CLAUDE.md](CLAUDE.md).

## 3. Model card: the vision model and inference

| | |
|---|---|
| Model | DINOv2 ViT-S/14 (`timm/vit_small_patch14_dinov2.lvd142m`), frozen, no fine-tuning; 384-dimensional L2-normalised CLS embeddings at 224 × 224 |
| Weights | `model.safetensors` of Hugging Face commit `4610ca143709d58a633b6397a74412c2c3842454` (pinned: `encoder_revision`), 88,240,510 bytes, SHA-256 `04d27f34…ee20081` recorded with the gallery; the service refuses other bytes. Upstream origin of these bytes **not verified** (D-Q36) |
| License | Apache-2.0, as recorded when the model was chosen (D-023; ARCHITECTURE.md §8); not re-read from the Hub in this milestone |
| Recognizer | Nearest neighbour over 232 gallery photographs; rule `similarity_and_margin` with threshold 0.6860 and minimum margin 0.1112, fitted on the calibration split at a 5 % false-rejection target (D-006). The confidence shown is a rescaled score, not a probability (expected calibration error 0.41) |
| Input | JPEG, PNG or WebP, decided from the bytes; at most 20 MiB and 24 megapixels; reduced to 3072 px if larger; the encoder resizes to 224 px and takes the centre crop |
| Measured once on the frozen test split (Gate 3, [report](reports/milestone_09_research_validation.md)) | Recognizer top-1 0.989; as deployed (rejections count as errors) 0.824 — AC-1 partly met. Known images falsely rejected 0.176, near lookalikes falsely accepted 0.25 — AC-4 not met. Far-OOD false acceptance 0.0, near-OOD AUROC 0.91, far-OOD AUROC 0.9997 |
| Intended use | Research demonstration on one machine, with photographs of the supported landmarks or the user's own |
| Not for | Any landmark outside the gallery (it should say unknown, and does not always: AC-4), navigation or safety decisions, people (no face processing), deployment to a network |
| Known limits | Four landmarks; lookalike monuments (other pyramids and temples) are accepted too often; labels were made by an AI agent and are not yet audited by a person (Gate B); CPU-only latency measured on one machine |

## 4. Data card: the landmark dataset and provenance

| | |
|---|---|
| Version | Dataset 0.2.0, slice `slice-0.2.0`, splits `splits-slice-0.2.0-seed20261109`; manifest SHA-256 `cffe0e4c…` ([data/manifests/slice-0.2.0](data/manifests/slice-0.2.0)) |
| Source | Wikimedia Commons, under the sourcing and labelling rules of [data/DATASET_PROTOCOL.md](data/DATASET_PROTOCOL.md); every image records author, license, attribution and source URL |
| Licenses | 1,224 split images: 698 reciprocal (CC BY-SA, attribution and share-alike), 349 permissive (CC BY), 177 public domain (CC0, PDM); non-commercial and no-derivatives material is excluded (NFR-11) |
| Splits | gallery 232 · calib 388 · val 63 · **test 400 (read once, at Gate 3; consumed)** · **holdout 141 (reserved; never read)** · 2,293 candidates unassigned. Source-grouped, so one photographer's images stay in one split |
| Distractors | Near-OOD (other pyramids, temples, lookalikes) and far-OOD (forests, food, animals) for unknown detection |
| Labels | All by an AI agent from contact sheets (D-022), disclosed in each record; the independent label audit is prepared and **not started** (Gate B, D-Q19) |
| Images | Not in git (D-008); `data/store`, verified by each record's SHA-256 |
| Text corpus | 205 chunks from Wikipedia, Wikivoyage and Wikidata at pinned revisions, with licenses read from the wikis ([data/corpus/CORPUS_PROTOCOL.md](data/corpus/CORPUS_PROTOCOL.md)); development question set only (Gate 2's independent set not started, D-Q23) |

## 5. Abstention and unknown handling

The decision is `identified` only if the best similarity reaches the threshold and leads the next landmark by
the margin; otherwise `unknown` with its reason, and no answer about any landmark is given. The thresholds are
those of the Gate 3 preregistration ([reports/milestone_09_preregistration.json](reports/milestone_09_preregistration.json));
a clean clone rebuilds them exactly (report §4). Near-lookalike rejection is the system's main weakness (AC-4).

## 6. Retrieval and citation grounding

A hybrid lexical retriever (normalised BM25 and character n-grams, reciprocal-rank fusion) over the corpus of
the identified landmark; the answer quotes source statements verbatim, every sentence carries a citation, and
each claim gets six separate rule checks (`domain/grounding.py`). A rule check does not establish that a
statement is true; no answer has been reviewed by a person (AC-10 to AC-12 DELEGATED / PENDING).

## 7. API and web demonstration

`eye-of-ra serve` serves the v1 API (contract [contracts/openapi-v1.json](contracts/openapi-v1.json),
version 1.1.0, nine paths) and one page at `/`. The contract is generated from the code (`eye-of-ra openapi`)
and a test fails on drift. Routes and errors: [README.md](README.md#demonstration).

**Languages (tourism product T1, after this handover was written).** The page is available in English, French, Spanish and Arabic (right to left); its words come from `interfaces/static/locales/`, and French, Spanish and Arabic texts are unreviewed drafts. See LOCALIZATION.md, PRODUCT_SPEC.md and PRODUCT_STATUS.md.

**Questions in other languages (tourism product T2, after this handover was written).** Contract 1.2.0 adds an optional `locale` to `POST /v1/ask` and a `question` object to its answer (additions only). A French, Spanish or Arabic question of a closed list of types is answered with the same cited English evidence as in English; any other question is not answered. D-041 is accepted with restrictions, for local development only. See LOCALIZATION.md §1.7 and reports/product_t2_multilingual_qa.md.

## 8. Security architecture

Loopback-only serving, a `Host` guard and same-origin uploads; admission of uploads before their body is read
(two processing, four waiting); image limits before decoding; privacy-safe JSON logs and metrics; checksummed
weights from a pinned commit; content security policy on every response. None of this is authentication, and
the limits are global, not per client: AC-18 is not met (report §7, D-038, D-Q34).

## 9. Model and data artifact requirements

The repository does not contain the images, the weights, the gallery index, the calibration or the embedding
cache. RUNBOOK.md §4 lists each one, where it goes, how to obtain it and how to verify it. The images and the
embedding cache can only be copied: no command rebuilds the store of a frozen dataset version, and rebuilding
the cache would read the frozen test split and the holdout.

## 10. Reproduction

RUNBOOK.md §2 to §4. Milestone 12 rebuilt the environment from a GitHub clone, offline from the lock file, ran
every check and the suite, rebuilt the gallery index byte for byte and the calibration to the same thresholds,
regenerated the answer-audit package to the same content, passed the real-model tests and reproduced a
validation-split rehearsal (report §4). The Milestone 9 test-split report itself was **not** reproduced: that
would be a second read of the test split (AC-16, D-Q31).

## 11. Tests

`uv run pytest`: unit, integration and architecture tests on synthetic fixtures (`tests/synthetic.py`,
`tests/fakes.py`, `tests/api_world.py`); coverage at least 80 % (AC-17). `EYE_OF_RA_RUN_MODEL_TESTS=1` adds the
real-model tests (calibration and validation photographs only). `tests/js/page_harness.js` runs the page script
under Node.js. Probes for memory and load: `tests/burst_probe.py`, `tests/service_load.py`.

## 12. CI

[.github/workflows/ci.yml](.github/workflows/ci.yml) on every push to `main`: install from the lock file, ruff,
format, mypy, import contracts, report figures, tests with coverage, contract check, pip-audit, registry. The
real-model tests do not run in CI (no model or images there). Last verified: run #14 on `d8804ea`, success
(932 passed, 11 skipped, coverage 90.01 %). A green run is an engineering check, not a research approval.

## 13. Report generation

The Gate 3 report's tables and figures are generated from the immutable result (`eye-of-ra gate3-report
--update | --check | --check-manifest`). Provenance records keep code and data apart: `source-snapshot`
(code), `evaluation-inputs` (data), `release-manifest` (the handover record). Files under `reports/` are
historical evidence and are never overwritten; a re-run goes to a new versioned file.

## 14. Research gates and unresolved audits

The register of what remains, with the evidence, reviewer, procedure and blocker of each: report §10.
In short: three human validations prepared and not started (labels, independent questions, answers; D-032),
Gate B, Gate 2's independent evaluation, Gate 3 and Gate 4 open.

## 15. Deployment limitations

No deployment exists or is approved. Remote serving needs D-Q34 (authentication and per-client limits) and
D-Q7 (target). The container definition ([Dockerfile](Dockerfile)) is a reproduction environment for the tests,
authored and statically checked but not built (D-Q37). AC-15 has no reference hardware (D-Q35).

How each replaceable part maps to a target (ARCHITECTURE.md §9). No target is chosen (D-Q7), so every
"target" cell is open:

| Part | Now | Port or seam | Target |
|---|---|---|---|
| Image store | Local files under `data/store` | `ImageSink` port (`adapters/image_store.py`) | Open (D-Q7) |
| Reference index | NumPy exact search in memory | `GalleryIndex` port | Open; approximate search only if the gallery grows (D-023) |
| Text retrieval | Lexical, in memory, from the corpus files | `TextRetriever` port | Open (D-Q3, D-Q22) |
| Answer generation | Extractive, rule-based, no model | the answer policy | Open (D-Q3) |
| Encoder and recognizer | timm on CPU, weights in the local model cache; nearest neighbour | `ImageEncoder` and `Recognizer` ports | Open (D-Q37 for a container) |
| Serving | uvicorn on the loopback interface | `interfaces/api.py` | Blocked until D-Q34 and D-Q7 |

## 16. Ownership and handover considerations

The repository is personal and independent (CLAUDE.md, "Boundaries"). Owner decisions are recorded in
DECISIONS.md and are never taken by an engineer or an agent on the owner's behalf. The human validations go
to an independent person who has not seen the answer keys (`key.json` is never handed out before they finish;
`eye-of-ra answer-audit-bundle`). Labels and reviews made by an agent are disclosed as such (D-022).

## 17. Known technical debt

- Working-tree line endings: a few files on the development machine carry CRLF where git stores LF; the
  fingerprint checks now name such a difference (D-039), but the historical records were taken from that tree.
- `serve` and `ask` refuse weights whose checksum differs from the gallery record; `build-gallery` records
  whatever weights it loaded, and `calibrate` and `evaluate-slice` do not check them (they load the pinned
  commit, but bytes that differ upstream would pass unnoticed).
- `huggingface_hub` is imported directly but declared only through `timm` (the lock file pins it).
- No command rebuilds the image store of a frozen dataset version; images are copied, and
  `release-manifest` verifies their checksums.
- The log is synchronous (blocks if standard error is not read); metrics reset with the process.
- D-Q33 (threshold ties between batch and single-image encoding at two calibration images) is open.
- The embedding cache cannot be rebuilt under the test-access protocol; a new dataset version is needed for a
  fresh evaluation.
- Linux timings and the container are unverified; on Linux the lock installs CUDA PyTorch.

## 18. Next required approvals

In order of what they unblock (decision register: report §11):
1. Git closeout of Milestone 12 and a release tag (the owner).
2. The three human validations, to an independent reviewer (D-032, D-Q19, D-Q23, D-Q25).
3. D-Q31: whether and how the Milestone 9 report is reproduced (AC-16).
4. D-Q35: the reference hardware for AC-15.
5. D-Q36: network access for one metadata request to verify the weights upstream.
6. D-Q37: base images, the package index and a download for the container.
7. D-Q34 and D-Q7: authentication, per-client limits and a target, before anything leaves this machine.
8. The open research decisions: D-Q4 (reading of AC-1 and AC-4), D-Q14 and D-Q20 (lookalikes, splits),
   D-Q30 (AC-14 comparison).
