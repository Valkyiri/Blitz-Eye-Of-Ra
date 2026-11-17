"""Where a landmark is, as one cited source records it (tourism product T4, ``domain/locations.py``).

Fixtures are SYNTHETIC: documents, items and coordinate values are made up for the rules under test (the
values are round numbers that name no real place on purpose). The committed corpus's own statements are
checked in ``tests/integration/test_discovery_api.py``."""

from __future__ import annotations

import dataclasses

import pytest

from eye_of_ra.adapters.corpus import (
    _render_claims,  # the builder's own sentence, so that parser and builder cannot drift
)
from eye_of_ra.domain.catalogue import build_catalogue
from eye_of_ra.domain.locations import (
    CROSS_CHECKED,
    FORMAT_DECIMALS,
    SINGLE_SOURCE,
    LandmarkLocation,
    StatementSource,
    find_location,
)
from eye_of_ra.domain.taxonomy import LandmarkRegistry

DOC = "wikidata:Q1@1"


def _document(
    doc_id: str = DOC, scope: str = "landmark", title: str = "Synthetic item", license_id: str = "CC0-1.0"
) -> StatementSource:
    return StatementSource(
        doc_id=doc_id,
        title=title,
        publisher="Synthetic Data",
        url=f"https://example.invalid/{doc_id}",
        license=license_id,
        scope=scope,
        retrieved_at="2026-01-02T03:04:05Z",
    )


def _sentence(latitude: str, longitude: str, label: str = "Synthetic item", qid: str = "Q1") -> str:
    return f"Wikidata records the coordinates of {label} ({qid}) as {latitude}, {longitude}."


def _item(
    *sentences: str,
    qid: str = "Q1",
    title: str = "Synthetic item",
    description: str | None = "a synthetic thing",
) -> str:
    """An item document as the builder writes it: its header, then its statements (coordinates first)."""
    header = f"Wikidata item {qid} is labelled '{title}'" + (
        f" and described as '{description}'." if description is not None else "."
    )
    return " ".join([header, *sentences])


HERE = _sentence("10.00000", "20.00000")


def test_a_statement_of_a_cited_document_gives_a_single_source_location() -> None:
    text = _item(HERE, "Wikidata records the inception of Synthetic item (Q1) as 1900.")
    location = find_location([(DOC, text)], {DOC: _document()})
    assert location == LandmarkLocation(
        latitude=10.0, longitude=20.0, scope="landmark", item="Q1", statement=HERE, source=_document()
    )
    assert location.independent_sources == 1 and location.validation == SINGLE_SOURCE
    assert location.format_decimals == FORMAT_DECIMALS == 5
    # an item without a description has a shorter header
    assert find_location([(DOC, _item(HERE, description=None))], {DOC: _document()}) == location


def test_the_parser_reads_exactly_what_the_corpus_builder_writes() -> None:
    claims = {
        "P625": [
            {
                "mainsnak": {
                    "datavalue": {
                        "type": "globecoordinate",
                        "value": {"latitude": 10.123456, "longitude": 20.5},
                    }
                }
            }
        ],
        "P571": [
            {
                "mainsnak": {
                    "datavalue": {"type": "time", "value": {"time": "+1900-00-00T00:00:00Z", "precision": 9}}
                }
            }
        ],
    }
    sentences = _render_claims("Q7", "Synthetic place", claims, {})
    assert sentences[0].startswith("Wikidata records the coordinates of")  # the builder renders them first
    item = "wikidata:Q7@3"
    text = _item(*sentences, qid="Q7", title="Synthetic place")
    location = find_location([(item, text)], {item: _document(item, title="Synthetic place")})
    assert location is not None and (location.latitude, location.longitude) == (10.12346, 20.5)
    assert location.item == "Q7" and location.statement == sentences[0]


def test_two_values_in_one_statement_give_no_location() -> None:
    """The builder joins two values of one property with "and": which one is meant is unknown."""
    claims = {
        "P625": [
            {
                "mainsnak": {
                    "datavalue": {"type": "globecoordinate", "value": {"latitude": 10, "longitude": 20}}
                }
            },
            {
                "mainsnak": {
                    "datavalue": {"type": "globecoordinate", "value": {"latitude": 11, "longitude": 21}}
                }
            },
        ]
    }
    (sentence,) = _render_claims("Q7", "Synthetic place", claims, {})
    assert " and " in sentence
    item = "wikidata:Q7@3"
    text = _item(sentence, qid="Q7", title="Synthetic place")
    assert find_location([(item, text)], {item: _document(item, title="Synthetic place")}) is None


def test_a_site_document_gives_the_position_of_the_site() -> None:
    location = find_location([(DOC, _item(HERE))], {DOC: _document(scope="site")})
    assert location is not None and location.scope == "site"


@pytest.mark.parametrize("scope", ["mention", "region", "", "LANDMARK"])
def test_a_document_that_does_not_describe_the_monument_or_its_site_is_not_used(scope: str) -> None:
    assert find_location([(DOC, _item(HERE))], {DOC: _document(scope=scope)}) is None


def test_a_statement_of_a_document_the_catalogue_does_not_cite_is_not_used() -> None:
    assert find_location([("wikidata:Q9@9", _item(HERE))], {DOC: _document()}) is None
    assert find_location([(DOC, _item(HERE))], {}) is None


def test_two_documents_that_disagree_give_no_location() -> None:
    other = "wikidata:Q2@1"
    statements = [(DOC, _item(HERE)), (other, _item(_sentence("10.00001", "20.00000", qid="Q2"), qid="Q2"))]
    assert find_location(statements, {DOC: _document(), other: _document(other)}) is None


def test_the_same_value_twice_is_one_location_from_the_first_document() -> None:
    other = "wikidata:Q2@1"
    statements = [(DOC, _item(HERE)), (other, _item(_sentence("10.00000", "20.00000", qid="Q2"), qid="Q2"))]
    location = find_location(statements, {DOC: _document(), other: _document(other)})
    assert location is not None and location.source.doc_id == DOC and location.item == "Q1"
    # agreeing documents of one source are not independent sources: the location stays single-source
    assert location.independent_sources == 1 and location.validation == SINGLE_SOURCE


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [
        ("95.00000", "20.00000"),
        ("-91.00000", "20.00000"),
        ("10.00000", "181.00000"),
        ("10.00000", "-999.00000"),
    ],
)
def test_a_value_outside_the_valid_ranges_gives_no_location(latitude: str, longitude: str) -> None:
    assert find_location([(DOC, _item(_sentence(latitude, longitude)))], {DOC: _document()}) is None


@pytest.mark.parametrize(
    "sentence",
    [
        _sentence("10.0000", "20.00000"),  # four decimal places: not the builder's sentence
        _sentence("10.000000", "20.00000"),  # six
        _sentence("10", "20"),
        "Wikidata records the coordinates of Synthetic item as 10.00000, 20.00000.",  # no item
        "Wikidata records the coordinates of Synthetic item (Q1) as 10.00000; 20.00000.",
        "The coordinates of Synthetic item (Q1) are 10.00000, 20.00000.",
        "Wikidata records the location of Synthetic item (Q1) as Giza.",
    ],
)
def test_any_other_wording_or_precision_gives_no_location(sentence: str) -> None:
    assert find_location([(DOC, _item(sentence))], {DOC: _document()}) is None


def test_southern_and_western_values_are_read_as_recorded() -> None:
    location = find_location([(DOC, _item(_sentence("-10.50000", "-20.25000")))], {DOC: _document()})
    assert location is not None and (location.latitude, location.longitude) == (-10.5, -20.25)


def test_two_independent_sources_would_count_as_cross_checked() -> None:
    location = find_location([(DOC, _item(HERE))], {DOC: _document()})
    assert location is not None
    assert dataclasses.replace(location, independent_sources=2).validation == CROSS_CHECKED


def test_the_catalogue_carries_a_location_only_for_its_own_landmarks(registry: LandmarkRegistry) -> None:
    sphinx, qaitbay = "lm_great_sphinx", "lm_qaitbay_citadel"
    location = find_location([(DOC, _item(HERE))], {DOC: _document()})
    assert location is not None
    catalogue = build_catalogue(registry, [sphinx], locations={sphinx: location, qaitbay: location})
    assert [(entry.landmark.id, entry.location) for entry in catalogue] == [(sphinx, location)]
    assert build_catalogue(registry, [sphinx])[0].location is None


# ----- review of T4 (security finding 3): a statement counts only for its own document's item -----------


@pytest.mark.parametrize(
    "planted",
    [
        _sentence("10.00000", "20.00000", qid="Q42"),  # another item
        _sentence("10.00000", "20.00000", label="Somewhere else"),  # another label, the same item
    ],
)
def test_review_s3_a_statement_about_another_item_in_a_cited_document_gives_no_location(planted: str) -> None:
    assert find_location([(DOC, _item(planted))], {DOC: _document()}) is None
    # even next to the document's own statement: the document is not trusted
    assert find_location([(DOC, _item(HERE, planted))], {DOC: _document()}) is None


def test_review_s3_a_coordinate_sentence_not_in_the_builders_form_gives_no_location() -> None:
    loose = "Wikidata records the coordinates of Synthetic item (Q1) as 1, 2."
    assert find_location([(DOC, _item(HERE, loose))], {DOC: _document()}) is None


@pytest.mark.parametrize(
    "doc_id", ["wiki:lm_synthetic@1", "wikivoyage:Q1@1", "wikidata:Q1", "wikidata:Q1@1x"]
)
def test_review_s3_only_a_wikidata_item_document_is_read(doc_id: str) -> None:
    assert find_location([(doc_id, _item(HERE))], {doc_id: _document(doc_id)}) is None


@pytest.mark.parametrize("license_id", ["", "Proprietary", "All rights reserved"])
def test_review_s3_a_document_without_an_admissible_license_is_not_used(license_id: str) -> None:
    assert find_location([(DOC, _item(HERE))], {DOC: _document(license_id=license_id)}) is None


def test_the_monuments_own_position_is_preferred_to_its_sites() -> None:
    site = "wikidata:Q2@1"
    documents = {DOC: _document(), site: _document(site, scope="site", title="Synthetic site")}
    statements = [
        (
            site,
            _item(
                _sentence("11.00000", "21.00000", label="Synthetic site", qid="Q2"),
                qid="Q2",
                title="Synthetic site",
            ),
        ),
        (DOC, _item(HERE)),
    ]
    location = find_location(statements, documents)
    assert location is not None and (location.scope, location.item, location.latitude) == (
        "landmark",
        "Q1",
        10.0,
    )
    only_site = find_location(statements[:1], documents)
    assert only_site is not None and (only_site.scope, only_site.item) == ("site", "Q2")


# ----- post-fix review of T4: the sentence is read only where the builder writes it -----------------------


@pytest.mark.parametrize(
    "description",
    [
        HERE,  # a description that copies the sentence, on an item without coordinates of its own
        f"x'. {HERE} y",  # one that also imitates the end of the header
        f"x'. {HERE}",
    ],
)
def test_postfix_1_a_description_imitating_the_sentence_gives_no_location(description: str) -> None:
    text = _item("Wikidata records the inception of Synthetic item (Q1) as 1900.", description=description)
    assert find_location([(DOC, text)], {DOC: _document()}) is None


def test_postfix_1_a_coordinate_sentence_after_another_statement_is_not_the_builders() -> None:
    text = _item("Wikidata records the inception of Synthetic item (Q1) as 1900.", HERE)
    assert find_location([(DOC, text)], {DOC: _document()}) is None


def test_postfix_2_a_broken_site_document_does_not_cancel_the_monuments_own_position() -> None:
    site = "wikidata:Q2@1"
    documents = {DOC: _document(), site: _document(site, scope="site", title="Synthetic site")}
    two_values = (
        "Wikidata records the coordinates of Synthetic site (Q2) as 1.00000, 2.00000 and 3.00000, 4.00000."
    )
    broken_site = (site, _item(two_values, qid="Q2", title="Synthetic site"))
    location = find_location([broken_site, (DOC, _item(HERE))], documents)
    assert location is not None and (location.scope, location.item) == ("landmark", "Q1")
    # without the monument's own position, the broken site gives nothing
    assert find_location([broken_site], documents) is None
    # and a broken monument document is not replaced by its site's position
    clean_site = (
        site,
        _item(
            _sentence("11.00000", "21.00000", label="Synthetic site", qid="Q2"),
            qid="Q2",
            title="Synthetic site",
        ),
    )
    assert find_location([clean_site, (DOC, _item(HERE, _sentence("1", "2")))], documents) is None
