"""RFC 3986 percent-encoding for provenance URLs (standard library only).

Manifest URL fields are validated as JSON Schema ``format: uri``, which admits ASCII only. Source titles can
carry any Unicode, quotation marks or reserved characters, so URLs are built from raw text with
``quote_path`` and existing URLs are repaired with ``normalize_url``, which never double-encodes a valid
``%XX`` escape and leaves valid query strings untouched.
"""

from __future__ import annotations

import re
from typing import Final
from urllib.parse import quote, urlsplit, urlunsplit

_UNRESERVED_PUNCT: Final = "-._~"
_SUB_DELIMS: Final = "!$&'()*+,;="
PATH_SAFE: Final = "/:@" + _SUB_DELIMS + _UNRESERVED_PUNCT
"""Characters allowed raw in an RFC 3986 path (pchar plus ``/``); everything else is percent-encoded."""
QUERY_SAFE: Final = PATH_SAFE + "?"
"""Characters allowed raw in a query or fragment (pchar plus ``/`` and ``?``)."""
MEDIAWIKI_PATH_SAFE: Final = "/:@;$!*()," + _UNRESERVED_PUNCT
"""The subset MediaWiki leaves unencoded in canonical page URLs (its ``wfUrlencode``): ``&``, ``+``, ``'``
and ``=`` are escaped there, so URLs built with it match the ones Wikimedia itself emits."""
_PCT_ESCAPE: Final = re.compile(r"(%[0-9A-Fa-f]{2})")


def quote_path(raw: str, safe: str = PATH_SAFE) -> str:
    """Percent-encode a raw, not yet encoded path: UTF-8 bytes outside ``safe`` become ``%XX``, including
    a literal ``%`` (which therefore cannot be mistaken for an escape)."""
    return quote(raw, safe=safe)


def normalize_url(url: str) -> str:
    """Return an RFC 3986-valid form of an existing absolute URL, preserving its identity.

    Valid ``%XX`` escapes are kept as they are (no double encoding); other disallowed characters in the
    path, query and fragment are percent-encoded as UTF-8; a stray ``%`` becomes ``%25``; a non-ASCII host is
    IDNA-encoded. Idempotent. Raises ``ValueError`` for anything that is not an absolute URL.
    """
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        raise ValueError(f"not an absolute URL: {url!r}")
    netloc = parts.netloc if parts.netloc.isascii() else parts.netloc.encode("idna").decode("ascii")
    return urlunsplit(
        (
            parts.scheme.lower(),
            netloc,
            _requote(parts.path, PATH_SAFE),
            _requote(parts.query, QUERY_SAFE),
            _requote(parts.fragment, QUERY_SAFE),
        )
    )


def _requote(component: str, safe: str) -> str:
    return "".join(
        part if _PCT_ESCAPE.fullmatch(part) else quote(part, safe=safe)
        for part in _PCT_ESCAPE.split(component)
    )
