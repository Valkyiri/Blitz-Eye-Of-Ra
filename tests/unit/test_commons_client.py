"""Commons client: payload parsing, pagination and download limits over an httpx mock transport."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from eye_of_ra.adapters.commons_client import CommonsClient, CommonsError, _parse_file

PAGE: dict[str, Any] = {
    "title": "File:Synthetic fort.jpg",
    "pageid": 123,
    "imageinfo": [
        {
            "url": "https://upload.invalid/orig.jpg",
            "thumburl": "https://upload.invalid/thumb.jpg",
            "width": 4000,
            "height": 3000,
            "mime": "image/jpeg",
            "sha1": "abc",
            "user": "Uploader",
            "timestamp": "2024-01-02T03:04:05Z",
            "extmetadata": {
                "LicenseShortName": {"value": "CC BY-SA 4.0"},
                "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0"},
                "Artist": {"value": '<a href="https://example.invalid/u">Some &amp; Author</a>'},
                "DateTimeOriginal": {"value": "2023:05:04 10:00:00"},
                "Categories": {"value": "Forts|Synthetic"},
            },
        }
    ],
}


def test_parse_file_strips_html_and_prefers_thumbnail_for_large_originals() -> None:
    parsed = _parse_file(PAGE, thumb_width=1024)
    assert parsed is not None
    assert parsed.artist == "Some & Author"
    assert parsed.download_url == "https://upload.invalid/thumb.jpg"
    assert parsed.license_raw == "CC BY-SA 4.0"
    assert parsed.categories == ("Forts", "Synthetic")
    assert parsed.page_url == "https://commons.wikimedia.org/wiki/File:Synthetic_fort.jpg"
    small = dict(PAGE)
    small["imageinfo"] = [dict(PAGE["imageinfo"][0], width=800)]
    assert _parse_file(small, thumb_width=1024).download_url == "https://upload.invalid/orig.jpg"  # type: ignore[union-attr]
    assert _parse_file({"title": "x", "pageid": 1}, thumb_width=1024) is None


def test_parse_file_percent_encodes_unicode_and_quoted_titles_into_the_page_url() -> None:
    page = dict(PAGE, title='File:Fort قلعة "قايتباي" (1).jpg')
    parsed = _parse_file(page, thumb_width=1024)
    assert parsed is not None
    assert parsed.title == 'File:Fort قلعة "قايتباي" (1).jpg'  # the raw title stays the identity
    assert parsed.page_url == (
        "https://commons.wikimedia.org/wiki/File:Fort_%D9%82%D9%84%D8%B9%D8%A9_%22%D9%82%D8%A7%D9%8A%D8%AA"
        "%D8%A8%D8%A7%D9%8A%22_(1).jpg"
    )
    assert parsed.page_url.isascii()


def _transport(pages: list[dict[str, object]], file_bytes: bytes = b"\xff\xd8data") -> httpx.MockTransport:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "commons.wikimedia.org":
            index = calls["n"]
            calls["n"] += 1
            body: dict[str, object] = {"query": {"pages": [pages[index]]}}
            if index + 1 < len(pages):
                body["continue"] = {"gcmcontinue": f"c{index}", "continue": "gcmcontinue||"}
            return httpx.Response(200, json=body)
        return httpx.Response(200, content=file_bytes)

    return httpx.MockTransport(handler)


def test_listing_paginates_until_limit_and_download_returns_bytes() -> None:
    second = json.loads(json.dumps(PAGE))
    second["title"] = "File:Second.jpg"
    client = CommonsClient(
        "test-agent", delay_seconds=0, client=httpx.Client(transport=_transport([PAGE, second]))
    )
    files = client.list_category_files("Category:Forts", limit=2)
    assert [file.title for file in files] == ["File:Synthetic fort.jpg", "File:Second.jpg"]
    assert client.download("https://upload.invalid/thumb.jpg") == b"\xff\xd8data"


def test_download_rejects_oversize_and_http_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return (
            httpx.Response(404) if "missing" in str(request.url) else httpx.Response(200, content=b"x" * 50)
        )

    client = CommonsClient(
        "test-agent",
        delay_seconds=0,
        max_download_bytes=10,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    with pytest.raises(CommonsError, match="exceeds"):
        client.download("https://upload.invalid/big.jpg")
    with pytest.raises(CommonsError, match="HTTP 404"):
        client.download("https://upload.invalid/missing.jpg")
