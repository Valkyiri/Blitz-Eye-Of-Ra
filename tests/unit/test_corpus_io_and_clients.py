"""On-disk corpus validation (fail closed), source catalogue, question-set loading and the MediaWiki and
Wikidata clients against a mock HTTP transport. Everything here is SYNTHETIC; no request leaves the
process."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from eye_of_ra.adapters.corpus import (
    CorpusError,
    MediaWikiTextClient,
    WikidataClient,
    load_source_catalogue,
    read_aliases,
    read_conflicts,
    read_corpus,
    read_corpus_metadata,
    write_corpus,
)
from eye_of_ra.adapters.question_set import QuestionSetError, load_question_set, question_set_digest
from eye_of_ra.domain.aliases import Alias, AliasTable
from eye_of_ra.domain.corpus import (
    CorpusChunk,
    SourceIneligibleError,
    SourceKind,
    SourceScope,
    SourceSpec,
    SourceUnavailableError,
)
from tests import fakes

RIGHTS_CC_BY_SA = {
    "query": {
        "rightsinfo": {
            "url": "https://creativecommons.org/licenses/by-sa/4.0/deed.en",
            "text": "Creative Commons Attribution-Share Alike 4.0",
        }
    }
}
RIGHTS_CC0 = {
    "query": {
        "rightsinfo": {
            "url": "https://www.wikidata.org/wiki/Wikidata:Copyright",
            "text": (
                "All structured data from the main and property namespace is available under the CC0 License"
            ),
        }
    }
}


def _write_lines(directory: Path, records: list[dict[str, Any]]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "chunks.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8"
    )


def _record(**overrides: Any) -> dict[str, Any]:
    base = {
        "chunk_id": "chk_000000000001",
        "doc_id": "wiki:Synthetic@1",
        "landmark_id": "lm_x",
        "position": 0,
        "text": "A synthetic passage about a temple.",
        "source_url": "https://example.invalid/w/index.php?title=Synthetic&oldid=1",
        "license": "CC-BY-SA-4.0",
        "attribution_text": "Synthetic contributors, CC BY-SA 4.0",
    }
    base.update(overrides)
    return base


def test_corpus_round_trip_keeps_new_fields_and_old_records_load_with_defaults(tmp_path: Path) -> None:
    chunk = CorpusChunk(
        "chk_abcdefabcdef", "wikivoyage:Guide@3", "lm_x", 2, "Guide text.", "https://example.invalid/g",
        "CC-BY-SA-4.0", "Guide contributors, CC BY-SA 4.0", section="See", scope="mention", kind="wikivoyage",
    )  # fmt: skip
    aliases = AliasTable([Alias("lm_x", "Synthetic Temple", "en")])
    meta = {"slice_id": "slice-test", "documents": [{"doc_id": "wikivoyage:Guide@3", "revision_id": 3}]}
    write_corpus(tmp_path, [chunk], meta, aliases)
    assert read_corpus(tmp_path) == [chunk]
    assert read_corpus_metadata(tmp_path)["slice_id"] == "slice-test"
    loaded = read_aliases(tmp_path)
    assert loaded is not None and loaded.for_landmark("lm_x") == ("Synthetic Temple",)
    assert (tmp_path / "chunks.jsonl").read_bytes().count(b"\r") == 0
    _write_lines(tmp_path / "old", [_record()])
    old = read_corpus(tmp_path / "old")
    assert old[0].section == "Lead" and old[0].scope == "landmark" and old[0].kind == "wikipedia"
    assert read_aliases(tmp_path / "old") is None


@pytest.mark.parametrize(
    ("records", "message"),
    [
        ([_record(text="")], "non-empty"),
        ([_record(text="bad\x07control")], "control characters"),
        ([_record(source_url="not a url")], "invalid source_url"),
        ([_record(source_url="ftp://example.invalid/x")], "http"),
        ([_record(license="CC-BY-NC-4.0")], "not admissible"),
        ([_record(license="All rights reserved")], "not admissible"),
        ([_record(extra="field")], "unknown keys"),
        ([_record(), _record()], "duplicate chunk id"),
        ([_record(position=-1)], "position"),
    ],
)
def test_read_corpus_fails_closed(tmp_path: Path, records: list[dict[str, Any]], message: str) -> None:
    _write_lines(tmp_path, records)
    with pytest.raises(CorpusError, match=message):
        read_corpus(tmp_path)


def test_read_corpus_reports_missing_and_malformed_files(tmp_path: Path) -> None:
    with pytest.raises(CorpusError, match="missing"):
        read_corpus(tmp_path)
    (tmp_path / "chunks.jsonl").write_text('{"chunk_id": \n', encoding="utf-8")
    with pytest.raises(CorpusError, match="malformed JSON"):
        read_corpus(tmp_path)
    with pytest.raises(CorpusError, match="metadata"):
        read_corpus_metadata(tmp_path)
    (tmp_path / "aliases.json").write_text("{}", encoding="utf-8")
    with pytest.raises(CorpusError, match="list"):
        read_aliases(tmp_path)


def test_conflicts_round_trip_through_metadata() -> None:
    meta = {
        "conflicts": [
            {
                "landmark_id": "lm_x",
                "attribute": "height",
                "claims": [
                    {"chunk_id": "chk_a", "value": 20.0, "unit": "m", "snippet": "20 m high"},
                    {"chunk_id": "chk_b", "value": 25.0, "unit": "m"},
                ],
            }
        ]
    }
    conflicts = read_conflicts(meta)
    assert len(conflicts) == 1 and conflicts[0].chunk_ids == {"chk_a", "chk_b"} and conflicts[0].spread == 5.0
    with pytest.raises(CorpusError):
        read_conflicts({"conflicts": [{"landmark_id": "lm_x"}]})


def test_source_catalogue_loads_scopes_and_rejects_bad_entries(tmp_path: Path) -> None:
    path = tmp_path / "sources.json"
    path.write_text(
        json.dumps(
            {
                "landmarks": {
                    "lm_x": [
                        {"kind": "wikidata", "locator": "Q1"},
                        {"kind": "wikivoyage", "locator": "City/District", "scope": "mention", "note": "n"},
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    catalogue = load_source_catalogue(path)
    assert [s.key for s in catalogue["lm_x"]] == ["wikidata:Q1", "wikivoyage:City/District"]
    assert (
        catalogue["lm_x"][1].scope is SourceScope.MENTION
        and catalogue["lm_x"][0].scope is SourceScope.LANDMARK
    )
    path.write_text(json.dumps({"landmarks": {"lm_x": [{"kind": "blog", "locator": "x"}]}}), encoding="utf-8")
    with pytest.raises(CorpusError, match="invalid entry"):
        load_source_catalogue(path)
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(CorpusError, match="landmarks"):
        load_source_catalogue(path)


def test_question_set_loader_validates_structure(tmp_path: Path) -> None:
    path = tmp_path / "questions.json"
    answer = {
        "question_id": "q1", "question": "Who built it?", "landmark_id": "lm_x", "gold_chunk_ids": ["chk_a"],
        "category": "history", "expected": "answer",
    }  # fmt: skip
    abstain = {
        "question_id": "q2", "question": "Ticket price?", "landmark_id": "lm_x", "gold_chunk_ids": [],
        "category": "visitor", "expected": "abstain", "notes": "not in corpus",
    }  # fmt: skip
    path.write_text(json.dumps({"version": "q-test", "questions": [answer, abstain]}), encoding="utf-8")
    header, questions = load_question_set(path)
    assert header == {"version": "q-test"} and [q.question_id for q in questions] == ["q1", "q2"]
    assert len(question_set_digest(path)) == 64
    for broken, message in [
        ([answer, answer], "duplicate"),
        ([{**answer, "surprise": 1}], "unknown"),
        ([{**abstain, "gold_chunk_ids": ["chk_a"]}], "abstain"),
        ([{**answer, "gold_chunk_ids": "chk_a"}], "list of strings"),
        ("not a list", "questions"),
    ]:
        path.write_text(json.dumps({"questions": broken}), encoding="utf-8")
        with pytest.raises(QuestionSetError, match=message):
            load_question_set(path)
    with pytest.raises(QuestionSetError, match="cannot read"):
        load_question_set(tmp_path / "missing.json")


def _mediawiki_transport(
    pages: dict[str, dict[str, Any]], rights: dict[str, Any], status: int = 200
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        if status != 200:
            return httpx.Response(status, json={})
        if params.get("meta") == "siteinfo":
            return httpx.Response(200, json=rights)
        page = pages.get(params.get("titles", ""))
        if page is None:
            return httpx.Response(
                200, json={"query": {"pages": [{"title": params.get("titles"), "missing": True}]}}
            )
        return httpx.Response(200, json={"query": {"pages": [page]}})

    return httpx.MockTransport(handler)


def _client(transport: httpx.MockTransport) -> httpx.Client:
    return httpx.Client(transport=transport, headers={"User-Agent": "synthetic-test"})


def test_mediawiki_client_pins_revision_and_takes_the_license_from_the_rights_declaration() -> None:
    pages = {
        "Synthetic Temple": {
            "title": "Synthetic temple",
            "revisions": [{"revid": 123}],
            "extract": "Lead paragraph.\n\n== History ==\nBuilt long ago.",
        }
    }
    client = MediaWikiTextClient(
        SourceKind.WIKIVOYAGE,
        "ua",
        delay_seconds=0,
        client=_client(_mediawiki_transport(pages, RIGHTS_CC_BY_SA)),
    )
    document = client.fetch(SourceSpec(SourceKind.WIKIVOYAGE, "Synthetic Temple", "lm_x"))
    assert document.doc_id == "wikivoyage:Synthetic temple@123" and document.revision_id == 123
    assert document.url == "https://en.wikivoyage.org/w/index.php?title=Synthetic_temple&oldid=123"
    assert document.license == "CC-BY-SA-4.0" and document.license_url.endswith("/by-sa/4.0/")
    assert (
        document.attribution_text.endswith("revision 123, CC BY-SA 4.0")
        and document.publisher == "Wikivoyage"
    )
    assert document.kind is SourceKind.WIKIVOYAGE and "History" in document.text
    assert client.current_revision("Synthetic Temple") == 123
    with pytest.raises(ValueError, match="cannot fetch"):
        client.fetch(SourceSpec(SourceKind.WIKIPEDIA, "Synthetic Temple", "lm_x"))


def test_mediawiki_client_fails_closed_on_unknown_license_missing_pages_and_errors() -> None:
    pages = {"Empty": {"title": "Empty", "revisions": [{"revid": 5}], "extract": "  "}}
    unknown_rights = {"query": {"rightsinfo": {"url": "https://example.invalid/licence", "text": "Custom"}}}
    client = MediaWikiTextClient(
        SourceKind.WIKIPEDIA,
        "ua",
        delay_seconds=0,
        client=_client(_mediawiki_transport(pages, unknown_rights)),
    )
    with pytest.raises(SourceIneligibleError, match="not in the table"):
        client.fetch(SourceSpec(SourceKind.WIKIPEDIA, "Empty", "lm_x"))
    ok_client = MediaWikiTextClient(
        SourceKind.WIKIPEDIA,
        "ua",
        delay_seconds=0,
        client=_client(_mediawiki_transport(pages, RIGHTS_CC_BY_SA)),
    )
    with pytest.raises(SourceUnavailableError, match="no plain-text extract"):
        ok_client.fetch(SourceSpec(SourceKind.WIKIPEDIA, "Empty", "lm_x"))
    with pytest.raises(SourceUnavailableError, match="not found"):
        ok_client.fetch(SourceSpec(SourceKind.WIKIPEDIA, "Missing", "lm_x"))
    failing = MediaWikiTextClient(
        SourceKind.WIKIPEDIA,
        "ua",
        delay_seconds=0,
        client=_client(_mediawiki_transport({}, RIGHTS_CC_BY_SA, 503)),
    )
    with pytest.raises(SourceUnavailableError, match="HTTPStatusError"):
        failing.fetch(SourceSpec(SourceKind.WIKIPEDIA, "Empty", "lm_x"))
    with pytest.raises(ValueError, match="not a MediaWiki"):
        MediaWikiTextClient(
            SourceKind.WIKIDATA, "ua", client=_client(_mediawiki_transport({}, RIGHTS_CC_BY_SA))
        )


def _wikidata_transport(entity: dict[str, Any] | None, rights: dict[str, Any]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        if params.get("meta") == "siteinfo":
            return httpx.Response(200, json=rights)
        ids = params.get("ids", "").split("|")
        if params.get("props") == "labels":
            return httpx.Response(
                200, json={"entities": {qid: {"labels": {"en": {"value": f"Label {qid}"}}} for qid in ids}}
            )
        if entity is None or ids != [entity["id"]]:
            return httpx.Response(200, json={"entities": {ids[0]: {"id": ids[0], "missing": ""}}})
        return httpx.Response(200, json={"entities": {entity["id"]: entity}})

    return httpx.MockTransport(handler)


def _entity() -> dict[str, Any]:
    def snak(kind: str, value: dict[str, Any]) -> dict[str, Any]:
        return {"mainsnak": {"datavalue": {"type": kind, "value": value}}}

    def quantity(amount: str, unit: str = "http://www.wikidata.org/entity/Q11573") -> dict[str, Any]:
        return snak("quantity", {"amount": amount, "unit": unit})

    return {
        "id": "Q999",
        "lastrevid": 777,
        "labels": {"en": {"value": "Synthetic Sphinx"}, "ar": {"value": "تمثال تجريبي"}},
        "descriptions": {"en": {"value": "synthetic monument"}},
        "aliases": {"en": [{"value": "Test Sphinx"}], "ar": [{"value": "ابو الهول التجريبي"}]},
        "claims": {
            "P2048": [quantity("+20.2")],
            "P571": [snak("time", {"time": "-1274-00-00T00:00:00Z", "precision": 9})],
            "P131": [snak("wikibase-entityid", {"id": "Q81788"})],
            "P625": [snak("globecoordinate", {"latitude": 29.975, "longitude": 31.1377})],
            "P88": [snak("time", {"time": "-2500-00-00T00:00:00Z", "precision": 7})],
        },
    }  # fmt: skip


def test_wikidata_client_renders_statements_as_attributed_sentences_with_aliases() -> None:
    client = WikidataClient("ua", delay_seconds=0, client=_client(_wikidata_transport(_entity(), RIGHTS_CC0)))
    document = client.fetch(SourceSpec(SourceKind.WIKIDATA, "Q999", "lm_x"))
    assert document.doc_id == "wikidata:Q999@777" and document.license == "CC0-1.0"
    assert document.url == "https://www.wikidata.org/w/index.php?title=Q999&oldid=777"
    assert "height of Synthetic Sphinx (Q999) as 20.2 metres" in document.text
    assert "inception of Synthetic Sphinx (Q999) as 1274 BCE" in document.text
    assert "is located in Label Q81788" in document.text and "29.97500, 31.13770" in document.text
    assert "the 25th century BCE" in document.text
    assert ("Synthetic Sphinx", "en") in document.aliases and ("ابو الهول التجريبي", "ar") in document.aliases
    assert (
        document.attribution_text.endswith("revision 777, CC0 1.0") and document.kind is SourceKind.WIKIDATA
    )
    with pytest.raises(ValueError, match="only fetches wikidata"):
        client.fetch(SourceSpec(SourceKind.WIKIPEDIA, "Q999", "lm_x"))


def test_wikidata_client_fails_closed_without_cc0_and_on_missing_entities() -> None:
    bad_rights = {"query": {"rightsinfo": {"text": "All rights reserved"}}}
    with pytest.raises(SourceIneligibleError, match="CC0"):
        WikidataClient(
            "ua", delay_seconds=0, client=_client(_wikidata_transport(_entity(), bad_rights))
        ).fetch(SourceSpec(SourceKind.WIKIDATA, "Q999", "lm_x"))
    with pytest.raises(SourceUnavailableError, match="not found"):
        WikidataClient("ua", delay_seconds=0, client=_client(_wikidata_transport(None, RIGHTS_CC0))).fetch(
            SourceSpec(SourceKind.WIKIDATA, "Q404", "lm_x")
        )


def test_fake_chunk_helper_is_a_valid_corpus_record(tmp_path: Path) -> None:
    write_corpus(tmp_path, [fakes.chunk("lm_a", 0, "Text.")], {"documents": []}, AliasTable([]))
    assert read_corpus(tmp_path)[0].landmark_id == "lm_a"
