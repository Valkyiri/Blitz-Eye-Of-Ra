"""Source-file metadata as listed from an image channel (Wikimedia Commons in the slice) before download, and
the canonical provenance URL for a Commons file title."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from eye_of_ra.domain.urls import MEDIAWIKI_PATH_SAFE, quote_path

COMMONS_FILE_PAGE_BASE: Final = "https://commons.wikimedia.org/wiki/"


def commons_file_page_url(title: str) -> str:
    """Canonical page URL for a Commons title such as ``File:Name.jpg``: spaces become underscores and the
    title is percent-encoded the way MediaWiki does it, so the result is an RFC 3986 URI (ASCII only) that
    decodes back to exactly this title. The title itself stays the identity (``source_item_id``)."""
    return COMMONS_FILE_PAGE_BASE + quote_path(title.replace(" ", "_"), safe=MEDIAWIKI_PATH_SAFE)


@dataclass(frozen=True, slots=True)
class SourceFile:
    title: str
    page_id: int
    page_url: str
    download_url: str
    width: int
    height: int
    mime: str
    sha1: str
    uploader: str
    upload_timestamp: str
    license_raw: str
    license_url: str | None
    artist: str | None
    date_original: str | None
    categories: tuple[str, ...]
