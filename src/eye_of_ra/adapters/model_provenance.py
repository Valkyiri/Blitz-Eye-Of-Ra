"""Provenance of the encoder weights (Milestone 12, D-Q36): what the local cache shows, and what only the
model's host can show.

Three facts are kept apart, because only the last one establishes where the bytes came from:

1. **Local bytes**: the weights file of the pinned commit in the local Hugging Face cache, its size and its
   SHA-256, compared with the checksum recorded when the gallery was built.
2. **Cache metadata**: what the Hub client wrote when it downloaded the file: ``refs/main`` (the commit
   ``main`` named then) and, where the file system has symbolic links, the blob the snapshot links to, named
   by the ETag the Hub served (for a file stored with Git LFS, the SHA-256 of its content). On Windows
   without symbolic links the file is copied into the snapshot folder and no ETag is kept.
3. **Upstream metadata**: the Hub's own record of the file at the pinned commit (size and LFS SHA-256), read
   with one metadata request and no download. Only ``fetch_upstream`` makes that request, and only the
   explicit ``--online`` option of ``eye-of-ra model-provenance`` calls it.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

COMMIT: Final = re.compile(r"^[0-9a-f]{40}$")
SHA256: Final = re.compile(r"^[0-9a-f]{64}$")
MATCH: Final = "MATCH"
MISMATCH: Final = "MISMATCH"
MISSING: Final = "MISSING"
PRESENT: Final = "PRESENT"
NOT_AVAILABLE: Final = "NOT AVAILABLE"
NOT_VERIFIED: Final = "NOT VERIFIED"


@dataclass(frozen=True, slots=True)
class CacheEvidence:
    """What the local cache holds for one file of one commit (fact 1 and fact 2)."""

    repo_id: str
    revision: str
    filename: str
    snapshot_file: Path | None
    size: int | None
    sha256: str | None
    main_ref: str | None
    blob_etag: str | None


@dataclass(frozen=True, slots=True)
class UpstreamEvidence:
    """The Hub's record of the file at the pinned commit (fact 3)."""

    revision: str
    size: int
    lfs_sha256: str | None


@dataclass(frozen=True, slots=True)
class Finding:
    check: str
    status: str
    detail: str


def cache_folder(cache_root: Path, repo_id: str) -> Path:
    """The Hub client's folder for a model repository: ``models--<owner>--<name>``."""
    return cache_root / ("models--" + repo_id.replace("/", "--"))


def inspect_cache(cache_root: Path, repo_id: str, revision: str, filename: str) -> CacheEvidence:
    """Read the local cache without any network access. Hashes the file of ``revision`` if it is there."""
    if not COMMIT.match(revision):
        raise ValueError("the revision must be a 40-character commit")
    folder = cache_folder(cache_root, repo_id)
    main = folder / "refs" / "main"
    main_ref = main.read_text(encoding="utf-8").strip() if main.is_file() else None
    candidate = folder / "snapshots" / revision / filename
    if not candidate.is_file():
        return CacheEvidence(repo_id, revision, filename, None, None, None, main_ref, None)
    etag = None
    if candidate.is_symlink():
        name = candidate.resolve().name
        etag = name if SHA256.match(name) else None
    digest = hashlib.sha256()
    with candidate.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return CacheEvidence(
        repo_id, revision, filename, candidate, candidate.stat().st_size, digest.hexdigest(), main_ref, etag
    )


def fetch_upstream(repo_id: str, revision: str, filename: str) -> UpstreamEvidence:
    """ONE metadata request to the Hugging Face Hub for the file at ``revision``; no weights are downloaded.
    Network access: called only by ``eye-of-ra model-provenance --online``."""
    from huggingface_hub import HfApi  # noqa: PLC0415 - imported only when the network is asked for

    # token=False: no stored Hugging Face token is sent; the model repository is public.
    entries = HfApi(token=False).get_paths_info(repo_id, [filename], revision=revision, expand=False)
    for entry in entries:
        if getattr(entry, "path", None) == filename:
            lfs = getattr(entry, "lfs", None)
            return UpstreamEvidence(revision, int(getattr(entry, "size", -1)), getattr(lfs, "sha256", None))
    raise LookupError(f"{filename} is not in {repo_id} at {revision}")


def assess(
    cache: CacheEvidence,
    recorded_sha256: str | None,
    upstream: UpstreamEvidence | None,
) -> tuple[list[Finding], bool]:
    """The findings, in the order a reader needs them, and whether the upstream file is verified: the Hub's
    LFS SHA-256 and size at the pinned commit equal the local file and the recorded checksum."""
    findings = [
        Finding(
            "a local file filed under the pinned commit",
            PRESENT if cache.snapshot_file is not None else MISSING,
            f"{cache.size} bytes" if cache.size is not None else "not in the local cache",
        )
    ]
    if recorded_sha256 is None:
        local = Finding("local SHA-256 against the recorded checksum", NOT_AVAILABLE, "no checksum recorded")
    elif cache.sha256 is None:
        local = Finding("local SHA-256 against the recorded checksum", MISSING, "no local file to hash")
    else:
        local = Finding(
            "local SHA-256 against the recorded checksum",
            MATCH if cache.sha256 == recorded_sha256 else MISMATCH,
            cache.sha256,
        )
    findings.append(local)
    findings.append(
        Finding(
            "refs/main written by the Hub client at download",
            MATCH if cache.main_ref == cache.revision else (MISSING if cache.main_ref is None else MISMATCH),
            cache.main_ref or "absent",
        )
    )
    if cache.blob_etag is None:
        etag = Finding(
            "blob ETag kept by the Hub client (LFS SHA-256 served at download)",
            NOT_AVAILABLE,
            "the file is not a link to a named blob (Windows without symbolic links, or no file)",
        )
    else:
        etag = Finding(
            "blob ETag kept by the Hub client (LFS SHA-256 served at download)",
            MATCH if cache.blob_etag == cache.sha256 == recorded_sha256 else MISMATCH,
            cache.blob_etag,
        )
    findings.append(etag)
    if upstream is None:
        findings.append(
            Finding(
                "upstream LFS SHA-256 and size at the pinned commit",
                NOT_VERIFIED,
                "not requested: needs one metadata request to the Hub (eye-of-ra model-provenance --online)",
            )
        )
        return findings, False
    verified = (
        upstream.lfs_sha256 is not None
        and upstream.lfs_sha256 == recorded_sha256 == cache.sha256
        and upstream.size == cache.size
        and upstream.revision == cache.revision
    )
    findings.append(
        Finding(
            "upstream LFS SHA-256 and size at the pinned commit",
            MATCH if verified else MISMATCH,
            f"{upstream.lfs_sha256 or 'no LFS record'}, {upstream.size} bytes",
        )
    )
    return findings, verified


Fetcher = Callable[[str, str, str], UpstreamEvidence]
