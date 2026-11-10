"""The landmark catalogue lists what a gallery can recognise, never the whole registry. Fixtures are
SYNTHETIC: gallery identity lists are made up; the registry is the repository's."""

from __future__ import annotations

import dataclasses

import pytest

from eye_of_ra.domain.catalogue import CatalogueSource, build_catalogue, find_entry
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.taxonomy import LandmarkRegistry

SPHINX, QAITBAY = "lm_great_sphinx", "lm_qaitbay_citadel"


def _source(landmark_id: str, doc_id: str, scope: str = "landmark") -> CatalogueSource:
    return CatalogueSource(
        doc_id=doc_id,
        landmark_id=landmark_id,
        title=f"Synthetic {doc_id}",
        publisher="Synthetic Publisher",
        kind="wikipedia",
        url=f"https://example.invalid/{doc_id}",
        license="CC-BY-SA-4.0",
        scope=scope,
    )


def test_only_gallery_identities_are_listed_in_registry_order(registry: LandmarkRegistry) -> None:
    gallery = [QAITBAY, SPHINX, SPHINX, QAITBAY, SPHINX]
    catalogue = build_catalogue(registry, gallery)
    order = [landmark.id for landmark in registry.landmarks if landmark.id in {SPHINX, QAITBAY}]
    assert [entry.landmark.id for entry in catalogue] == order
    assert len(registry.landmarks) > len(catalogue) == 2  # the registry's other candidates are not offered
    counts = {entry.landmark.id: entry.reference_images for entry in catalogue}
    assert counts == {SPHINX: 3, QAITBAY: 2}
    sphinx = find_entry(catalogue, SPHINX)
    assert sphinx is not None and sphinx.site.id == sphinx.landmark.site_id
    assert sphinx.region.id == sphinx.landmark.region_id and sphinx.sources == ()
    assert find_entry(catalogue, "lm_hatshepsut_temple") is None  # in the registry, not in this gallery
    assert build_catalogue(registry, []) == ()


def test_sources_are_attached_to_their_landmark_in_a_stable_order(registry: LandmarkRegistry) -> None:
    documents = [
        _source(SPHINX, "wiki:b"),
        _source(QAITBAY, "wiki:q"),
        _source(SPHINX, "wiki:mention", scope="mention"),
        _source(SPHINX, "wiki:a"),
        _source(SPHINX, "wiki:site", scope="site"),
        _source(SPHINX, "wiki:odd", scope="unheard-of"),
        _source("lm_hatshepsut_temple", "wiki:h"),  # not in the gallery: its source is not listed anywhere
    ]
    catalogue = build_catalogue(registry, [SPHINX, QAITBAY], documents)
    sphinx, qaitbay = find_entry(catalogue, SPHINX), find_entry(catalogue, QAITBAY)
    assert sphinx is not None and qaitbay is not None
    # about the monument first, then the site, then mentions; an unknown scope goes last
    assert [source.doc_id for source in sphinx.sources] == [
        "wiki:a",
        "wiki:b",
        "wiki:site",
        "wiki:mention",
        "wiki:odd",
    ]
    assert [source.doc_id for source in qaitbay.sources] == ["wiki:q"]
    assert all(source.landmark_id == SPHINX for source in sphinx.sources)


def test_a_gallery_identity_the_registry_cannot_describe_is_an_error(registry: LandmarkRegistry) -> None:
    with pytest.raises(DomainError, match="lm_not_in_registry"):
        build_catalogue(registry, [SPHINX, "lm_not_in_registry"])
    without_sites = dataclasses.replace(registry, sites=())
    with pytest.raises(DomainError, match="no site or region"):
        build_catalogue(without_sites, [SPHINX])
