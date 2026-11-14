"""Production-path regression pins on the real slice-0.2.0 artifacts (gallery, calibration, images).

Runs only with ``EYE_OF_RA_RUN_MODEL_TESTS=1`` and the git-ignored 0.2.0 artifacts present. The unit suite
covers the pipeline with fakes; this pins what the deployed composition does on real images under the stored
calibration: the policy metadata the API reports, one confidently accepted image per identity, clearly
rejected near-OOD images of four lookalike categories and a far-OOD image. Every image is a
**calibration-split** image. Until Milestone 9 these pins were nine test-split images; since the test-access
protocol (D-033) the frozen test split is read by the Gate 3 batch only, and the holdout by nothing, so the
pins moved to development data and the ambiguous-view pin was dropped (ambiguous images exist only in the
test and holdout splits, D-Q24). A change here means the recognizer, thresholds, gallery or dataset changed.
"""

from __future__ import annotations

import os

import pytest

from eye_of_ra.adapters.manifest_io import MANIFEST_SHA256_FILE, read_manifest_records
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.recognition import Identified, Unknown
from tests.conftest import REPO_ROOT

SPEC_020 = REPO_ROOT / "data" / "slice" / "slice-0.2.0.json"
ARTIFACTS_020 = REPO_ROOT / "artifacts" / "slice-0.2.0"
MANIFEST_DIR_020 = REPO_ROOT / "data" / "manifests" / "slice-0.2.0"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("EYE_OF_RA_RUN_MODEL_TESTS") != "1",
        reason="set EYE_OF_RA_RUN_MODEL_TESTS=1 to run the real encoder on the real slice artifacts",
    ),
    pytest.mark.skipif(
        not ((ARTIFACTS_020 / "gallery").exists() and (ARTIFACTS_020 / "calibration.json").exists()),
        reason="slice-0.2.0 gallery and calibration not built in this checkout",
    ),
]

ACCEPTED_KNOWN = {
    "img_a6513b56e4ad8f18": "lm_great_sphinx",
    "img_0fcb51336ca985ad": "lm_hatshepsut_temple",
    "img_5673544b6592b003": "lm_abu_simbel_great_temple",
    "img_988da27bab18868d": "lm_qaitbay_citadel",
}
REJECTED_UNKNOWN = {
    "img_d2b47241aeb95ba5": "near-OOD: Meidum Pyramid",
    "img_11007cd4bf3ca3f4": "near-OOD: Temple of Seti I in Abydos",
    "img_3ac7be9c185208fa": "near-OOD: Red Pyramid",
    "img_326bcf0b698037cb": "near-OOD: Temple of Kalabsha (Nubian temple)",
    "img_14b3b2f3a5500335": "far-OOD: forest",
}
PINNED_SPLIT = "calib"


@pytest.fixture(scope="module")
def settings() -> Settings:
    return Settings(_env_file=None, slice_spec_path=SPEC_020)


def test_deployed_policy_metadata_names_recognizer_rule_and_dataset(settings: Settings) -> None:
    from eye_of_ra.interfaces.composition import build_pipeline  # noqa: PLC0415 - torch import only when enabled

    metadata = build_pipeline(settings).policy_metadata
    assert metadata["recognizer"] == "nearest_neighbour"
    assert metadata["rule"] == "similarity_and_margin"
    assert 0.0 < float(metadata["threshold"]) < 1.0 and 0.0 < float(metadata["min_margin"]) < 1.0
    assert metadata["encoder"] == "timm:vit_small_patch14_dinov2.lvd142m@224"
    assert metadata["dataset_dataset_version"] == "0.2.0"
    assert metadata["dataset_split_version"] == "splits-slice-0.2.0-seed20261109"
    recorded = (MANIFEST_DIR_020 / MANIFEST_SHA256_FILE).read_text(encoding="utf-8").split()[0]
    assert metadata["dataset_manifest_sha256"] == recorded


def test_pinned_development_images_keep_their_decisions_under_the_stored_calibration(
    settings: Settings,
) -> None:
    from eye_of_ra.interfaces.composition import build_pipeline, make_store  # noqa: PLC0415

    pinned = {**ACCEPTED_KNOWN, **REJECTED_UNKNOWN}
    splits = {
        str(record.get("image_id")): record.get("split")
        for record in read_manifest_records(MANIFEST_DIR_020 / "manifest.jsonl")
        if record.get("image_id") in pinned
    }
    # Checked before any image is loaded: never a test image, never a holdout image.
    assert set(splits.values()) == {PINNED_SPLIT} and len(splits) == len(pinned)
    pipeline = build_pipeline(settings)
    store = make_store(settings)
    for image_id, landmark_id in ACCEPTED_KNOWN.items():
        decision, hits = pipeline.identify(store.load(image_id))
        assert isinstance(decision, Identified), (image_id, decision)
        assert decision.hypotheses[0].landmark_id == landmark_id
        assert hits and hits[0].landmark_id == landmark_id
    for image_id, description in REJECTED_UNKNOWN.items():
        decision, _hits = pipeline.identify(store.load(image_id))
        assert isinstance(decision, Unknown), (image_id, description, decision)


def test_the_pipeline_refuses_encoder_weights_other_than_those_of_the_gallery(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Milestone 11 (NFR-6): the service hashes the weights file it loaded and compares it with the record of
    the gallery build; another file stops it. The real file passes (the other tests of this module)."""
    from eye_of_ra.adapters import timm_encoder  # noqa: PLC0415 - torch import only when enabled
    from eye_of_ra.interfaces.composition import PipelineUnavailableError, build_pipeline  # noqa: PLC0415

    real_asset = timm_encoder.TimmEncoder.asset

    def tampered(self: timm_encoder.TimmEncoder) -> timm_encoder.ModelAsset:
        asset = real_asset(self)
        return timm_encoder.ModelAsset(asset.repo_id, asset.filename, asset.path, "0" * 64)

    monkeypatch.setattr(timm_encoder.TimmEncoder, "asset", tampered)
    with pytest.raises(PipelineUnavailableError, match="do not match the checksum"):
        build_pipeline(settings)


def test_the_encoder_loads_the_pinned_revision_whose_bytes_the_gallery_recorded(settings: Settings) -> None:
    import json  # noqa: PLC0415

    from eye_of_ra.adapters.slice_loader import load_slice_spec  # noqa: PLC0415
    from eye_of_ra.adapters.timm_encoder import TimmEncoder  # noqa: PLC0415 - torch import only when enabled
    from eye_of_ra.interfaces.composition import slice_paths  # noqa: PLC0415

    encoder = TimmEncoder(
        settings.encoder_model, settings.encoder_image_size, revision=settings.encoder_revision
    )
    asset = encoder.asset()
    gallery = slice_paths(settings, load_slice_spec(settings.slice_spec_path)).gallery_dir
    record = json.loads((gallery / "gallery_build.json").read_text(encoding="utf-8"))
    assert asset.path.parent.name == settings.encoder_revision  # the snapshot of the pinned commit
    assert asset.sha256 == record["weights"]["sha256"] and encoder.model_id == record["model_id"]
