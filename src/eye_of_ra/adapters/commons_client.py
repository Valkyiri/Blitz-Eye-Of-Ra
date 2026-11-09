"""Wikimedia Commons access (D-018): category listing with per-file metadata, and single-file downloads.

Serial requests with a descriptive User-Agent and a fixed delay, per the Wikimedia API etiquette. Metadata
comes from ``imageinfo``/``extmetadata``; the raw ``LicenseShortName`` is kept verbatim for the license table.
"""

from __future__ import annotations

import html
import re
import time
from collections.abc import Iterator
from typing import Any

import httpx

from eye_of_ra.domain.sources import SourceFile, commons_file_page_url

API_URL = "https://commons.wikimedia.org/w/api.php"
_PAGE_SIZE = 50
_TAGS = re.compile(r"<[^>]+>")


class CommonsError(RuntimeError):
    """The Commons API or file download failed."""


class CommonsClient:
    def __init__(
        self,
        user_agent: str,
        delay_seconds: float = 0.5,
        thumb_width: int = 1024,
        max_download_bytes: int = 25 * 1024 * 1024,
        client: httpx.Client | None = None,
    ) -> None:
        self._client = client or httpx.Client(
            headers={"User-Agent": user_agent}, timeout=60.0, follow_redirects=True
        )
        self._delay = delay_seconds
        self._thumb_width = thumb_width
        self._max_bytes = max_download_bytes

    def list_category_files(self, category: str, limit: int) -> list[SourceFile]:
        """Newest uploads first; stops after ``limit`` files."""
        files: list[SourceFile] = []
        for page in self._paginate(category):
            for raw in page.get("query", {}).get("pages", []):
                parsed = _parse_file(raw, self._thumb_width)
                if parsed is not None:
                    files.append(parsed)
                if len(files) >= limit:
                    return files
        return files

    def download(self, url: str) -> bytes:
        response = self._client.get(url)
        time.sleep(self._delay)
        if response.status_code != httpx.codes.OK:
            raise CommonsError(f"download failed with HTTP {response.status_code}: {url}")
        if len(response.content) > self._max_bytes:
            raise CommonsError(f"download exceeds {self._max_bytes} bytes: {url}")
        return response.content

    def _paginate(self, category: str) -> Iterator[dict[str, Any]]:
        params: dict[str, str] = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "generator": "categorymembers",
            "gcmtitle": category,
            "gcmtype": "file",
            "gcmlimit": str(_PAGE_SIZE),
            "gcmsort": "timestamp",
            "gcmdir": "older",
            "prop": "imageinfo",
            "iiprop": "url|size|mime|sha1|user|timestamp|extmetadata",
            "iiurlwidth": str(self._thumb_width),
            "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|DateTimeOriginal|Categories",
        }
        while True:
            response = self._client.get(API_URL, params=params)
            time.sleep(self._delay)
            if response.status_code != httpx.codes.OK:
                raise CommonsError(f"Commons API returned HTTP {response.status_code} for {category}")
            data: dict[str, Any] = response.json()
            if "error" in data:
                raise CommonsError(f"Commons API error for {category}: {data['error']}")
            yield data
            cont = data.get("continue")
            if not cont:
                return
            params.update({key: str(value) for key, value in cont.items()})


def _parse_file(raw: dict[str, Any], thumb_width: int) -> SourceFile | None:
    infos = raw.get("imageinfo") or []
    if not infos:
        return None
    info = infos[0]
    meta = info.get("extmetadata") or {}
    width = int(info.get("width", 0))
    thumb = info.get("thumburl")
    download_url = str(thumb) if thumb and width > thumb_width else str(info["url"])
    categories = _meta(meta, "Categories")
    title = str(raw["title"])
    return SourceFile(
        title=title,
        page_id=int(raw["pageid"]),
        page_url=commons_file_page_url(title),
        download_url=download_url,
        width=width,
        height=int(info.get("height", 0)),
        mime=str(info.get("mime", "")),
        sha1=str(info.get("sha1", "")),
        uploader=str(info.get("user", "")),
        upload_timestamp=str(info.get("timestamp", "")),
        license_raw=_meta(meta, "LicenseShortName") or "UNREADABLE",
        license_url=_meta(meta, "LicenseUrl") or None,
        artist=_strip_html(_meta(meta, "Artist")) or None,
        date_original=_meta(meta, "DateTimeOriginal") or None,
        categories=tuple(part.strip() for part in categories.split("|") if part.strip()),
    )


def _meta(meta: dict[str, Any], key: str) -> str:
    value = (meta.get(key) or {}).get("value", "")
    return str(value).strip()


def _strip_html(text: str) -> str:
    return " ".join(html.unescape(_TAGS.sub(" ", text)).split())
