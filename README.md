# Blitz: Eye of Ra

Egyptian tourism intelligence engine: identify the landmark in a tourist photograph, retrieve visual and textual evidence, and answer with citations or abstain. Independently developed; see [PROJECT_SPEC.md](PROJECT_SPEC.md) for scope, [ARCHITECTURE.md](ARCHITECTURE.md) for structure, [DECISIONS.md](DECISIONS.md) for the decision log and [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) for where the work stands.

**Current state:** Milestone 3 (engineering foundation). The package contains the domain model, the landmark registry loader and the two-stage manifest validator with a CLI. There is no recognition, retrieval or generation code yet, and no dataset has been collected.

## Setup

Requirements: Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). Everything installs into a project-local `.venv` from the lock file.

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
| Validate a manifest | `uv run eye-of-ra validate-manifest path/to/manifest.jsonl` |

All five checks must pass before a milestone acceptance artifact is written; CI runs the same commands.

## Repository layout

```
src/eye_of_ra/      installable package (domain, application, adapters, interfaces, config)
tests/              unit, integration and architecture tests; fixtures are synthetic and labelled
data/               landmark registry, manifest schema, data protocol and source inventory (no images)
reports/            milestone evidence (reviews, probes, gate reports)
.github/workflows/  CI
```

## Data and secrets policy

Images, model weights, caches and `.env` files never enter git (see `.gitignore`). Only manifests, schemas and reports are committed. Configuration comes from environment variables with safe defaults; `.env.example` lists them. No credentials are needed to run anything in this repository.
