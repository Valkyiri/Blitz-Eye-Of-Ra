# syntax=docker/dockerfile:1
#
# Blitz: Eye of Ra: REPRODUCTION ENVIRONMENT (Milestone 12, D-039). AUTHORED, NOT BUILT, NOT RUN.
#
# What it is for: running the repository's checks and test suite on Linux from the lock file, as CI does.
# What it is not: a deployment. `eye-of-ra serve` listens on the loopback interface only (D-038), so a server
# inside this container cannot be reached from the host, and publishing a port needs approved protection
# first (D-Q34, D-Q7). No port is exposed. No model weights, images or build artifacts are copied in (D-008);
# the default command runs the checks and the suite, whose real-model tests are skipped without them.
#
# Decisions this file does not take (D-Q37):
# - The base images. Both must be given by digest, or the build stops (the check runs after FROM, so an
#   unpinned reference is still pulled before the build stops: pass digests):
#     docker build --build-arg PYTHON_IMAGE=python:3.13-slim@sha256:<digest> \
#                  --build-arg UV_IMAGE=ghcr.io/astral-sh/uv:<version>@sha256:<digest> -t eye-of-ra-repro .
#   Pulling them is a download that needs authorisation.
# - The package index. The lock file is used unchanged. On Linux it installs PyTorch from PyPI with its CUDA
#   packages (several GB; they also run on a CPU). A CPU-only image needs the PyTorch CPU index, a change of
#   dependencies that is an owner decision.
#
# Not verified (no build was made): the suite inside the image. `.git` is not copied, so the provenance
# commands list files by walking the tree, not with git; pip-audit needs the network and is not in the command.

ARG PYTHON_IMAGE
ARG UV_IMAGE

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE}
ARG PYTHON_IMAGE
ARG UV_IMAGE
RUN case "${PYTHON_IMAGE}" in *@sha256:*) ;; *) echo "PYTHON_IMAGE must be pinned by digest" >&2; exit 1 ;; esac \
 && case "${UV_IMAGE}" in *@sha256:*) ;; *) echo "UV_IMAGE must be pinned by digest" >&2; exit 1 ;; esac

COPY --from=uv /uv /usr/local/bin/uv

ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/home/eyeofra/venv \
    HF_HUB_OFFLINE=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin eyeofra
USER eyeofra
WORKDIR /home/eyeofra/app

# Dependencies first, from the lock file only; then the project itself.
COPY --chown=eyeofra:eyeofra pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-install-project --python /usr/local/bin/python3
COPY --chown=eyeofra:eyeofra . .
RUN uv sync --locked --python /usr/local/bin/python3

# The checks of CI (.github/workflows/ci.yml) in its order, without pip-audit (network): report figures first
# (they are generated, not stored), then the tests.
CMD ["sh", "-c", "uv run --no-sync ruff check . && uv run --no-sync ruff format --check . && uv run --no-sync mypy && uv run --no-sync lint-imports && uv run --no-sync eye-of-ra gate3-report --update && uv run --no-sync pytest --cov && uv run --no-sync eye-of-ra openapi --check && uv run --no-sync eye-of-ra validate-registry"]
