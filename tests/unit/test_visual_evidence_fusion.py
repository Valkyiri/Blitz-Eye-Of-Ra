"""Visual evidence selection and fusion rules (Milestone 7): diversity, near-duplicate suppression, validity
checks, site hints, related-landmark annotation and the uncertainty sentence. All inputs are synthetic."""

from __future__ import annotations

import dataclasses

import pytest

from eye_of_ra.domain.aliases import Alias, AliasTable
from eye_of_ra.domain.answers import compose_answer, verify_citations
from eye_of_ra.domain.corpus import CorpusChunk
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.evidence import EvidencePack, ImageEvidence, SiteHint
from eye_of_ra.domain.fusion import (
    LOW_CONFIDENCE_IDENTIFICATION,
    annotate_related_landmarks,
    confidence_flags,
    hypotheses_by_site,
    quotable,
    site_hint_for,
)
from eye_of_ra.domain.recognition import GalleryHit, Hypothesis, Identified, Unknown, UnknownReason
from eye_of_ra.domain.records import ViewType
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.domain.visual_evidence import (
    GROUP_CAP_RELAXED,
    INVALID_IMAGE_METADATA,
    NEAR_DUPLICATES_SUPPRESSED,
    STALE_GALLERY_REFERENCE,
    VISUAL_EVIDENCE_SINGLE_GROUP,
    WEAK_VISUAL_EVIDENCE,
    FusionPolicy,
    GalleryProvenance,
    hamming_distance,
    select_visual_evidence,
)
from tests import fakes

LM = "lm_qaitbay_citadel"


def _prov(image_id: str, group: str, phash: str | None = None, landmark: str = LM) -> GalleryProvenance:
    return GalleryProvenance(
        image_id,
        landmark,
        ViewType.FACADE,
        "https://example.invalid/" + image_id,
        "CC0-1.0",
        None,
        group,
        phash,
    )


def _hits(*ids: str, landmark: str = LM, start: float = 0.95) -> list[GalleryHit]:
    return [GalleryHit(image_id, landmark, round(start - 0.01 * i, 4)) for i, image_id in enumerate(ids)]


def test_hamming_distance_handles_hex_hashes_and_garbage() -> None:
    assert hamming_distance("ff", "ff") == 0 and hamming_distance("0f", "f0") == 8
    assert hamming_distance("zz", "00") is None and hamming_distance("1" * 17, "0") is None


def test_baseline_keeps_rank_order_and_only_validity_checks() -> None:
    provenance = {f"img_{i}": _prov(f"img_{i}", "g1") for i in range(6)}
    hits = _hits("img_0", "img_1", "img_2", "img_3", "img_4", "img_5") + _hits("img_x", landmark="lm_other")
    selection = select_visual_evidence(hits, LM, provenance, 5, policy=FusionPolicy.BASELINE)
    assert [e.image_id for e in selection.evidence] == ["img_0", "img_1", "img_2", "img_3", "img_4"]
    assert [e.rank for e in selection.evidence] == [1, 2, 3, 4, 5]
    assert selection.flags == frozenset() and selection.suppressed == ()
    assert all(e.source_group_id == "g1" for e in selection.evidence)


def test_diverse_caps_photographers_then_relaxes_the_cap_when_needed() -> None:
    provenance = {
        "a1": _prov("a1", "ga"), "a2": _prov("a2", "ga"), "a3": _prov("a3", "ga"),
        "b1": _prov("b1", "gb"), "c1": _prov("c1", "gc"),
    }  # fmt: skip
    hits = _hits("a1", "a2", "a3", "b1", "c1")
    selection = select_visual_evidence(hits, LM, provenance, 4, max_per_group=2)
    assert [e.image_id for e in selection.evidence] == ["a1", "a2", "b1", "c1"]  # third ga image skipped
    assert selection.distinct_groups == 3 and GROUP_CAP_RELAXED not in selection.flags
    relaxed = select_visual_evidence(hits, LM, provenance, 5, max_per_group=2)
    assert [e.image_id for e in relaxed.evidence] == ["a1", "a2", "a3", "b1", "c1"]  # rank order restored
    assert GROUP_CAP_RELAXED in relaxed.flags


def test_diverse_suppresses_near_duplicates_by_hash_and_by_embedding() -> None:
    provenance = {
        "p1": _prov("p1", "ga", phash="ffffffffffffffff"),
        "p2": _prov("p2", "gb", phash="fffffffffffffff0"),  # 4 bits away from p1
        "p3": _prov("p3", "gc", phash="0000000000000000"),
        "p4": _prov("p4", "gd", phash="00000000ffffffff"),
    }
    vectors = {"p1": (1.0, 0.0), "p2": (0.0, 1.0), "p3": (1.0, 0.0), "p4": (0.0, 1.0)}
    selection = select_visual_evidence(_hits("p1", "p2", "p3", "p4"), LM, provenance, 5, vectors=vectors)
    assert [e.image_id for e in selection.evidence] == ["p1", "p4"]
    reasons = {(s.image_id, s.duplicate_of, s.reason) for s in selection.suppressed}
    assert reasons == {("p2", "p1", "phash"), ("p3", "p1", "cosine")}
    assert NEAR_DUPLICATES_SUPPRESSED in selection.flags
    assert WEAK_VISUAL_EVIDENCE not in selection.flags  # two photographs remain


def test_stale_and_invalid_gallery_references_are_skipped_and_flagged() -> None:
    provenance = {"ok1": _prov("ok1", "ga"), "ok2": _prov("ok2", "gb")}
    hits = _hits("stale", "bad", "ok1", "ok2")
    selection = select_visual_evidence(hits, LM, provenance, 5, excluded_ids={"bad": "invalid source_url"})
    assert [e.image_id for e in selection.evidence] == ["ok1", "ok2"]
    assert selection.stale_ids == ("stale",) and selection.invalid_ids == ("bad",)
    assert {STALE_GALLERY_REFERENCE, INVALID_IMAGE_METADATA} <= selection.flags
    assert [e.rank for e in selection.evidence] == [3, 4]  # rank counts every hit of the landmark


def test_weak_and_single_group_evidence_is_flagged() -> None:
    provenance = {"only": _prov("only", "ga")}
    weak = select_visual_evidence(_hits("only"), LM, provenance, 5)
    assert {WEAK_VISUAL_EVIDENCE, VISUAL_EVIDENCE_SINGLE_GROUP} <= weak.flags
    assert select_visual_evidence([], LM, provenance, 5).evidence == ()
    assert WEAK_VISUAL_EVIDENCE in select_visual_evidence([], LM, provenance, 5).flags


def _hypothesis(landmark: str, site: str, score: float) -> Hypothesis:
    return Hypothesis(landmark, site, score, 0.0)


def test_site_hint_only_for_low_margin_abstentions_within_one_site() -> None:
    giza = (
        _hypothesis("lm_great_sphinx", "site_giza", 0.80),
        _hypothesis("lm_khafre_pyramid", "site_giza", 0.78),
        _hypothesis("lm_qaitbay_citadel", "site_qaitbay", 0.40),
    )
    hint = site_hint_for(Unknown(UnknownReason.LOW_MARGIN, giza), min_margin=0.1)
    assert hint is not None and hint.site_id == "site_giza"
    assert [c.landmark_id for c in hint.candidates] == ["lm_great_sphinx", "lm_khafre_pyramid"]
    assert site_hint_for(Unknown(UnknownReason.LOW_SIMILARITY, giza), 0.1) is None
    mixed = (
        _hypothesis("lm_great_sphinx", "site_giza", 0.80),
        _hypothesis("lm_qaitbay_citadel", "site_q", 0.79),
    )
    assert site_hint_for(Unknown(UnknownReason.LOW_MARGIN, mixed), 0.1) is None
    assert site_hint_for(Unknown(UnknownReason.LOW_MARGIN, giza[:1]), 0.1) is None
    assert site_hint_for(Identified(giza[:1], 0.5), 0.1) is None
    with pytest.raises(DomainError):
        SiteHint("site_giza", giza[:1], UnknownReason.LOW_MARGIN)
    with pytest.raises(DomainError):
        SiteHint("site_giza", (giza[0], giza[2]), UnknownReason.LOW_MARGIN)
    assert hypotheses_by_site(Unknown(UnknownReason.LOW_MARGIN, giza), {}) == {
        "site_giza": ["lm_great_sphinx", "lm_khafre_pyramid"],
        "site_qaitbay": ["lm_qaitbay_citadel"],
    }


def test_evidence_pack_invariants_keep_abstentions_empty() -> None:
    decision = Unknown(UnknownReason.LOW_SIMILARITY)
    with pytest.raises(DomainError, match="cannot carry evidence"):
        EvidencePack(decision, (), (fakes.chunk(LM, 0, "text").as_evidence(1.0),))
    hint = SiteHint("s", (_hypothesis("a", "s", 0.9), _hypothesis("b", "s", 0.85)), UnknownReason.LOW_MARGIN)
    with pytest.raises(DomainError, match="only accompanies"):
        EvidencePack(Identified((_hypothesis("a", "s", 0.9),), 0.5), (), (), site_hint=hint)
    with pytest.raises(DomainError, match="rank"):
        ImageEvidence("img_x", LM, 0.9, ViewType.FACADE, "https://example.invalid/x", "CC0-1.0", rank=0)


def test_related_landmark_annotation_follows_scope_and_self_mention(registry: LandmarkRegistry) -> None:
    aliases = AliasTable.from_registry(registry)
    own = CorpusChunk(
        "chk_own", "wiki:H@1", "lm_hatshepsut_temple", 0,
        "The Temple of Hatshepsut faced the Great Sphinx across the river, says this synthetic text.",
        "https://example.invalid/h", "CC-BY-SA-4.0", "A",
    )  # fmt: skip
    contextual = CorpusChunk(
        "chk_ctx", "wiki:H@1", "lm_hatshepsut_temple", 1,
        "The procession passed the Great Sphinx and ended here.",
        "https://example.invalid/h", "CC-BY-SA-4.0", "A",
    )  # fmt: skip
    mention = CorpusChunk(
        "chk_men", "wiki:D@1", "lm_hatshepsut_temple", 0,
        "The Temple of Hatshepsut lies beside the Pyramid of Khafre in this guide's listing.",
        "https://example.invalid/d", "CC-BY-SA-4.0", "A", scope="mention",
    )  # fmt: skip
    annotated = annotate_related_landmarks(
        [c.as_evidence(1.0) for c in (own, contextual, mention)], "lm_hatshepsut_temple", aliases
    )
    assert annotated[0].related_landmark_ids == ()  # names itself in a landmark-scoped document
    assert annotated[1].related_landmark_ids == ("lm_great_sphinx",)  # does not name itself
    assert annotated[2].related_landmark_ids == ("lm_khafre_pyramid",)  # mention scope
    assert quotable(annotated[0]) and not quotable(annotated[1])
    assert quotable(annotated[1], asked_about=["lm_great_sphinx"])
    assert annotate_related_landmarks(annotated, "lm_hatshepsut_temple", None) == annotated


def test_confidence_flags_threshold() -> None:
    low = Identified((_hypothesis(LM, "site_qaitbay", 0.7),), confidence=0.3)
    high = Identified((_hypothesis(LM, "site_qaitbay", 0.9),), confidence=0.8)
    assert confidence_flags(low) == {LOW_CONFIDENCE_IDENTIFICATION} and confidence_flags(high) == frozenset()


def test_answer_states_confidence_and_photographers_and_skips_related_passages(
    registry: LandmarkRegistry,
) -> None:
    decision = Identified((Hypothesis(LM, "site_qaitbay", 0.92, 0.35),), confidence=0.35)
    visual = tuple(
        ImageEvidence(
            f"img_{i}",
            LM,
            sim,
            ViewType.FACADE,
            f"https://example.invalid/{i}",
            "CC0-1.0",
            source_group_id=g,
            rank=r,
        )
        for i, sim, g, r in ((1, 0.92, "g1", 1), (2, 0.90, "g2", 3))
    )
    related = dataclasses.replace(
        fakes.chunk(LM, 0, "The Lighthouse of Alexandria stood here before the citadel.").as_evidence(
            1.0, support=1.0
        ),
        related_landmark_ids=("lm_pharos_lighthouse",),
    )
    plain = fakes.chunk(LM, 1, "The citadel was built in 1477 by Sultan Qaitbay.").as_evidence(
        1.0, support=1.0
    )
    pack = EvidencePack(decision, visual, (related, plain))
    answer = compose_answer(pack, registry, question="Who built the citadel?")
    assert answer.sentences[1].startswith("The calibrated recognition confidence is 0.35")
    assert "2 reference photographs by 2 photographers" in answer.sentences[1]
    assert answer.sentences[1].endswith("[V1][V2].")
    quoted = list(answer.sentences[2:])
    assert len(quoted) == 1 and "1477" in quoted[0] and "Lighthouse" not in quoted[0]
    assert verify_citations(answer, pack) == []
    asked = compose_answer(
        pack, registry, question="Was the lighthouse here?", asked_landmarks=["lm_pharos_lighthouse"]
    )
    assert any("Lighthouse" in s for s in asked.sentences)


def test_site_hint_appears_in_the_abstention_reason(registry: LandmarkRegistry) -> None:
    candidates = (
        Hypothesis("lm_great_sphinx", "site_giza_necropolis", 0.8, 0.0),
        Hypothesis("lm_khafre_pyramid", "site_giza_necropolis", 0.79, 0.0),
    )
    decision = Unknown(UnknownReason.LOW_MARGIN, candidates)
    pack = EvidencePack(
        decision, (), (), site_hint=SiteHint("site_giza_necropolis", candidates, decision.reason)
    )
    answer = compose_answer(pack, registry)
    assert answer.abstained and "Giza Necropolis" in (answer.abstain_reason or "")
    assert "Great Sphinx of Giza" in (answer.abstain_reason or "") and "Pyramid of Khafre" in (
        answer.abstain_reason or ""
    )
    assert answer.sentences == () and verify_citations(answer, pack) == []
    unaliased = Alias("lm_x", "Nothing", "en")
    assert unaliased.landmark_id == "lm_x"
