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
| `src/eye_of_ra/domain/` | Taxonomy, license table, manifest records and rules, split assignment, recognition (baseline abstention policy), `scoring.py` (score rules and the generalised recognition policy), `metrics.py` (AUROC, macro-F1, risk–coverage, group bootstrap, reliability), `agreement.py` (Cohen's κ), evidence pack, grounded answer and citation verifier, `corpus.py` (source specs, scopes, section-aware chunking, de-duplication), `text_normalization.py` (Unicode and Arabic normalisation, tokenizer, n-grams), `aliases.py`, `claims.py` (measurement and date conflicts), `queries.py` (question sanitation, support), `retrieval_metrics.py` (Recall@k, MRR, nDCG, paired bootstrap), `visual_evidence.py` (provenance, diversity and near-duplicate selection, fusion policy names), `fusion.py` (fusion rules, site hints, related-landmark annotation), slice spec, embeddings, ports (Protocols incl. `Recognizer`, `TextRetriever`, `DocumentFetcher`) |
| `src/eye_of_ra/application/` | Use cases: validate registry and manifest; collect slice, apply review, assign splits (frozen extension, holdout), normalize URLs, build corpus from the source catalogue (statuses, duplicates, conflicts, aliases) and gallery, embed splits, benchmark recognizers and abstention rules, calibrate (versioned policy), evaluate slice, retrieval (`retrieval_eval.py`) and fusion (`fusion_eval.py`: visual recall, evidence diversity, abstention preservation, text behaviour under the predicted identity), Gate B report, human-audit package; `pipeline.py` runs image → decision → evidence → answer |
| `src/eye_of_ra/adapters/` | Registry loader, JSONL manifest I/O, JSON Schema checker, Commons client, MediaWiki text (Wikipedia, Wikivoyage) and Wikidata clients with licenses from the wikis' rights declarations, corpus files (fail-closed reader), question-set loader, Pillow decoder and image store, timm encoders, NumPy gallery index, recognizers (nearest neighbour, prototype, top-k mean, linear probe), embedding cache, retrievers (`bm25.py` baseline; `retrievers.py`: normalised/scoped BM25, fallback alias expansion, char n-gram, hybrid RRF), contact sheets |
| `src/eye_of_ra/interfaces/` | `cli.py` (`eye-of-ra`, composition root), `cli_slice.py` (slice workflow), `cli_research.py` (embed, benchmark, gate-b, audit), `cli_text.py` (check-corpus, evaluate-retrieval), `cli_fusion.py` (evaluate-fusion), `api.py` (FastAPI v1), `composition.py` (wiring, paths, calibration loading, cached pipeline) |
| `src/eye_of_ra/config/settings.py` | Typed settings, secure defaults, `EYE_OF_RA_*` variables; binaries only under git-ignored `data/store`, `artifacts` or outside the repo |
| `data/` | `landmarks.json` registry, `manifest.schema.json`, data protocol, source inventory, `slice/` specs, `manifests/<slice>/` (manifest, review, split report), `corpus/` (`CORPUS_PROTOCOL.md`, `sources.json` catalogue, `eval/` question sets, `<slice>/` chunks, corpus card and aliases); `store/` holds images and is git-ignored |
| `artifacts/` | Git-ignored build outputs per slice: gallery index, calibration, contact sheets, logs |
| `reports/` | Milestone evidence: reviews, probes, gate reports, slice evaluation JSON |
| `tests/` | `unit/`, `integration/`, `architecture/`; `synthetic.py` and `fakes.py` build synthetic fixtures and fake ports |

## Commands

`uv sync` installs everything from the lock file. Each check runs as `uv run <tool>`; the full list is in [README.md](README.md). CI (`.github/workflows/ci.yml`) runs the same commands. The slice workflow (`collect-slice`, `contact-sheets`, `apply-review`, `assign-splits`, `normalize-urls`, `build-corpus`, `check-corpus`, `evaluate-retrieval`, `evaluate-fusion`, `build-gallery`, `calibrate`, `evaluate-slice`, `ask`, `serve`) is documented in README.md; collection and model downloads happen only when a milestone authorizes them. If `uv run` fails because `eye-of-ra.exe` is in use, call `.venv\Scripts\python.exe -m <tool>` directly. `EYE_OF_RA_RUN_MODEL_TESTS=1` enables the real-encoder and real-pipeline tests (cached weights and built slice artifacts required). The default slice specification is the current dataset version (`data/slice/slice-0.2.0.json`); its `holdout` split is reserved and is never scored.

## Milestone workflow

1. Read [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) and PROJECT_SPEC.md §8 for the current milestone and its acceptance check.
2. Preserve accepted decisions. Record new ones in DECISIONS.md with a status (Accepted, Provisional, Proposed) and resolve `D-Q` items explicitly.
3. Write the acceptance artifact under `reports/` from actual command output, then update IMPLEMENTATION_STATUS.md.
4. Stop. The next milestone starts only after approval.

## Conventions

- Identifiers: `reg_*`, `site_*`, `lm_*`, `cand_<16 hex>`, `img_<16 hex>`, `chk_<12 hex>` (text chunks), `slice-<semver>`. Issue codes: `REG-*` (registry), `MAN-*` (manifest), `ANS-*` (answer citations).
- Label review decisions live in `data/manifests/<slice>/review.json` (cumulative; `apply-review` may be re-run). The labeler field names who decided; agent-performed reviews are disclosed as such (D-022).
- Milestone numbering and gates follow D-014; data gates A and B follow DATASET_PROTOCOL.md §6.
- Reported numbers come only from runs in the current session, with the command that produced them.
