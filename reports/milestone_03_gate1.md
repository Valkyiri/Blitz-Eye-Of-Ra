# Milestone 3 — Engineering Foundation: Gate 1 Report

**Date:** 2026-11-09 · **Status:** all local checks green after the final correction in §8; CI workflow added but not yet executed (nothing pushed); **awaiting independent review** · **Acceptance check (PROJECT_SPEC.md §8):** CI green; boundary tests pass; AC-17 coverage.

## 1. What was built

An installable package `eye-of-ra` (`src/eye_of_ra`, version 0.3.0.dev0) with:

- **Domain** (standard library only): taxonomy (`Region`, `Site`, `Landmark`, `ConfusableGroup`, `LandmarkRegistry` with 13 invariant codes `REG-*`), license table (`LicenseTable`, DATASET_PROTOCOL.md §2.1, versioned `2026-11-09.1`, exact-match allowlist), manifest records with candidate/admitted stages and id derivation, registry-aware manifest rules (20 codes `MAN-*`), recognition decisions (`Hypothesis`, `Identified`, `Unknown`), image evidence.
- **Application**: `validate_registry`, `validate_manifest` (two layers: schema callable, then domain rules; fails closed; reports counts and issues).
- **Adapters**: pydantic registry loader (unknown fields forbidden), JSON Lines reader, JSON Schema 2020-12 checker.
- **Interfaces**: `eye-of-ra validate-registry` and `eye-of-ra validate-manifest` (exit 0 valid, 1 findings, 2 input error; `--json`, `--report`).
- **Config**: `Settings` with secure defaults (no persistence of user images, EXIF stripped, size limits, image store must be outside the repository, unknown `EYE_OF_RA_*` variables rejected).
- Tooling: `pyproject.toml`, `uv.lock`, ruff, mypy strict, import-linter, pytest-cov (fail-under 80), pip-audit, GitHub Actions workflow, `.gitignore`, `.gitattributes`, `.env.example`, `README.md`, `CLAUDE.md`.

No recognition, retrieval or generation code exists; no dataset was collected; no model or image was downloaded.

## 2. Environment

| Item | Value (observed) |
|---|---|
| Python | 3.13.9 (system interpreter discovered by uv) |
| uv | 0.12.3; project venv `.venv`, lock file `uv.lock` |
| Runtime deps | pydantic 2.14.3, pydantic-settings 2.16.2, jsonschema 4.26.0 |
| Dev deps | pytest 9.2.0, pytest-cov 7.1.0, ruff 0.17.4, mypy 2.4.1, import-linter (installed via lock), pip-audit 2.10.1, types-jsonschema 4.26.0.20261006 |

## 3. Commands executed and outcomes

All commands were run from the repository root in this session; outputs are quoted from the final run after the last code change.

| Command | Outcome |
|---|---|
| `uv sync --python 3.13` | Environment created, lock written, package installed editable |
| `uv run ruff check .` | `All checks passed!` (rule set: E, F, W, I, UP, B, S, N, ANN, RUF, PL, SIM, C4, T20, PTH, ERA, RET) |
| `uv run ruff format --check .` | `46 files already formatted` |
| `uv run mypy` (strict, pydantic plugin, src + tests) | `Success: no issues found in 37 source files` |
| `uv run lint-imports` | `Contracts: 4 kept, 0 broken` (layers; domain stdlib-only; application free of adapters/interfaces/config; adapters free of application/interfaces/config) |
| `uv run pytest --cov --cov-report=term-missing` | `154 passed in 1.38s`; `Total coverage: 99.37%` |
| `uv run pip-audit` | `No known vulnerabilities found` (local package `eye-of-ra` skipped: not on PyPI) |
| `uv run eye-of-ra validate-registry` | `registry 0.2.0-provisional … 37 landmarks (28 targets, 9 reserve) … RESULT: OK` |
| Clean-setup check (repeated after §8): fresh copy of the tree without `.venv`, then `uv sync --locked --python 3.13`, `uv run pytest -q`, `uv run eye-of-ra validate-registry`, `uv run eye-of-ra --version` | Install from lock succeeded; `154 passed`; `RESULT: OK`; `eye-of-ra 0.3.0.dev0` |

Earlier runs in the session had real failures that were fixed: 39 ruff findings (17 `str, Enum` → `StrEnum` rewrites, long lines), 2 test failures (a wrong expectation about cascading registry codes; pydantic-settings silently ignoring unknown prefixed variables, now guarded explicitly).

## 4. Tests and coverage

154 tests: unit 128 (licensing 56, manifest rules 24, taxonomy 14, records 13, recognition/evidence 9, settings 6, manifest use case 6), integration 21 (CLI 12, registry file 6, schema examples 3), architecture 5. All fixtures are synthetic (`tests/synthetic.py`), built with the production license table and id derivation so they cannot drift from the rules.

Negative and boundary cases covered: NC/ND/GFDL-only/unknown licenses, hand-set license classes, missing obligations, reserve or unknown landmarks as labels, site/region mismatches, unknown ambiguous sites, unregistered near-OOD categories, admitted records without or disagreeing with their candidate, excluded candidates admitted, duplicate candidate/image/sha256, group and session split leakage, mixed dataset versions (warning), malformed JSON lines, invalid registry files (unknown field, bad enum, broken arithmetic), invalid or missing schema files, probable labels in the gallery, tier boundaries at 149/150/399/400, confidence and similarity bounds.

Coverage by module (branch coverage on): every module 100% (including `domain/licensing.py`) except `domain/manifest_rules.py` 98.1% (1 statement, 2 partial branches), `domain/records.py` 98.8% (1 statement), `adapters/manifest_io.py` 92.6% (1 statement). Domain plus application layers: 99.7% statements. AC-17 (≥ 80% on domain + application) is met with margin. The uncovered statements are defensive branches (a type guard in `_optional_enum`, one error-path append in the JSONL reader, one ambiguous-record branch); they are disclosed, not excluded.

## 5. Architectural decisions and deviations (recorded as D-021)

- `uv` with a committed `uv.lock` replaces the "uv or Poetry" candidate; `pyproject.toml` follows PEP 621 with a PEP 735 `dev` dependency group; setuptools is the build backend.
- `argparse` instead of Typer: two subcommands do not justify a dependency.
- pydantic is confined to adapters and config; the domain stays standard-library only, enforced by import-linter and an AST test.
- No ports (Protocol classes) were introduced (D-016): the manifest use case receives already-read lines and a schema-check callable, which is the only seam needed for tests.
- Validation is two-layer and fails closed: JSON Schema first, then registry-aware rules; `license_class` is derived only by the license table and any hand-set value is rejected.
- Settings reject unknown `EYE_OF_RA_*` variables explicitly because pydantic-settings ignores them by default.
- Package license metadata is the placeholder `LicenseRef-Proprietary`; the repository's code license is an open decision (D-Q18).
- CI runs on a single Linux runner to keep usage minimal; the developer machine is Windows, so the two platforms together give cross-platform coverage once CI has run.

## 6. Known gaps and what was not verified

- **CI has not run.** The workflow exists but nothing was pushed; "CI green" cannot be claimed until the first push.
- The registry-aware check "sha256 must match the stored file" is not implemented: there is no image store yet. It belongs with the collection tooling in Milestone 4, together with perceptual-hash near-duplicate detection.
- The examples embedded in `data/manifest.schema.json` carry illustrative ids that do not derive from their source fields; they are schema-layer examples only and are tested as such. The semantic layer is tested with derived ids from `tests/synthetic.py`.
- Verified on Windows only (Python 3.13.9). The `uv sync` fallback without uv documented in README is untested.
- No real manifest exists; every manifest test uses synthetic records.

## 7. Gate 1 decision

Local evidence satisfies the Milestone 3 acceptance check except for the literal "CI green", which requires a push: boundary tests pass (import-linter 4/4, architecture tests 5/5), coverage exceeds AC-17, all lint, type, audit and test checks pass, and a clean install from the documented commands reproduces the results. **Gate 1: passes on local evidence; remote CI confirmation outstanding; awaiting independent review.** Milestone 4 has not started.

## 8. Final correction after independent review (2026-11-09)

**Defect reproduced by the reviewer.** The first license table matched substrings (`re.search` for "public domain", "cc0", "cc by …"), so it failed open: `Not public domain`, `Copyrighted, not public domain` and `Not CC0; all rights reserved` were classified `public_domain`, and `CC BY 4.0 - restrictions apply` was classified `permissive`.

**Fix** (`src/eye_of_ra/domain/licensing.py`, table version `2026-11-09.1`): recognition is now an exact, normalised match against an allowlist of documented Commons `LicenseShortName` terms and SPDX spellings; Creative Commons terms use one anchored pattern (`cc by[-nc][-nd][-sa] <version>[ <jurisdiction>]`, versions 1.0/2.0/2.5/3.0/4.0, no repeated modifiers). Multi-part strings are split only on the documented separators (`/ , ; & |`, `or`, `and`) and every part must be recognised, or the whole string is `unknown`; any NC/ND part excludes the whole string; otherwise the most permissive admissible part wins, so documented dual licensing (`GFDL / CC BY-SA 3.0`, `CC BY-SA 3.0 or CC BY 2.5`) still resolves. No other module changed. DATASET_PROTOCOL.md §2.1 was updated to describe the exact-match rows.

**Regression tests added (27 new, 154 total).** All four reviewer strings plus eight further negated, qualified or contradictory forms assert `unknown`; valid CC BY, CC BY-SA, CC0 and public-domain variants assert their exact class, SPDX id and obligations; dual-license cases cover recognised parts, an NC part and an unrecognised part; repeated modifiers and separator-only strings assert `unknown`. The manifest validator is covered by four unit cases that hand-set `public_domain` or `permissive` on the reviewer strings (both `MAN-LICENSE-CLASS` and `MAN-LICENSE-ID` fire) and by an end-to-end CLI test with the real schema and registry (`Not public domain` with a hand-set `public_domain` class exits 1 with both codes). Before the fix, the four reviewer strings produced admissible classes; after it they produce `unknown`.

**Checks after the correction** (same commands as §3): ruff all passed and 47 files formatted; mypy no issues in 37 files; import-linter 4 kept, 0 broken; pytest 154 passed, total coverage 99.37%, `licensing.py` 100%; `eye-of-ra validate-registry` `RESULT: OK`; pip-audit no known vulnerabilities; clean-setup check from a fresh copy repeated with the same results.
