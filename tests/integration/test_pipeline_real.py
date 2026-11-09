"""Production-path regression pins on the real slice-0.2.0 artifacts (gallery, calibration, images).

Runs only with ``EYE_OF_RA_RUN_MODEL_TESTS=1`` and the git-ignored 0.2.0 artifacts present. The unit suite
covers the pipeline with fakes; this pins what the deployed composition does on real frozen-test images under
the stored calibration: the policy metadata the API reports, one confidently accepted image per identity,
near-OOD images from categories the Milestone 5 report lists as fully rejected, a far-OOD image and an
ambiguous Giza image (site-or-abstain). Every image is a frozen 0.2.0 test-split image, so this test never
touches the holdout split. A change here means the recognizer, thresholds, gallery or dataset changed.
"""

from __future__ import annotations

import os

import pytest

from eye_of_ra.adapters.manifest_io import MANIFEST_SHA256_FILE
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
    "img_b5d42bdc2b420e3b": "lm_great_sphinx",
    "img_6e8338bf30022beb": "lm_hatshepsut_temple",
    "img_fcbd165cdff37ce9": "lm_abu_simbel_great_temple",
    "img_bb1874a0f4aff964": "lm_qaitbay_citadel",
}
REJECTED_UNKNOWN = {
    "img_c0b5f644748d5e71": "near-OOD: Mortuary Temple of Mentuhotep II (next to Hatshepsut's temple)",
    "img_e6472d3a3a21c8bb": "near-OOD: Temple of Dendur (Nubian temple)",
    "img_c1b4a4282b245109": "near-OOD: Bourtzi sea castle (confusable with Qaitbay)",
    "img_641a276ad639c3e6": "far-OOD: forest",
}
AMBIGUOUS_GIZA = "img_a847ffa25ff984d6"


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


def test_frozen_test_images_keep_their_decisions_under_the_stored_calibration(settings: Settings) -> None:
    from eye_of_ra.interfaces.composition import build_pipeline, make_store  # noqa: PLC0415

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
    decision, _hits = pipeline.identify(store.load(AMBIGUOUS_GIZA))
    if isinstance(decision, Identified):  # site-or-abstain rule (D-015)
        assert decision.hypotheses[0].site_id == "site_giza_necropolis"
    else:
        assert isinstance(decision, Unknown)
