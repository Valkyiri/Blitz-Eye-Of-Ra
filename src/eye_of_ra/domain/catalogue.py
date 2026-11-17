"""The landmark catalogue of a running service: the identities its gallery can recognise.

The registry lists every candidate identity of the project; a service recognises only the identities that have
reference photographs in its gallery index. The catalogue is that set, described with the registry's names
and with the text sources of the corpus. An identity without a reference photograph is never listed, and a
gallery identity the registry cannot describe is an error, not an omission (fail closed).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from eye_of_ra.domain.corpus import SourceScope
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.locations import LandmarkLocation
from eye_of_ra.domain.taxonomy import Landmark, LandmarkRegistry, Region, Site

_SCOPE_ORDER: Final = {scope.value: scope.rank for scope in SourceScope}


@dataclass(frozen=True, slots=True)
class CatalogueSource:
    """One document of the text corpus as the catalogue shows it: who published it, under which license, at
    which address, and whether it is about the monument, its site or only mentions it."""

    doc_id: str
    landmark_id: str
    title: str
    publisher: str
    kind: str
    url: str
    license: str
    scope: str
    retrieved_at: str = ""


@dataclass(frozen=True, slots=True)
class CatalogueEntry:
    """A supported identity: the registry record, where it is, how many reference photographs the gallery
    holds for it and which text sources can be quoted about it."""

    landmark: Landmark
    site: Site
    region: Region
    reference_images: int
    sources: tuple[CatalogueSource, ...] = ()
    location: LandmarkLocation | None = None
    """Where one cited source places it (tourism product T4); ``None`` when no cited source does."""


def build_catalogue(
    registry: LandmarkRegistry,
    gallery_landmark_ids: Sequence[str],
    documents: Sequence[CatalogueSource] = (),
    locations: Mapping[str, LandmarkLocation] | None = None,
) -> tuple[CatalogueEntry, ...]:
    """The identities present in the gallery, in registry order. Raises ``DomainError`` when the gallery
    holds an identity the registry does not describe or one whose site or region is missing."""
    counts = Counter(gallery_landmark_ids)
    unknown = sorted(landmark_id for landmark_id in counts if registry.landmark(landmark_id) is None)
    if unknown:
        raise DomainError(f"gallery identities missing from the registry: {', '.join(unknown)}")
    by_landmark: dict[str, list[CatalogueSource]] = {}
    for document in documents:
        by_landmark.setdefault(document.landmark_id, []).append(document)
    entries: list[CatalogueEntry] = []
    for landmark in registry.landmarks:
        if not counts.get(landmark.id):
            continue
        site, region = registry.site(landmark.site_id), registry.region(landmark.region_id)
        if site is None or region is None:
            raise DomainError(f"registry has no site or region for {landmark.id}")
        sources = tuple(sorted(by_landmark.get(landmark.id, ()), key=_source_order))
        location = (locations or {}).get(landmark.id)
        entries.append(CatalogueEntry(landmark, site, region, counts[landmark.id], sources, location))
    return tuple(entries)


def _source_order(source: CatalogueSource) -> tuple[int, str, str]:
    """Documents about the monument first, then about its site, then those that only mention it."""
    return (_SCOPE_ORDER.get(source.scope, len(_SCOPE_ORDER)), source.kind, source.doc_id)


def find_entry(catalogue: Sequence[CatalogueEntry], landmark_id: str) -> CatalogueEntry | None:
    return next((entry for entry in catalogue if entry.landmark.id == landmark_id), None)
