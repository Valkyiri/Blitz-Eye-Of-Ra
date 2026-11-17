"""A SYNTHETIC service for the HTTP tests: a colour-encoder pipeline over generated images, with a store that
holds the gallery, validated provenance, a small corpus and a source catalogue. No model, no real photograph,
no network. ``ApiWorld`` keeps the parts a test wants to look at next to the client.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from eye_of_ra.adapters.image_store import ImageStore, PillowDecoder
from eye_of_ra.adapters.numpy_gallery import NumpyGalleryIndex
from eye_of_ra.application.pipeline import GalleryProvenance, SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.catalogue import CatalogueSource
from eye_of_ra.domain.corpus import CorpusChunk
from eye_of_ra.domain.recognition import AbstentionPolicy
from eye_of_ra.domain.records import ViewType
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces.api import create_app
from tests import fakes

DECODER = PillowDecoder(max_bytes=5_000_000, max_pixels=50_000_000, allowed_mimes=("image/jpeg",))
GALLERY_PER_LANDMARK = 3
SOURCE_URL = "https://example.invalid/source"


@dataclass(frozen=True)
class ApiWorld:
    client: TestClient
    pipeline: SlicePipeline
    store: ImageStore
    settings: Settings
    gallery_ids: tuple[str, ...]


def synthetic_chunks() -> list[CorpusChunk]:
    return [
        fakes.chunk(
            landmark,
            0,
            f"The monument {landmark} is a synthetic landmark located in Giza. It was built in 1477.",
        )
        for landmark in fakes.LANDMARK_COLOURS
    ]


def synthetic_sources() -> list[CatalogueSource]:
    return [
        CatalogueSource(
            doc_id=f"wiki:{landmark}@1",
            landmark_id=landmark,
            title=f"Synthetic article about {landmark}",
            publisher="Synthetic Encyclopedia",
            kind="wikipedia",
            url=f"{SOURCE_URL}/{landmark}",
            license="CC-BY-SA-4.0",
            scope="landmark",
            retrieved_at="2026-11-09",
        )
        for landmark in fakes.LANDMARK_COLOURS
    ]


def build_world(
    tmp_path: Path,
    registry: LandmarkRegistry,
    *,
    chunks: Sequence[CorpusChunk] | None = None,
    fact_chunks: Mapping[str, Sequence[CorpusChunk]] | None = None,
    sources: Sequence[CatalogueSource] | None = None,
    raise_server_exceptions: bool = True,
    **settings_overrides: object,
) -> ApiWorld:
    """A client over a synthetic pipeline. ``chunks`` replaces the corpus (an empty one gives a service that
    has no text evidence); ``fact_chunks`` are the structured statements per landmark (none by default) and
    ``sources`` replaces the source catalogue (tourism product T4 reads a landmark's location from both);
    ``settings_overrides`` are passed to ``Settings``."""
    store = ImageStore(tmp_path / "store")
    encoder = fakes.ColourEncoder()
    vectors, ids, landmarks = [], [], []
    provenance: dict[str, GalleryProvenance] = {}
    for landmark in fakes.LANDMARK_COLOURS:
        for seed in range(GALLERY_PER_LANDMARK):
            decoded, _mime = DECODER.decode(fakes.landmark_jpeg(landmark, seed))
            stored = store.save(decoded)
            vectors.append(encoder.encode([decoded])[0])
            ids.append(stored.image_id)
            landmarks.append(landmark)
            provenance[stored.image_id] = GalleryProvenance(
                stored.image_id,
                landmark,
                ViewType.FACADE,
                f"https://example.invalid/photo/{stored.image_id}",
                "CC-BY-SA-4.0",
                f"Synthetic Photographer, {stored.image_id}.jpg, CC BY-SA 4.0",
            )
    index = NumpyGalleryIndex(np.asarray(vectors, dtype=np.float32), ids, landmarks, encoder.model_id)
    corpus = synthetic_chunks() if chunks is None else list(chunks)
    pipeline = SlicePipeline(
        registry,
        encoder,
        index,
        fakes.FakeRetriever(corpus),
        AbstentionPolicy(0.5, 0.05),
        provenance,
        source_documents=synthetic_sources() if sources is None else list(sources),
        fact_chunks=fact_chunks,
    )
    options: dict[str, object] = {"max_image_bytes": 400_000, "image_store_dir": store.root}
    options.update(settings_overrides)
    settings = Settings(_env_file=None, **options)  # type: ignore[arg-type]
    client = TestClient(
        create_app(lambda: pipeline, settings), raise_server_exceptions=raise_server_exceptions
    )
    return ApiWorld(client, pipeline, store, settings, tuple(ids))


def image_part(
    payload: bytes, name: str = "photograph", mime: str = "image/jpeg"
) -> dict[str, tuple[str, bytes, str]]:
    return {"image": (name, payload, mime)}
