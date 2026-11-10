# CLAUDE.md — Blitz: Eye of Ra

Working agreement for AI-assisted work in this repository. Specifications live in [PROJECT_SPEC.md](PROJECT_SPEC.md), [ARCHITECTURE.md](ARCHITECTURE.md), [DECISIONS.md](DECISIONS.md) and [data/DATASET_PROTOCOL.md](data/DATASET_PROTOCOL.md); this file does not repeat them.

## Boundaries

- Personal repository at `E:\Blitz Eye Of Ra`, remote `Valkyiri/Blitz-Eye-Of-Ra`. Verify both before editing. Never touch company repositories, data, credentials or company-connected tools; never request broad filesystem permissions.
- No commits, pushes, deployments, model or dataset downloads, bulk collection, or paid resources unless the user asks in the current turn. Every milestone ends with independent review.
- Never fabricate results. Report the commands run and their actual output, and say what was not verified.
- Only code, manifests, schemas and reports enter git. Images, weights, caches and `.env` never do (D-008).

## Engineering rules

- Layers: `domain` (standard library only) <- `application` <- `interfaces`; `adapters` implement I/O against `domain` and are wired only in `interfaces/cli.py`. import-linter and `tests/architecture` enforce this.
- Baseline first (D-016): no ports, abstractions or components without a second implementation, a test seam, or an ablation that justifies them.
- Fail closed: validators reject unknown licenses, inconsistent metadata and unreadable input. `license_class` is produced only by `domain/licensing.py`; nothing else may set it.
- mypy strict, ruff clean, every rule covered by a test. Test fixtures are synthetic and say so.
- The five checks (ruff, mypy, lint-imports, pytest with coverage, pip-audit) must be green before any acceptance artifact is written.

## Repository map

| Path | Purpose |
|---|---|
| `src/eye_of_ra/domain/` | Taxonomy, license table, manifest records and rules, split assignment, recognition (baseline abstention policy), `scoring.py` (score rules and the generalised recognition policy), `metrics.py` (AUROC, macro-F1, risk–coverage, group bootstrap, reliability), `agreement.py` (Cohen's κ), evidence pack, grounded answer and citation verifier, `corpus.py` (source specs, scopes, section-aware chunking, de-duplication), `text_normalization.py` (Unicode and Arabic normalisation, tokenizer, n-grams), `aliases.py`, `claims.py` (measurement and date conflicts), `queries.py` (question sanitation, support), `retrieval_metrics.py` (Recall@k, MRR, nDCG, paired bootstrap), `visual_evidence.py` (provenance, diversity and near-duplicate selection, fusion policy names), `fusion.py` (fusion rules, site hints, related-landmark annotation), `safety.py` (untrusted-text rules), `question_analysis.py` (question profile, conditions of time, statement kinds), `source_statements.py` (sentences with listing and date context, source classes), `statement_scope.py` (monument versus site), `corroboration.py` (agreement, disagreement and independence between sources), `answer_generation.py` (evidence-constrained generator, notices), `grounding.py` (claim verifier: six results per claim), `answer_cases.py` (answer evaluation cases and scoring), slice spec, embeddings, ports (Protocols incl. `Recognizer`, `TextRetriever`, `DocumentFetcher`) |
| `src/eye_of_ra/application/` | Use cases: validate registry and manifest; collect slice, apply review, assign splits (frozen extension, holdout), normalize URLs, build corpus from the source catalogue (statuses, duplicates, conflicts, aliases) and gallery, embed splits, benchmark recognizers and abstention rules, calibrate (versioned policy), evaluate slice, retrieval (`retrieval_eval.py`) and fusion (`fusion_eval.py`: visual recall, evidence diversity, abstention preservation, text behaviour under the predicted identity), Gate B report, human-audit package, answer evaluation (`answer_eval.py`: question, injection and image suites), human answer audit (`answer_audit.py`: blind package, fail-closed scoring); `pipeline.py` runs image → decision → evidence → answer |
| `src/eye_of_ra/adapters/` | Registry loader, JSONL manifest I/O, JSON Schema checker, Commons client, MediaWiki text (Wikipedia, Wikivoyage) and Wikidata clients with licenses from the wikis' rights declarations, corpus files (fail-closed reader), question-set and answer-set loaders, Pillow decoder and image store, timm encoders, NumPy gallery index, recognizers (nearest neighbour, prototype, top-k mean, linear probe), embedding cache, retrievers (`bm25.py` baseline; `retrievers.py`: normalised/scoped BM25, fallback alias expansion, char n-gram, hybrid RRF), contact sheets, `source_snapshot.py` (base commit and source fingerprint of a run), `evaluation_inputs.py` (fingerprint of the data an evaluation reads: repository inputs, build artifacts, models by identifier) |
| `src/eye_of_ra/interfaces/` | `cli.py` (`eye-of-ra`, composition root), `cli_slice.py` (slice workflow), `cli_research.py` (embed, benchmark, gate-b, audit), `cli_text.py` (check-corpus, evaluate-retrieval), `cli_fusion.py` (evaluate-fusion), `cli_answers.py` (evaluate-answers), `cli_provenance.py` (source-snapshot for the code, evaluation-inputs for the data), `cli_answer_audit.py` (answer-audit-package, answer-audit-bundle, answer-audit-score), `api.py` (FastAPI v1), `composition.py` (wiring, paths, calibration loading, cached pipeline) |
| `src/eye_of_ra/config/settings.py` | Typed settings, secure defaults, `EYE_OF_RA_*` variables; binaries only under git-ignored `data/store`, `artifacts` or outside the repo |
| `data/` | `landmarks.json` registry, `manifest.schema.json`, data protocol, source inventory, `slice/` specs, `manifests/<slice>/` (manifest, review, split report), `corpus/` (`CORPUS_PROTOCOL.md`, `sources.json` catalogue, `eval/` question sets, `<slice>/` chunks, corpus card and aliases); `store/` holds images and is git-ignored |
| `artifacts/` | Git-ignored build outputs per slice: gallery index, calibration, contact sheets, logs |
| `reports/` | Milestone evidence: reviews, probes, gate reports, slice evaluation JSON |
| `tests/` | `unit/`, `integration/`, `architecture/`; `synthetic.py` and `fakes.py` build synthetic fixtures and fake ports |

## Commands

`uv sync` installs everything from the lock file. Each check runs as `uv run <tool>`; the full list is in [README.md](README.md). CI (`.github/workflows/ci.yml`) runs the same commands. The slice workflow (`collect-slice`, `contact-sheets`, `apply-review`, `assign-splits`, `normalize-urls`, `build-corpus`, `check-corpus`, `evaluate-retrieval`, `evaluate-fusion`, `evaluate-answers`, `answer-audit-package`, `answer-audit-score`, `build-gallery`, `calibrate`, `evaluate-slice`, `ask`, `serve`) is documented in README.md; collection and model downloads happen only when a milestone authorizes them. If `uv run` fails because `eye-of-ra.exe` is in use, call `.venv\Scripts\python.exe -m <tool>` directly. `EYE_OF_RA_RUN_MODEL_TESTS=1` enables the real-encoder and real-pipeline tests (cached weights and built slice artifacts required). The default slice specification is the current dataset version (`data/slice/slice-0.2.0.json`); its `holdout` split is reserved and is never scored.

## Milestone workflow

1. Read [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) and PROJECT_SPEC.md §8 for the current milestone and its acceptance check.
2. Preserve accepted decisions. Record new ones in DECISIONS.md with a status (Accepted, Provisional, Proposed) and resolve `D-Q` items explicitly.
3. Write the acceptance artifact under `reports/` from actual command output, then update IMPLEMENTATION_STATUS.md.
4. Stop. The next milestone starts only after approval.
5. Human validation is delegated and happens after Milestone 12 (D-032). Keep its criteria DELEGATED / PENDING, never generate or prefill a human judgement, never report such a criterion as passed or claim research or release acceptance for it, and do not wait for it. Carry the register in IMPLEMENTATION_STATUS.md §8 forward in every milestone, and run `eye-of-ra answer-audit-package --check` whenever the answer layer changes (regenerate the package if it is stale; never overwrite one that holds annotations).

## Conventions

- Identifiers: `reg_*`, `site_*`, `lm_*`, `cand_<16 hex>`, `img_<16 hex>`, `chk_<12 hex>` (text chunks), `slice-<semver>`. Issue codes: `REG-*` (registry), `MAN-*` (manifest), `ANS-*` (answer citations and claim verification; each code belongs to one of the six checks in `grounding.DIMENSION_OF`).
- A claim is never "verified" by one flag: report the six results separately, and never present a rule check or the agent's own reading as a human audit (states: prepared, started, completed, agreement measured).
- Label review decisions live in `data/manifests/<slice>/review.json` (cumulative; `apply-review` may be re-run). The labeler field names who decided; agent-performed reviews are disclosed as such (D-022).
- Milestone numbering and gates follow D-014; data gates A and B follow DATASET_PROTOCOL.md §6.
- Reported numbers come only from runs in the current session, with the command that produced them.
- A report made from an uncommitted tree records the base commit as `base_commit`, never as the code that ran, together with the source snapshot (`adapters/source_snapshot.py`, `eye-of-ra source-snapshot`) and, as a separate record, the evaluation inputs (`eye-of-ra evaluation-inputs`). The two fingerprints are never merged or presented as one another, and model weights are identified by their recorded checksum, not hashed again. Run `source-snapshot --check` on the commit that finally holds the work.
- `key.json` of an audit package is never supplied to an annotator before that annotator has finished; hand out bundles (`eye-of-ra answer-audit-bundle`), not the repository.
- Evaluation files under `reports/` are historical evidence: never overwrite one. A re-run after a change is written to a new versioned file (`…_v2.json`), and the gold of an evaluation set is not edited to fit an implementation.
