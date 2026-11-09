"""Corpus build use case with a fake fetcher and the retrieval evaluation use case (synthetic, offline)."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from eye_of_ra.application.build_corpus import (
    STATUS_INELIGIBLE,
    STATUS_OK,
    STATUS_UNAVAILABLE,
    build_corpus,
    corpus_metadata,
    sources_for_slice,
)
from eye_of_ra.application.retrieval_eval import evaluate_method, provenance_report, run_questions
from eye_of_ra.domain.aliases import Alias, AliasTable
from eye_of_ra.domain.corpus import (
    SourceDocument,
    SourceIneligibleError,
    SourceKind,
    SourceScope,
    SourceSpec,
    SourceUnavailableError,
)
from eye_of_ra.domain.evidence import TextEvidence
from eye_of_ra.domain.retrieval_metrics import EvalQuestion
from eye_of_ra.domain.slice import SliceLandmark, SliceSpec
from eye_of_ra.domain.text_normalization import tokenize
from tests import fakes

LM = "lm_qaitbay_citadel"
OTHER = "lm_great_sphinx"


def _document(
    key: str, text: str, kind: SourceKind = SourceKind.WIKIPEDIA, aliases: tuple[tuple[str, str], ...] = ()
) -> SourceDocument:
    return SourceDocument(
        title=key,
        doc_id=f"{kind.value}:{key}@1",
        revision_id=1,
        url=f"https://example.invalid/w/index.php?title={key.replace(' ', '_')}&oldid=1",
        text=text,
        license="CC0-1.0" if kind is SourceKind.WIKIDATA else "CC-BY-SA-4.0",
        attribution_text="Synthetic contributors",
        retrieved_at="2026-11-09T00:00:00Z",
        kind=kind,
        aliases=aliases,
    )


class FakeFetcher:
    def __init__(self, documents: dict[str, SourceDocument | Exception]) -> None:
        self._documents = documents
        self.order: list[str] = []

    def fetch(self, source: SourceSpec) -> SourceDocument:
        self.order.append(source.key)
        outcome = self._documents[source.key]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


MAIN = (
    ("The Citadel of Qaitbay is a fortress in Alexandria. " * 6)
    + "\n\n== History ==\n"
    + ("Sultan Qaitbay built the fort in 1477 on the lighthouse ruins. " * 6)
)
GUIDE = (
    "== See ==\nThe Corniche is long.\nThe Fort of Qaitbey opens daily 9AM-8PM and costs LE60.\n"
    "== Sleep ==\nHotels line the sea.\n"
)


def _sources() -> list[SourceSpec]:
    return [
        SourceSpec(SourceKind.WIKIPEDIA, "Citadel of Qaitbay", LM),
        SourceSpec(SourceKind.WIKIVOYAGE, "Alexandria", LM, SourceScope.MENTION),
        SourceSpec(SourceKind.WIKIDATA, "Q1938065", LM),
        SourceSpec(SourceKind.WIKIPEDIA, "Lost Page", LM, SourceScope.MENTION),
        SourceSpec(SourceKind.WIKIPEDIA, "Closed Wiki", LM),
    ]


def test_build_fetches_structured_sources_first_records_failures_and_never_substitutes() -> None:
    fetcher = FakeFetcher(
        {
            "wikipedia:Citadel of Qaitbay": _document("Citadel of Qaitbay", MAIN),
            "wikivoyage:Alexandria": _document("Alexandria", GUIDE, SourceKind.WIKIVOYAGE),
            "wikidata:Q1938065": _document(
                "Q1938065", "Wikidata records the height of the citadel as 17 metres.", SourceKind.WIKIDATA,
                aliases=(("Fort of Qaitbey", "en"), ("Q", "en")),
            ),
            "wikipedia:Lost Page": SourceUnavailableError("page not found"),
            "wikipedia:Closed Wiki": SourceIneligibleError("license not admissible"),
        }
    )  # fmt: skip
    base = AliasTable([Alias(LM, "Citadel of Qaitbay", "en"), Alias(OTHER, "Great Sphinx", "en")])
    build = build_corpus("slice-test", _sources(), fetcher, base)
    assert fetcher.order[0] == "wikidata:Q1938065"  # aliases arrive before mention documents are selected
    statuses = {status.source.key: status.status for status in build.statuses}
    assert statuses["wikipedia:Lost Page"] == STATUS_UNAVAILABLE
    assert statuses["wikipedia:Closed Wiki"] == STATUS_INELIGIBLE
    assert statuses["wikivoyage:Alexandria"] == STATUS_OK
    assert {status.source.key for status in build.unavailable} == {
        "wikipedia:Lost Page",
        "wikipedia:Closed Wiki",
    }
    guide_chunks = [chunk for chunk in build.chunks if chunk.kind == "wikivoyage"]
    assert (
        len(guide_chunks) == 1 and "9AM-8PM" in guide_chunks[0].text and "Hotels" not in guide_chunks[0].text
    )
    assert build.aliases.for_landmark(LM) == ("Citadel of Qaitbay", "Fort of Qaitbey")  # "Q" is too short
    assert all(chunk.landmark_id == LM for chunk in build.chunks)
    meta = corpus_metadata(build)
    assert meta["slice_id"] == "slice-test" and meta["chunk_count"] == len(build.chunks)
    assert {doc["kind"] for doc in meta["documents"]} == {"wikipedia", "wikivoyage", "wikidata"}
    assert all(doc["landmark_id"] == LM and doc["revision_id"] == 1 for doc in meta["documents"])
    assert len(meta["unavailable_sources"]) == 2 and meta["unavailable_sources"][0]["error"]
    assert set(meta["licenses"]) == {"CC-BY-SA-4.0", "CC0-1.0"} and meta["scopes"]["mention"] == 1
    assert meta["duplicates"] == [] and isinstance(meta["conflicts"], list)


def test_sources_for_slice_falls_back_to_the_wikipedia_title() -> None:
    spec = SliceSpec(
        slice_id="slice-test",
        dataset_version="0.0.1",
        seed=1,
        per_identity_target=10,
        landmarks=(
            SliceLandmark(LM, ("Category:A",), "Citadel of Qaitbay", "r"),
            SliceLandmark(OTHER, ("Category:B",), "Great Sphinx of Giza", "r"),
        ),
        distractors=(),
        ambiguous=(),
        title_exclusions=(),
        min_year=2000,
        min_side_px=100,
    )
    catalogue = {LM: [SourceSpec(SourceKind.WIKIDATA, "Q1", LM)]}
    sources = sources_for_slice(spec, catalogue)
    assert [s.key for s in sources] == ["wikidata:Q1", "wikipedia:Great Sphinx of Giza"]
    assert sources[1].scope is SourceScope.LANDMARK


CHUNKS = [
    fakes.chunk(LM, 0, "The Citadel of Qaitbay was built in 1477 by Sultan Qaitbay on the lighthouse site."),
    fakes.chunk(LM, 1, "The citadel is open daily and houses a maritime museum."),
    fakes.chunk(OTHER, 0, "The Great Sphinx was carved from limestone bedrock around 2500 BC."),
]
QUESTIONS = [
    EvalQuestion("q1", "Who built the Citadel of Qaitbay?", LM, (CHUNKS[0].chunk_id,), "history"),
    EvalQuestion("q2", "What does the citadel house today?", LM, (CHUNKS[1].chunk_id,), "visitor"),
    EvalQuestion("q3", "What is the ticket price?", LM, (), "unsupported", expected="abstain"),
    EvalQuestion("q4", "When was the Sphinx carved?", OTHER, (CHUNKS[2].chunk_id,), "history"),
]


class _Retriever:
    def search(self, query: str, landmark_ids: Sequence[str], k: int) -> list[TextEvidence]:
        tokens = set(tokenize(query))
        hits = [
            c.as_evidence(1.0)
            for c in CHUNKS
            if c.landmark_id in landmark_ids and tokens & set(tokenize(c.text))
        ]
        return hits[:k]

    def overview(self, landmark_id: str, k: int) -> list[TextEvidence]:
        return [c.as_evidence(0.0) for c in CHUNKS if c.landmark_id == landmark_id][:k]


def test_run_questions_modes_filter_landmarks_and_abstain_on_weak_support() -> None:
    retriever = _Retriever()
    aliases = AliasTable([Alias(LM, "Citadel of Qaitbay", "en"), Alias(OTHER, "Sphinx", "en")])
    oracle = run_questions(QUESTIONS, retriever, mode="oracle", landmark_ids=[LM, OTHER], k=5)
    assert [o.filter_landmark_ids for o in oracle[:2]] == [(LM,), (LM,)]
    assert oracle[0].ranked_chunk_ids[0] == CHUNKS[0].chunk_id and not oracle[0].abstained
    assert all(landmark == LM for landmark in oracle[0].ranked_landmark_ids)
    assert oracle[2].abstained  # "ticket price" matches nothing
    detected = run_questions(
        QUESTIONS, retriever, mode="detected", landmark_ids=[LM, OTHER], aliases=aliases, k=5
    )
    assert detected[0].filter_landmark_ids == (LM,) and detected[3].filter_landmark_ids == (OTHER,)
    assert detected[1].filter_landmark_ids == (LM, OTHER)  # no alias named -> every landmark
    unfiltered = run_questions(QUESTIONS, retriever, mode="unfiltered", landmark_ids=[LM, OTHER], k=5)
    assert all(o.filter_landmark_ids == (LM, OTHER) for o in unfiltered)
    predicted = run_questions(
        QUESTIONS, retriever, mode="predicted", landmark_ids=[LM, OTHER], k=5,
        predictions={LM: [LM, None, OTHER], OTHER: [OTHER]},
    )  # fmt: skip
    ids = [o.question_id for o in predicted]
    assert ids == ["q1#0", "q1#1", "q1#2", "q2#0", "q2#1", "q2#2", "q3#0", "q3#1", "q3#2", "q4#0"]
    assert predicted[1].abstained and predicted[1].extra == {"unknown": True}
    assert predicted[2].filter_landmark_ids == (OTHER,) and predicted[2].ranked_chunk_ids == ()
    with pytest.raises(ValueError, match="unknown mode"):
        run_questions(QUESTIONS, retriever, mode="magic", landmark_ids=[LM])
    with pytest.raises(ValueError, match="alias table"):
        run_questions(QUESTIONS, retriever, mode="detected", landmark_ids=[LM])
    with pytest.raises(ValueError, match="predictions"):
        run_questions(QUESTIONS, retriever, mode="predicted", landmark_ids=[LM])


def test_evaluate_method_reports_provenance_misses_and_wrong_non_abstentions() -> None:
    retriever = _Retriever()
    outcomes = run_questions(QUESTIONS, retriever, mode="oracle", landmark_ids=[LM, OTHER], k=5)
    chunks_by_id = {c.chunk_id: c for c in CHUNKS}
    documents = {c.doc_id: {"doc_id": c.doc_id, "revision_id": 1} for c in CHUNKS}
    result = evaluate_method("fake", "oracle", QUESTIONS, outcomes, 5, chunks_by_id, documents)
    assert result["method"] == "fake" and result["mode"] == "oracle"
    assert result["recall@5"]["mean"] == 1.0 and result["provenance"]["valid_fraction"] == 1.0
    assert result["missed_question_ids"] == [] and result["abstain_question_ids_not_abstained"] == []
    assert result["true_abstentions"] == {"count": 1, "of": 1}
    sweep = result["abstention_sweep"]
    assert set(sweep) == {"0.3", "0.4", "0.5", "0.6", "0.7", "0.8"}
    assert sweep["0.3"]["true_abstentions"] == {"count": 1, "of": 1}
    assert sweep["0.8"]["false_abstentions"]["of"] == 3
    broken = provenance_report(outcomes, chunks_by_id, {})
    assert broken["valid_fraction"] < 1.0 and broken["failures"][0]["reason"].startswith("document")
    missing_chunk = provenance_report(outcomes, {}, documents)
    assert all(f["reason"] == "chunk id not in corpus" for f in missing_chunk["failures"])
    assert provenance_report([], chunks_by_id, documents) == {
        "passages_checked": 0,
        "failures": [],
        "valid_fraction": 0.0,
    }
