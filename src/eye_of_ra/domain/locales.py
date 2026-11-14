"""Locales of the interface (tourism product T1): the four supported languages, their direction, the rules a
translation catalog must follow and how a requested language falls back.

A catalog maps stable message keys to text. English is the source catalog: every other catalog must have
exactly its keys, the same kind of message (text or plural forms) under each key, the plural categories its
own language needs, the same placeholders, and no markup, no bidirectional control characters and no text
that is not in Unicode normal form C. Placeholders are written ``{name}``. A plural message maps the plural
categories of Unicode CLDR (``zero``, ``one``, ``two``, ``few``, ``many``, ``other``) to text.

These rules concern the interface only. A catalog holds no historical statement: answers and source passages
are quoted from their sources in their own language and are never taken from a catalog.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Locale(StrEnum):
    EN = "en"
    FR = "fr"
    ES = "es"
    AR = "ar"


SOURCE_LOCALE: Final = Locale.EN
"""The locale every other catalog is checked against, and the last fallback."""
DIRECTION: Final = {Locale.EN: "ltr", Locale.FR: "ltr", Locale.ES: "ltr", Locale.AR: "rtl"}
PLURAL_CATEGORIES: Final = {
    Locale.EN: frozenset({"one", "other"}),
    Locale.FR: frozenset({"one", "many", "other"}),
    Locale.ES: frozenset({"one", "many", "other"}),
    Locale.AR: frozenset({"zero", "one", "two", "few", "many", "other"}),
}
"""The cardinal plural categories of each language (Unicode CLDR), which a plural message must all provide."""
COUNT: Final = "count"
"""The placeholder that selects a plural form; a form may leave it out (Arabic says "one landmark" in
words)."""
MAX_TAG: Final = 35
"""The longest language tag considered (BCP 47 recommends supporting at least 35 characters)."""
PLACEHOLDER: Final = re.compile(r"\{([a-z_][a-z0-9_]*)\}")
KEY: Final = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")
VERSION: Final = re.compile(r"^\d+\.\d+\.\d+$")
MARKUP: Final = re.compile(r"<\s*/?\s*[a-zA-Z!]|&[a-zA-Z#][a-zA-Z0-9]*;")
BIDI_CONTROLS: Final = frozenset(chr(code) for code in (*range(0x202A, 0x202F), *range(0x2066, 0x206A)))
"""Embedding and isolate controls: direction is set by the page's markup (``dir``, ``<bdi>``), never hidden
inside a translation."""

Message = str | Mapping[str, str]


@dataclass(frozen=True, slots=True)
class Catalog:
    locale: Locale
    version: str
    direction: str
    intl_locale: str
    native_name: str
    review: str
    messages: Mapping[str, Message]


@dataclass(frozen=True, slots=True)
class CatalogIssue:
    locale: str
    key: str
    problem: str

    def render(self) -> str:
        return f"{self.locale} {self.key}: {self.problem}"


def parse_locale(value: str | None) -> Locale | None:
    """The supported locale a language tag names (``fr``, ``fr-CA``, ``AR``), or ``None``. Only the primary
    language subtag counts; anything that is not a plain tag is refused."""
    if not value or len(value) > MAX_TAG or not re.fullmatch(r"[A-Za-z]{2,3}([-_][A-Za-z0-9]{1,8})*", value):
        return None
    primary = re.split(r"[-_]", value, maxsplit=1)[0].lower()
    return next((locale for locale in Locale if locale.value == primary), None)


def resolve(requested: Iterable[str | None]) -> Locale:
    """The first supported locale among the requested tags, in order; English when none is supported."""
    for value in requested:
        locale = parse_locale(value)
        if locale is not None:
            return locale
    return SOURCE_LOCALE


def fallback_chain(locale: Locale) -> tuple[Locale, ...]:
    """Where a message is looked up: the locale itself, then English. A missing message is a catalog defect
    that ``check_catalogs`` reports; the fallback only keeps a page readable."""
    return (locale,) if locale is SOURCE_LOCALE else (locale, SOURCE_LOCALE)


def placeholders(text: str) -> frozenset[str]:
    return frozenset(PLACEHOLDER.findall(text))


def _text_issues(locale: str, key: str, text: object) -> list[CatalogIssue]:
    if not isinstance(text, str):
        return [CatalogIssue(locale, key, "text must be a string")]
    issues = []
    if not text.strip():
        issues.append(CatalogIssue(locale, key, "empty text"))
    if MARKUP.search(text):
        issues.append(CatalogIssue(locale, key, "markup or a character reference in the text"))
    if BIDI_CONTROLS & set(text):
        issues.append(CatalogIssue(locale, key, "a bidirectional control character in the text"))
    if unicodedata.normalize("NFC", text) != text:
        issues.append(CatalogIssue(locale, key, "text is not in Unicode normal form C"))
    if PLACEHOLDER.sub("", text).count("{") or PLACEHOLDER.sub("", text).count("}"):
        issues.append(CatalogIssue(locale, key, "a brace that is not a placeholder"))
    return issues


def _forms(message: object) -> dict[str, object]:
    """The text of a message by plural form (``""`` for a plain text); a catalog read from JSON may hold
    anything, so the values are checked, not assumed."""
    return dict(message) if isinstance(message, Mapping) else {"": message}


def check_catalog(catalog: Catalog, source: Catalog) -> list[CatalogIssue]:
    """Every defect of ``catalog`` against the source catalog (an empty list when it is complete)."""
    code = catalog.locale.value
    issues: list[CatalogIssue] = []
    if catalog.direction != DIRECTION[catalog.locale]:
        issues.append(CatalogIssue(code, "-", f"direction must be {DIRECTION[catalog.locale]}"))
    if not VERSION.match(catalog.version):
        issues.append(CatalogIssue(code, "-", "version must be MAJOR.MINOR.PATCH"))
    for key in sorted(set(source.messages) - set(catalog.messages)):
        issues.append(CatalogIssue(code, key, "missing"))
    for key in sorted(set(catalog.messages) - set(source.messages)):
        issues.append(CatalogIssue(code, key, "not in the source catalog"))
    for key in sorted(set(catalog.messages) & set(source.messages)):
        if not KEY.match(key):
            issues.append(CatalogIssue(code, key, "key must be dotted lower-case words"))
        message, original = catalog.messages[key], source.messages[key]
        if isinstance(message, str) != isinstance(original, str):
            issues.append(CatalogIssue(code, key, "text where the source has plural forms, or the reverse"))
            continue
        forms, expected = _forms(message), _forms(original)
        if not isinstance(message, str):
            needed = PLURAL_CATEGORIES[catalog.locale]
            if set(forms) != needed:
                issues.append(
                    CatalogIssue(code, key, f"plural forms must be exactly {', '.join(sorted(needed))}")
                )
        wanted = frozenset().union(
            *(placeholders(text) for text in expected.values() if isinstance(text, str))
        )
        for form, text in forms.items():
            issues.extend(_text_issues(code, f"{key}{'.' + form if form else ''}", text))
            if not isinstance(text, str):
                continue
            found = placeholders(text)
            required = wanted if isinstance(message, str) else wanted - {COUNT}
            if not required <= found or not found <= wanted:
                issues.append(
                    CatalogIssue(
                        code,
                        f"{key}{'.' + form if form else ''}",
                        f"placeholders {sorted(found)} must be {sorted(wanted)}",
                    )
                )
    return issues


def check_catalogs(catalogs: Mapping[Locale, Catalog]) -> list[CatalogIssue]:
    """Every defect of every catalog, the source included: all four locales must be present."""
    issues = [
        CatalogIssue(locale.value, "-", "catalog missing") for locale in Locale if locale not in catalogs
    ]
    source = catalogs.get(SOURCE_LOCALE)
    if source is None:
        return issues
    for locale in Locale:
        if locale in catalogs:
            issues.extend(check_catalog(catalogs[locale], source))
    return issues
