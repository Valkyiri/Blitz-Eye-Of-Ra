"""Manifest writer: byte-exact checksum and LF line endings on every platform (records are SYNTHETIC)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from eye_of_ra.adapters.manifest_io import MANIFEST_SHA256_FILE, read_manifest_records, write_manifest
from tests import synthetic


def test_checksum_matches_the_exact_bytes_written_and_lines_end_with_lf(tmp_path: Path) -> None:
    record = synthetic.admitted(item="File:Synthetic façade (Édfou).jpg")
    records = [synthetic.candidate_for(record), record]
    manifest = tmp_path / "manifest.jsonl"

    digest = write_manifest(manifest, records)

    data = manifest.read_bytes()
    assert b"\r" not in data and data.endswith(b"\n") and data.count(b"\n") == 2
    assert hashlib.sha256(data).hexdigest() == digest
    checksum_file = (tmp_path / MANIFEST_SHA256_FILE).read_bytes()
    assert checksum_file == f"{digest}  manifest.jsonl\n".encode()
    assert b"\r" not in checksum_file
    assert "Édfou".encode() in data  # UTF-8, not ASCII-escaped
    assert read_manifest_records(manifest) == records


def test_rewriting_the_same_records_is_byte_identical(tmp_path: Path) -> None:
    records = [synthetic.near_distractor()]
    manifest = tmp_path / "manifest.jsonl"
    first = write_manifest(manifest, records)
    first_bytes = manifest.read_bytes()
    second = write_manifest(manifest, read_manifest_records(manifest))
    assert first == second and manifest.read_bytes() == first_bytes
