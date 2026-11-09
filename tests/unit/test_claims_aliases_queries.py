"""Claim extraction and conflicts, alias detection and expansion, question sanitation and support.

All inputs are synthetic."""

from __future__ import annotations

import pytest

from eye_of_ra.domain.aliases import Alias, AliasTable
from eye_of_ra.domain.claims import Conflict, conflicts_among, extract_claims, find_conflicts
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.queries import (
    PARTIAL_SUPPORT,
    sanitize_question,
    support_level,
    support_score,
)
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from tests import fakes


def test_measurements_take_the_nearest_attribute_cue_and_convert_feet() -> None:
    chunk = fakes.chunk(
        "lm_s", 0, "The monument is 73 m (240 ft) long from paw to tail, 20 m (66 ft) high and 19 m wide."
    )
    claims = {(c.attribute, c.value) for c in extract_claims(chunk)}
    assert ("length", 73.0) in claims and ("height", 20.0) in claims and ("width", 19.0) in claims
    assert ("height", 73.0) not in claims
    feet = fakes.chunk("lm_s", 1, "The stele is 12 ft tall.")
    assert extract_claims(feet)[0].value == pytest.approx(3.66, abs=0.01)


def test_construction_years_respect_era_markers_and_skip_hijri_and_decades() -> None:
    chunk = fakes.chunk(
        "lm_q",
        0,
        "In 882 AH (1477 AD) the sultan ordered a fortress to be built. The temple was carved between 1274 "
        "and 1244 BC. Restoration was completed in the 1960s.",
    )
    built = sorted(c.value for c in extract_claims(chunk) if c.attribute == "built")
    assert built == [-1274.0, -1244.0, 1477.0]


def test_conflicts_require_two_chunks_disagreeing_beyond_tolerance() -> None:
    a = fakes.chunk("lm_s", 0, "The statue is 20 m (66 ft) high.")
    b = fakes.chunk("lm_s", 1, "It stands 20.2 metres high above the bedrock.")
    c = fakes.chunk("lm_s", 2, "Some say the sphinx rises 25 m high.")
    claims = [*extract_claims(a), *extract_claims(b), *extract_claims(c)]
    assert find_conflicts(claims[:2]) == []  # 20 vs 20.2 is within 5 %
    conflicts = find_conflicts(claims)
    assert len(conflicts) == 1 and conflicts[0].attribute == "height"
    assert conflicts[0].chunk_ids == {a.chunk_id, b.chunk_id, c.chunk_id}
    assert conflicts[0].spread == pytest.approx(5.0)
    # at retrieval time only conflicts among the returned chunks count, and they must still disagree
    assert conflicts_among(conflicts, [a.chunk_id, b.chunk_id]) == []
    among = conflicts_among(conflicts, [a.chunk_id, c.chunk_id])
    assert len(among) == 1 and among[0].chunk_ids == {a.chunk_id, c.chunk_id}
    assert conflicts_among(conflicts, [a.chunk_id]) == []


def test_year_conflicts_use_an_absolute_tolerance() -> None:
    a = fakes.chunk("lm_s", 0, "It was built c. 2558 BC.")
    b = fakes.chunk("lm_s", 1, "The sphinx was carved around 2500 BC.")
    c = fakes.chunk("lm_s", 2, "A fringe theory claims it was built in 4500 BC.")
    assert find_conflicts([*extract_claims(a), *extract_claims(b)]) == []
    conflict = find_conflicts([*extract_claims(a), *extract_claims(c)])
    assert conflict and isinstance(conflict[0], Conflict) and conflict[0].attribute == "built"


def test_alias_table_detects_variants_in_several_scripts_and_expands_queries(
    registry: LandmarkRegistry,
) -> None:
    table = AliasTable.from_registry(
        registry, [Alias("lm_qaitbay_citadel", "قلعة قايتباي", "ar", "wikidata:Q1938065")]
    )
    assert table.detect("Who built Fort Qaitbey?") == {"lm_qaitbay_citadel"}
    assert table.detect("أين تقع قلعة قايتباي؟") == {"lm_qaitbay_citadel"}
    assert table.detect("Is this the Pyramid of Khafre or the Sphinx?") >= {
        "lm_khafre_pyramid",
        "lm_great_sphinx",
    }
    assert table.detect("Nothing named here") == frozenset()
    expanded = table.expand("when was it built", ["lm_qaitbay_citadel"])
    assert expanded.startswith("when was it built") and "Fort Qaitbey" in expanded
    assert table.expand("Fort Qaitbey history", ["lm_qaitbay_citadel"]).count("Fort Qaitbey") == 1
    assert table.expand("anything", []) == "anything"


def test_alias_table_round_trips_and_rejects_short_aliases() -> None:
    table = AliasTable(
        [Alias("lm_a", "Great Temple", "en"), Alias("lm_a", "great temple", "en", "wikidata:Q1")]
    )
    assert len(table.aliases) == 1  # normalised duplicates collapse, first wins
    assert AliasTable.from_records(table.to_records()).for_landmark("lm_a") == ("Great Temple",)
    assert table.extend([Alias("lm_b", "Other Fort", "en")]).for_landmark("lm_b") == ("Other Fort",)
    with pytest.raises(DomainError):
        Alias("lm_a", "Ra", "en")


def test_sanitize_question_normalises_strips_controls_and_bounds_length() -> None:
    assert sanitize_question(None) is None
    assert sanitize_question("   \t\n ") is None
    assert sanitize_question("Who\u200b built\x00 the\u0007 citadel?  ") == "Who built the citadel?"
    assert sanitize_question("Café") == "Café"
    with pytest.raises(DomainError, match="exceeds"):
        sanitize_question("x" * 501)
    assert sanitize_question("x" * 500) == "x" * 500


def test_support_score_is_the_share_of_question_content_tokens_in_the_passage() -> None:
    passage = "The citadel was built by Sultan Qaitbay in 1477 on the ruins of the lighthouse."
    assert support_score("Who built the citadel?", passage) == 1.0
    assert support_score("When did the sultan build the lighthouse?", passage) == pytest.approx(2 / 3)
    assert support_score("How tall are the pyramids?", passage) == 0.0
    assert support_score("the of and", passage) == 0.0
    assert support_level(None) == "unscored" and support_level(0.1) == "weak"
    assert support_level(PARTIAL_SUPPORT) == "partial" and support_level(0.9) == "strong"
