# Blitz: Eye of Ra

Egyptian tourism intelligence engine: identify the landmark in a tourist photograph, retrieve visual and textual evidence, and answer with citations or abstain. Independently developed; see [PROJECT_SPEC.md](PROJECT_SPEC.md) for scope, [ARCHITECTURE.md](ARCHITECTURE.md) for structure, [DECISIONS.md](DECISIONS.md) for the decision log and [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) for where the work stands.

**Current state:** Milestone 4 (thin end-to-end vertical slice). Four landmarks (Great Sphinx, Mortuary Temple of Hatshepsut, Great Temple of Abu Simbel, Citadel of Qaitbay) run through the whole pipeline on a small real dataset collected from Wikimedia Commons under [data/DATASET_PROTOCOL.md](data/DATASET_PROTOCOL.md): image → frozen DINOv2 embedding → gallery nearest neighbour with abstention → visual and text evidence with provenance → template answer with citations, exposed as a CLI and a versioned HTTP API. Numbers in [reports/milestone_04_vertical_slice.md](reports/milestone_04_vertical_slice.md) are the baseline to beat, not benchmarks.

## Setup

Requirements: Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). Everything installs into a project-local `.venv` from the lock file (CPU PyTorch included; no GPU needed).

```bash
uv sync
```

Without uv (unpinned, for reference only): `python -m venv .venv`, activate it, then `pip install -e . --group dev`.

## Everyday commands

| Purpose | Command |
|---|---|
| Lint and format check | `uv run ruff check . && uv run ruff format --check .` |
| Type check | `uv run mypy` |
| Architecture boundaries | `uv run lint-imports` |
| Tests with coverage | `uv run pytest --cov --cov-report=term-missing` |
| Dependency vulnerability audit | `uv run pip-audit` |
| Validate the landmark registry | `uv run eye-of-ra validate-registry` |
| Validate a manifest | `uv run eye-of-ra validate-manifest data/manifests/slice-0.1.0/manifest.jsonl` |

All five checks must pass before a milestone acceptance artifact is written; CI runs the same commands. The real-encoder smoke test runs only with `EYE_OF_RA_RUN_MODEL_TESTS=1` (it needs the cached weights).

## Slice workflow

Every command takes `--spec` (default `data/slice/slice-0.1.0.json`); paths derive from the slice id. Steps 1–3 talk to Wikimedia and are run only when a milestone authorizes collection; the rest work offline once the data exists. Images live in the git-ignored `data/store/`, build outputs in `artifacts/`.

| Step | Command | Output |
|---|---|---|
| 1. Collect candidates and admit downloads (`--append` tops up to the spec targets without re-fetching) | `uv run eye-of-ra collect-slice [--append]` | `data/manifests/<slice>/manifest.jsonl` + `MANIFEST_SHA256`, images in `data/store/` |
| 2. Render contact sheets of unreviewed records | `uv run eye-of-ra contact-sheets` | `artifacts/<slice>/contact_sheets/sheet_NN.jpg`, `sheet_index.json` |
| 3. Apply label review decisions (cumulative `review.json`) | `uv run eye-of-ra apply-review [--review file]` | reviewed manifest |
| 4. Deduplicate and assign source-grouped splits, then validate | `uv run eye-of-ra assign-splits` | manifest with splits, `split_report.json` |
| 4b. Repair URL fields of an existing manifest as RFC 3986 URIs (idempotent; nothing else changes), then validate | `uv run eye-of-ra normalize-urls` | manifest + `MANIFEST_SHA256` |
| 5. Fetch and chunk the Wikipedia articles | `uv run eye-of-ra build-corpus` | `data/corpus/<slice>/chunks.jsonl`, `corpus.json` |
| 6. Embed the gallery split (downloads the pinned DINOv2 weights on first run) | `uv run eye-of-ra build-gallery` | `artifacts/<slice>/gallery/` (vectors, metadata, build record with weight SHA-256) |
| 7. Fit the abstention thresholds on the calib split | `uv run eye-of-ra calibrate` | `artifacts/<slice>/calibration.json` |
| 8. Evaluate the frozen test split | `uv run eye-of-ra evaluate-slice [--out file]` | evaluation JSON (accuracy, abstention, near/far-OOD false accepts, ambiguous handling) |
| 9. Ask about one image | `uv run eye-of-ra ask photo.jpg [--question "..."] [--json]` | decision, evidence ids, cited answer or abstention |
| 10. Serve the API | `uv run eye-of-ra serve [--host 127.0.0.1] [--port 8000]` | `GET /v1/health`, `GET /v1/version`, `POST /v1/identify`, `POST /v1/ask` (multipart `image`, optional `question`) |

Uploaded images are decoded in memory, size- and pixel-bounded, never written to disk and never logged.

## Repository layout

```
src/eye_of_ra/      installable package (domain, application, adapters, interfaces, config)
tests/              unit, integration and architecture tests; fixtures are synthetic and labelled
data/               registry, manifest schema, protocol, slice specs, manifests, text corpus (images only in the git-ignored store/)
artifacts/          git-ignored build outputs: gallery index, calibration, contact sheets, logs
reports/            milestone evidence (reviews, probes, gate reports, slice evaluation)
.github/workflows/  CI
```

## Data and secrets policy

Images, model weights, caches and `.env` files never enter git (see `.gitignore`); `data/store/` and `artifacts/` are the only in-repository binary locations and are ignored. Only manifests, schemas, corpus text, reports and code are committed. Collected images are re-encoded without EXIF; every admitted record carries its source URL, license, attribution text and obligations. Configuration comes from environment variables with safe defaults; `.env.example` lists them. No credentials are needed to run anything in this repository.
