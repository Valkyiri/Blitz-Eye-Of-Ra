"""Items of the NFR-6 security checklist (AC-18, Milestone 11) that a unit test can establish: secrets come
only from the environment, and the encoder weights must match the checksum recorded with the gallery.
The other items are covered where their code is (reports/milestone_11_security_reliability.md §12)."""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from eye_of_ra.config.settings import REPOSITORY_ROOT, Settings
from eye_of_ra.interfaces.composition import PipelineUnavailableError, verify_encoder

RECORDED = "04d27f3400d059fc0cfd7d17dd1909a75bf3ea8fb3eeb48b97cb99e57ee20081"  # a SYNTHETIC record below
MODEL = "timm:vit_small_patch14_dinov2.lvd142m@224"


def test_a_local_settings_file_is_never_tracked() -> None:
    ignored = (REPOSITORY_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in [line.strip() for line in ignored]
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not installed")
    tracked = subprocess.run(
        [git, "ls-files", "--", ".env", "*.env", "**/.env"],
        capture_output=True,
        text=True,
        cwd=REPOSITORY_ROOT,
        check=True,
    ).stdout.split()
    assert tracked in ([], [".env.example"])


def test_settings_hold_no_secret() -> None:
    """The only credential is the partner portal's development secret (tourism product T5): it has no
    default, arrives through the environment, is a ``SecretStr`` (never printed with the settings) and is
    required only when the development identity is on. ``portal_token_max_minutes`` is a lifetime."""
    fields = set(Settings.model_fields)
    named = {name for name in fields if any(part in name for part in ("key", "token", "secret", "password"))}
    assert named == {"portal_dev_secret", "portal_token_max_minutes"}
    assert Settings.model_fields["portal_dev_secret"].default is None
    assert "SecretStr" in str(Settings.model_fields["portal_dev_secret"].annotation)
    secret = "synthetic-development-secret-" + "x" * 16
    settings = Settings(
        _env_file=None,
        portal_identity="fake",
        portal_dev_secret=secret,
        portal_store_path=REPOSITORY_ROOT / "data" / "store" / "portal-test.sqlite3",
    )
    assert secret not in repr(settings) and secret not in str(settings.model_dump())


def _gallery(tmp_path: Path, record: object) -> Path:
    (tmp_path / "gallery_build.json").write_text(json.dumps(record), encoding="utf-8")
    return tmp_path


def test_the_encoder_must_be_the_one_the_gallery_was_built_with(tmp_path: Path) -> None:
    weights = {"repo_id": "timm/x", "filename": "model.safetensors", "sha256": RECORDED}
    gallery = _gallery(tmp_path, {"model_id": MODEL, "weights": weights})
    verify_encoder(MODEL, RECORDED, gallery)  # the file and the model the gallery was built with
    with pytest.raises(PipelineUnavailableError, match="do not match"):
        verify_encoder(MODEL, "0" * 64, gallery)
    with pytest.raises(PipelineUnavailableError, match="built with encoder"):  # another input size
        verify_encoder("timm:vit_small_patch14_dinov2.lvd142m@448", RECORDED, gallery)


@pytest.mark.parametrize(
    "record",
    [{}, {"weights": {}}, {"weights": None}, [], {"weights": {"sha256": RECORDED}}, {"model_id": MODEL}],
)
def test_without_a_recorded_checksum_no_pipeline_is_served(tmp_path: Path, record: object) -> None:
    with pytest.raises(PipelineUnavailableError, match="no checksum"):
        verify_encoder(MODEL, RECORDED, _gallery(tmp_path, record))
    with pytest.raises(PipelineUnavailableError, match="no checksum"):
        verify_encoder(MODEL, RECORDED, tmp_path / "missing")


def test_the_encoder_revision_is_pinned_to_a_commit() -> None:
    """The commit the local cache filed the weights under (2026-11-09); a branch name would move."""
    revision = Settings(_env_file=None).encoder_revision
    assert revision == "4610ca143709d58a633b6397a74412c2c3842454"
    assert len(revision) == 40 and set(revision) <= set("0123456789abcdef")


def test_every_command_that_builds_the_encoder_names_the_revision() -> None:
    """The service and the commands that build the gallery, calibrate or evaluate load the pinned commit; a
    construction without ``revision`` would take whatever the Hub's main branch names (closeout review)."""
    calls = []
    for source in sorted((REPOSITORY_ROOT / "src" / "eye_of_ra").rglob("*.py")):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "TimmEncoder":
                calls.append((source.name, {keyword.arg for keyword in node.keywords}))
    assert len(calls) >= 5  # the service, build-gallery, calibrate, evaluate-slice, embed
    assert all("revision" in keywords for _name, keywords in calls), calls
