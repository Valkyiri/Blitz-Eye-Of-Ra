"""Manifest URL repair: only URL fields change, Commons URLs are rebuilt from the title, and the result is
idempotent. Records are SYNTHETIC."""

from __future__ import annotations

import copy
from typing import Any

from jsonschema import FormatChecker

from eye_of_ra.application.normalize_urls import normalize_manifest_urls


def _record(item: str, url: str, **extra: Any) -> dict[str, Any]:
    return {
        "candidate_id": "cand_0000000000000001",
        "record_stage": "admitted",
        "source": "wikimedia_commons",
        "source_item_id": item,
        "source_url": url,
        "sha256": "ab" * 32,
        "image_id": "img_abababababababab",
        "split": "gallery",
        "label_status": "primary",
        "landmark_id": "lm_great_sphinx",
        "label_confidence": "certain",
        "license_url": "https://creativecommons.org/licenses/by-sa/4.0",
        **extra,
    }


def test_commons_urls_are_rebuilt_from_the_title_and_nothing_else_changes() -> None:
    arabic = _record("File:أبو الهول.jpg", "https://commons.wikimedia.org/wiki/File:أبو_الهول.jpg")
    quoted = _record('File:Fort "A" (1).jpg', 'https://commons.wikimedia.org/wiki/File:Fort_"A"_(1).jpg')
    clean = _record("File:Fort_1.jpg", "https://commons.wikimedia.org/wiki/File:Fort_1.jpg")
    before = copy.deepcopy([arabic, quoted, clean])

    result, report = normalize_manifest_urls([arabic, quoted, clean])

    assert [r["source_url"] for r in result] == [
        "https://commons.wikimedia.org/wiki/File:%D8%A3%D8%A8%D9%88_%D8%A7%D9%84%D9%87%D9%88%D9%84.jpg",
        "https://commons.wikimedia.org/wiki/File:Fort_%22A%22_(1).jpg",
        "https://commons.wikimedia.org/wiki/File:Fort_1.jpg",
    ]
    checker = FormatChecker()
    assert all(checker.conforms(r["source_url"], "uri") for r in result)
    assert report.to_dict() == {"records": 3, "records_changed": 2, "fields_changed": {"source_url": 2}}
    for old, new in zip(before, result, strict=True):
        assert {k: v for k, v in new.items() if k != "source_url"} == {
            k: v for k, v in old.items() if k != "source_url"
        }
    assert [arabic, quoted, clean] == before  # inputs are not mutated

    again, second = normalize_manifest_urls(result)
    assert again == result and second.records_changed == 0


def test_other_sources_and_url_fields_are_normalized_in_place() -> None:
    flickr = _record(
        "123456",
        "https://www.flickr.com/photos/some one/123456",
        source="flickr",
        author_url="https://www.flickr.com/people/café/",
    )
    result, report = normalize_manifest_urls([flickr])
    assert result[0]["source_url"] == "https://www.flickr.com/photos/some%20one/123456"
    assert result[0]["author_url"] == "https://www.flickr.com/people/caf%C3%A9/"
    assert result[0]["license_url"] == flickr["license_url"]
    assert report.fields_changed == {"source_url": 1, "author_url": 1} and report.records_changed == 1
