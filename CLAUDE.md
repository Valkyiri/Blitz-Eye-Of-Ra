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
| `src/eye_of_ra/domain/` | Taxonomy, license table, manifest records and rules, recognition and evidence types |
| `src/eye_of_ra/application/` | Use cases: validate registry, validate manifest |
| `src/eye_of_ra/adapters/` | Registry loader (pydantic), JSONL reader, JSON Schema checker |
| `src/eye_of_ra/interfaces/cli.py` | `eye-of-ra` command line and composition root |
| `src/eye_of_ra/config/settings.py` | Typed settings, secure defaults, `EYE_OF_RA_*` variables |
| `data/` | `landmarks.json` registry, `manifest.schema.json`, data protocol, source inventory |
| `reports/` | Milestone evidence: reviews, probes, gate reports |
| `tests/` | `unit/`, `integration/`, `architecture/`; `synthetic.py` builds fixtures |

## Commands

`uv sync` installs everything from the lock file. Each check runs as `uv run <tool>`; the full list is in [README.md](README.md). CI (`.github/workflows/ci.yml`) runs the same commands.

## Milestone workflow

1. Read [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) and PROJECT_SPEC.md §8 for the current milestone and its acceptance check.
2. Preserve accepted decisions. Record new ones in DECISIONS.md with a status (Accepted, Provisional, Proposed) and resolve `D-Q` items explicitly.
3. Write the acceptance artifact under `reports/` from actual command output, then update IMPLEMENTATION_STATUS.md.
4. Stop. The next milestone starts only after approval.

## Conventions

- Identifiers: `reg_*`, `site_*`, `lm_*`, `cand_<16 hex>`, `img_<16 hex>`. Issue codes: `REG-*` (registry), `MAN-*` (manifest).
- Milestone numbering and gates follow D-014; data gates A and B follow DATASET_PROTOCOL.md §6.
- Reported numbers come only from runs in the current session, with the command that produced them.
