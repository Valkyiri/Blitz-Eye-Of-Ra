"""Real-encoder smoke test: runs only when EYE_OF_RA_RUN_MODEL_TESTS=1 (needs the cached DINOv2 weights).

The unit suite covers the pipeline with a deterministic fake encoder; this test pins the one property the
fake cannot check, namely that the timm transform and model agree on the configured input size.
"""

from __future__ import annotations

import math
import os

import pytest

from eye_of_ra.adapters.image_store import PillowDecoder
from tests import fakes

pytestmark = pytest.mark.skipif(
    os.environ.get("EYE_OF_RA_RUN_MODEL_TESTS") != "1",
    reason="set EYE_OF_RA_RUN_MODEL_TESTS=1 to run the real encoder (downloads or reads cached weights)",
)


def test_real_encoder_resizes_to_its_configured_input_and_returns_unit_vectors() -> None:
    from eye_of_ra.adapters.timm_encoder import TimmEncoder  # noqa: PLC0415 - heavy import only when enabled

    encoder = TimmEncoder(image_size=224)
    assert encoder.input_size == (3, 224, 224)
    decoder = PillowDecoder(max_bytes=5_000_000, max_pixels=50_000_000, allowed_mimes=("image/jpeg",))
    wide, _ = decoder.decode(fakes.synthetic_jpeg((200, 180, 120), seed=1, size=(640, 400)))
    tall, _ = decoder.decode(fakes.synthetic_jpeg((40, 90, 160), seed=2, size=(400, 640)))
    vectors = encoder.encode([wide, tall])
    assert len(vectors) == 2 and len(vectors[0]) == 384
    for vector in vectors:
        assert math.isclose(math.sqrt(sum(value * value for value in vector)), 1.0, abs_tol=1e-4)
    asset = encoder.asset()
    assert asset.path.exists() and len(asset.sha256) == 64
