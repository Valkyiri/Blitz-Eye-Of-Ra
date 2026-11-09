"""RFC 3986 encoding of provenance URLs: Unicode titles, quotation marks, reserved characters, existing
escapes and query strings. Every produced URL must satisfy the JSON Schema ``uri`` format checker."""

from __future__ import annotations

from urllib.parse import unquote, urlsplit

import pytest
from jsonschema import FormatChecker

from eye_of_ra.domain.sources import COMMONS_FILE_PAGE_BASE, commons_file_page_url
from eye_of_ra.domain.urls import normalize_url, quote_path

CHECKER = FormatChecker()


def _is_uri(url: str) -> bool:
    return bool(CHECKER.conforms(url, "uri"))


def test_uri_format_checker_is_installed_so_validation_fails_closed() -> None:
    assert "uri" in CHECKER.checkers
    assert not _is_uri("https://commons.wikimedia.org/wiki/File:أبو_الهول.jpg")
    assert not _is_uri('https://commons.wikimedia.org/wiki/File:Fort_"A".jpg')


@pytest.mark.parametrize(
    "title",
    [
        "File:أبو الهول الحارس.jpg",
        "File:Сфинкс в Гизе.jpg",
        "File:Album de phot. de Turquie et d'Égypte - siècle.jpg",
        'File:Citadel of Qaitbay "north tower" (2019).jpg',
        "File:Temple & tomb + more = less; 100% sure?.jpg",
        "File:Path/with slash #1.jpg",
    ],
)
def test_commons_page_urls_are_ascii_uris_that_decode_back_to_the_title(title: str) -> None:
    url = commons_file_page_url(title)
    assert url.isascii() and url.startswith(COMMONS_FILE_PAGE_BASE)
    assert " " not in url and _is_uri(url), url
    parts = urlsplit(url)
    assert parts.query == "" and parts.fragment == ""  # '?' and '#' in titles never become delimiters
    assert unquote(parts.path.removeprefix("/wiki/")) == title.replace(" ", "_")


def test_commons_encoding_matches_mediawiki_conventions() -> None:
    url = commons_file_page_url("File:A & B + C's (D), E=F.jpg")
    assert url.endswith("File:A_%26_B_%2B_C%27s_(D),_E%3DF.jpg")
    assert commons_file_page_url('File:Say "hi".jpg').endswith("File:Say_%22hi%22.jpg")
    assert commons_file_page_url("File:Café.jpg").endswith("File:Caf%C3%A9.jpg")


def test_quote_path_escapes_percent_and_keeps_rfc3986_pchars() -> None:
    assert quote_path("a b/100%/c'(d),e;f=g&h") == "a%20b/100%25/c'(d),e;f=g&h"


@pytest.mark.parametrize(
    "url",
    [
        "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/%D8%A3.jpg/1024px-%D8%A3.jpg",
        "https://en.wikipedia.org/w/index.php?title=Great_Sphinx_of_Giza&oldid=1383390047",
        "https://commons.wikimedia.org/wiki/File:Fort_(1).jpg#Licensing",
        "https://creativecommons.org/licenses/by-sa/4.0/",
    ],
)
def test_normalize_url_leaves_valid_uris_untouched(url: str) -> None:
    assert normalize_url(url) == url and _is_uri(url)


def test_normalize_url_encodes_only_what_is_invalid_and_never_double_encodes() -> None:
    mixed = 'https://commons.wikimedia.org/wiki/File:%D8%A3_بو "x" 100%.jpg?q=café&ok=1#frag é'
    normalized = normalize_url(mixed)
    assert normalized == (
        "https://commons.wikimedia.org/wiki/File:%D8%A3_%D8%A8%D9%88%20%22x%22%20100%25.jpg"
        "?q=caf%C3%A9&ok=1#frag%20%C3%A9"
    )
    assert _is_uri(normalized)
    assert normalize_url(normalized) == normalized  # idempotent
    assert normalize_url("https://xn--caf-dma.example/x") == "https://xn--caf-dma.example/x"
    assert normalize_url("https://café.example/x") == "https://xn--caf-dma.example/x"


def test_normalize_url_rejects_relative_references() -> None:
    with pytest.raises(ValueError, match="absolute"):
        normalize_url("File:Not_a_url.jpg")
