"""Landmark locations over HTTP (tourism product T4, contract 1.3.0).

The service is the SYNTHETIC one of ``tests/api_world.py`` (colour encoder, generated images), given the
structured statements and the source catalogue of the committed corpus (``data/corpus/slice-0.2.0``): the
coordinates checked here are those the corpus quotes from Wikidata, not values made up for the test. The
edits that make a conflict or a missing statement are SYNTHETIC and say so."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters.corpus import read_corpus, read_corpus_metadata
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces.api import API_CONTRACT_VERSION
from eye_of_ra.interfaces.composition import catalogue_sources, structured_chunks
from tests.api_world import build_world
from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.integration

CORPUS = REPO_ROOT / "data" / "corpus" / "slice-0.2.0"
# What the committed corpus records (its Wikidata statements, read back by hand from chunks.jsonl): item,
# latitude, longitude and whether the item is the monument or its site.
RECORDED = {
    "lm_great_sphinx": ("Q130958", 29.97527, 31.13768, "landmark"),
    "lm_hatshepsut_temple": ("Q660692", 25.73806, 32.60694, "landmark"),
    "lm_abu_simbel_great_temple": ("Q134140", 22.33694, 31.62556, "site"),
    "lm_qaitbay_citadel": ("Q1938065", 31.213, 29.8852, "landmark"),
}


@pytest.fixture(scope="module")
def corpus() -> tuple[dict[str, Any], list[Any]]:
    chunks = tuple(read_corpus(CORPUS))
    return dict(structured_chunks(chunks)), list(catalogue_sources(read_corpus_metadata(CORPUS)))


def _landmarks(tmp_path: Path, registry: LandmarkRegistry, **options: Any) -> dict[str, dict[str, Any]]:
    world = build_world(tmp_path, registry, **options)
    response = world.client.get("/v1/landmarks")
    assert response.status_code == 200
    return {entry["id"]: entry for entry in response.json()["landmarks"]}


def test_each_served_landmark_has_the_location_its_cited_source_records(
    tmp_path: Path, registry: LandmarkRegistry, corpus: tuple[dict[str, Any], list[Any]]
) -> None:
    facts, sources = corpus
    listed = _landmarks(tmp_path, registry, fact_chunks=facts, sources=sources)
    assert set(listed) == set(RECORDED)
    for landmark_id, (item, latitude, longitude, scope) in RECORDED.items():
        location = listed[landmark_id]["location"]
        assert (location["item"], location["latitude"], location["longitude"]) == (item, latitude, longitude)
        assert location["scope"] == scope
        # provenance: the quoted document at its revision, its publisher, license and retrieval date
        document = next(source for source in sources if source.doc_id == location["source_document"])
        assert document.landmark_id == landmark_id and document.kind == "wikidata"
        assert location["source_document"] == f"wikidata:{item}@{document.url.rsplit('oldid=', 1)[1]}"
        assert location["source_url"] == document.url
        assert location["source_url"].startswith(f"https://www.wikidata.org/w/index.php?title={item}&oldid=")
        assert (location["source_publisher"], location["source_license"]) == ("Wikidata", "CC0-1.0")
        assert location["retrieved_at"] == document.retrieved_at and location["retrieved_at"].startswith(
            "2026-"
        )
        # how far it can be trusted: five recorded decimals, one source, not cross-checked
        assert location["format_decimals"] == 5 and location["source_precision"] is None
        assert (location["independent_sources"], location["validation"]) == (1, "single_source")


def test_a_landmark_detail_carries_the_same_location(
    tmp_path: Path, registry: LandmarkRegistry, corpus: tuple[dict[str, Any], list[Any]]
) -> None:
    facts, sources = corpus
    world = build_world(tmp_path, registry, fact_chunks=facts, sources=sources)
    listed = {entry["id"]: entry for entry in world.client.get("/v1/landmarks").json()["landmarks"]}
    for landmark_id in RECORDED:
        detail = world.client.get(f"/v1/landmarks/{landmark_id}").json()
        assert detail["location"] == listed[landmark_id]["location"]
        assert any(source["url"] == detail["location"]["source_url"] for source in detail["sources"])


def test_without_structured_statements_no_location_is_given(
    tmp_path: Path, registry: LandmarkRegistry
) -> None:
    listed = _landmarks(tmp_path, registry)
    assert listed and all(entry["location"] is None for entry in listed.values())


def test_a_conflicting_or_uncited_statement_gives_no_location(
    tmp_path: Path, registry: LandmarkRegistry, corpus: tuple[dict[str, Any], list[Any]]
) -> None:
    facts, sources = corpus
    sphinx, qaitbay = "lm_great_sphinx", "lm_qaitbay_citadel"
    (statement,) = [chunk for chunk in facts[sphinx] if "coordinates of" in chunk.text]
    # SYNTHETIC: a second statement for the Sphinx with another value, in the same cited document
    conflict = dataclasses.replace(
        statement,
        chunk_id="chk_000000000001",
        # with the builder's header, so that the item document is trusted and the two values disagree
        # (final review, F5: without it the chunk was refused as untrusted, not as a conflict)
        text="Wikidata item Q130958 is labelled 'The Great Sphinx' and described as 'synthetic'. "
        "Wikidata records the coordinates of The Great Sphinx (Q130958) as 29.00000, 31.00000.",
    )
    # SYNTHETIC: the Qaitbay statement moved into a document the source catalogue does not list
    uncited = [dataclasses.replace(chunk, doc_id="wikidata:Q0@0") for chunk in facts[qaitbay]]
    edited = {**facts, sphinx: [*facts[sphinx], conflict], qaitbay: uncited}
    listed = _landmarks(tmp_path, registry, fact_chunks=edited, sources=sources)
    assert listed[sphinx]["location"] is None and listed[qaitbay]["location"] is None
    assert listed["lm_hatshepsut_temple"]["location"] is not None


def test_the_contract_documents_the_location(tmp_path: Path, registry: LandmarkRegistry) -> None:
    world = build_world(tmp_path, registry)
    document = world.client.get("/v1/openapi.json").json()
    # the location came in 1.3.0 (T4); later minor versions only add to it (T5: 1.4.0, T6: 1.5.0)
    assert document["info"]["version"] == API_CONTRACT_VERSION and API_CONTRACT_VERSION >= "1.3.0"
    schemas = document["components"]["schemas"]
    fields = set(schemas["LocationOut"]["properties"])
    assert {
        "source_document",
        "source_license",
        "format_decimals",
        "source_precision",
        "validation",
    } <= fields
    assert "location" in schemas["LandmarkOut"]["properties"]
    assert "location" not in schemas["LandmarkOut"].get("required", [])


def test_review_s3_a_statement_planted_in_a_cited_document_withholds_the_location(
    tmp_path: Path, registry: LandmarkRegistry, corpus: tuple[dict[str, Any], list[Any]]
) -> None:
    """SYNTHETIC: the Sphinx's own Wikidata document gains a coordinate sentence about another item, as a
    label that imitated the builder's sentence could plant it. The Sphinx then has no location at all."""
    facts, sources = corpus
    sphinx = "lm_great_sphinx"
    (statement,) = [chunk for chunk in facts[sphinx] if "coordinates of" in chunk.text]
    planted = dataclasses.replace(
        statement,
        text=f"{statement.text} Wikidata records the coordinates of Elsewhere (Q42) as 1.00000, 2.00000.",
    )
    edited = {**facts, sphinx: [planted if chunk is statement else chunk for chunk in facts[sphinx]]}
    listed = _landmarks(tmp_path, registry, fact_chunks=edited, sources=sources)
    assert listed[sphinx]["location"] is None
    assert all(listed[other]["location"] is not None for other in RECORDED if other != sphinx)


def test_final_f6_each_wikidata_item_document_of_the_corpus_is_one_chunk() -> None:
    """The location rules judge one chunk at a time (``domain/locations.py``); that is one document only
    while the corpus keeps each Wikidata item document in a single chunk, as it does."""
    chunks = read_corpus(CORPUS)
    per_document: dict[str, int] = {}
    for chunk in chunks:
        if chunk.doc_id.startswith("wikidata:"):
            per_document[chunk.doc_id] = per_document.get(chunk.doc_id, 0) + 1
    assert per_document and set(per_document.values()) == {1}, per_document
