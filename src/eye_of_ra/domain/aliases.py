"""Landmark aliases: canonical names, registry aliases and structured-source aliases (Wikidata, CC0) in any
language, used to detect which landmarks a question names and to expand retrieval queries (ARCHITECTURE.md
§3 step 5, FR-8, D-010)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, TypeVar, cast

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.domain.text_normalization import contains_phrase, normalize_text

_MIN_ALIAS_CHARS: Final = 3
REGISTRY_SOURCE: Final = "registry"


_T = TypeVar("_T")
_RAW_TOKEN: Final = re.compile(r"\w[\w'’ʼ-]*", re.UNICODE)


def _needle(text: str) -> str:
    """Normalised, apostrophe-free form used for matching (the same form ``contains_phrase`` uses)."""
    return normalize_text(text).replace("'", "")


@dataclass(frozen=True, slots=True)
class Alias:
    landmark_id: str
    text: str
    lang: str
    source: str = REGISTRY_SOURCE

    def __post_init__(self) -> None:
        if len(normalize_text(self.text)) < _MIN_ALIAS_CHARS:
            raise DomainError(f"alias {self.text!r} for {self.landmark_id} is too short to match safely")


class AliasTable:
    """Immutable alias lookup. Detection is whole-word and normalisation-aware, so ``Qa'it Bay``, ``Qaitbey``
    and ``قلعة قايتباي`` all resolve once they are listed."""

    def __init__(self, aliases: Iterable[Alias]) -> None:
        unique: dict[tuple[str, str], Alias] = {}
        for alias in aliases:
            unique.setdefault((alias.landmark_id, _needle(alias.text)), alias)
        self._aliases: tuple[Alias, ...] = tuple(unique.values())
        self._tokens: dict[str, tuple[tuple[str, ...], ...]] = {}
        self._derived: dict[tuple[str, str], object] = {}
        self._patterns: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
            (alias.landmark_id, re.compile(r"(?<!\w)" + re.escape(_needle(alias.text)) + r"(?!\w)"))
            for alias in self._aliases
        )

    @classmethod
    def from_registry(cls, registry: LandmarkRegistry, extra: Iterable[Alias] = ()) -> AliasTable:
        aliases: list[Alias] = []
        for landmark in registry.landmarks:
            aliases.append(Alias(landmark.id, landmark.name_en, "en"))
            aliases.append(Alias(landmark.id, landmark.name_ar, "ar"))
            aliases.extend(Alias(landmark.id, alias, "en") for alias in landmark.aliases_en)
        aliases.extend(extra)
        return cls(aliases)

    @property
    def aliases(self) -> tuple[Alias, ...]:
        return self._aliases

    def extend(self, extra: Iterable[Alias]) -> AliasTable:
        """A new table with ``extra`` aliases added (existing entries win on duplicates)."""
        return AliasTable([*self._aliases, *extra])

    def for_landmark(self, landmark_id: str, lang: str | None = None) -> tuple[str, ...]:
        return tuple(
            alias.text
            for alias in self._aliases
            if alias.landmark_id == landmark_id and (lang is None or alias.lang == lang)
        )

    def detect(self, text: str) -> frozenset[str]:
        """Landmark ids whose alias appears in ``text`` as a whole phrase (text normalised once)."""
        haystack = _needle(text)
        return frozenset(landmark_id for landmark_id, pattern in self._patterns if pattern.search(haystack))

    def first_mention(self, text: str, landmark_id: str) -> int | None:
        """Character offset, in the normalised text, of the first whole-phrase mention of ``landmark_id``
        (``None`` when it is not named). Offsets are comparable with ``normalised``."""
        haystack = _needle(text)
        starts = [
            found.start()
            for owner, pattern in self._patterns
            if owner == landmark_id and (found := pattern.search(haystack)) is not None
        ]
        return min(starts) if starts else None

    def names(self, text: str, landmark_id: str) -> bool:
        """Whether ``text`` names the landmark itself rather than something named after it. A mention that
        runs straight into another capitalised word is part of a longer name (``Abu Simbel Airport``, ``the
        Sphinx Temple``) and does not count; a possessive (``the Sphinx's nose``) does."""
        tokens = [(found.group(0), found.start(), found.end()) for found in _RAW_TOKEN.finditer(text)]
        needles = [_needle(token) for token, _start, _end in tokens]
        own = self._alias_tokens(landmark_id)
        covered: set[int] = set()
        for alias in own:
            size = len(alias)
            if not size:
                continue
            for start in range(len(needles) - size + 1):
                window = needles[start : start + size]
                if window[:-1] != list(alias[:-1]) or window[-1] not in {alias[-1], alias[-1] + "s"}:
                    continue
                span = set(range(start, start + size))
                if span & covered:
                    continue  # part of a longer alias already examined
                covered |= span
                end = start + size
                follows = (
                    end < len(tokens)
                    and tokens[end][0][:1].isupper()
                    and not text[tokens[end - 1][2] : tokens[end][1]].strip()
                )
                if not follows:
                    return True
        return False

    def is_alias(self, text: str, landmark_id: str) -> bool:
        """Whether ``text`` as a whole is one of the landmark's names (a guide listing's heading)."""
        return tuple(_needle(text).split()) in self._alias_tokens(landmark_id)

    def _alias_tokens(self, landmark_id: str) -> tuple[tuple[str, ...], ...]:
        """The landmark's aliases as normalised token sequences, longest first (computed once)."""
        cached = self._tokens.get(landmark_id)
        if cached is None:
            cached = tuple(
                sorted(
                    {tuple(_needle(alias).split()) for alias in self.for_landmark(landmark_id)},
                    key=len,
                    reverse=True,
                )
            )
            self._tokens[landmark_id] = cached
        return cached

    def derived(self, kind: str, landmark_id: str, compute: Callable[[], _T]) -> _T:
        """A value derived from one landmark's aliases, computed once per table (``kind`` names it)."""
        key = (kind, landmark_id)
        if key not in self._derived:
            self._derived[key] = compute()
        return cast(_T, self._derived[key])

    @staticmethod
    def normalised(text: str) -> str:
        """The form alias matching runs on (case-folded, diacritic-folded, apostrophe-free)."""
        return _needle(text)

    def without_mentions(self, text: str, landmark_id: str) -> str:
        """Normalised ``text`` with every whole-phrase mention of ``landmark_id`` removed, longest alias
        first, so what is left of a question is what it asks about the landmark."""
        remainder = _needle(text)
        own = sorted(
            (pattern for owner, pattern in self._patterns if owner == landmark_id),
            key=lambda pattern: len(pattern.pattern),
            reverse=True,
        )
        for pattern in own:
            remainder = pattern.sub(" ", remainder)
        return " ".join(remainder.split())

    def expand(self, query: str, landmark_ids: Sequence[str]) -> str:
        """The query followed by every alias of the given landmarks (each alias once); lexical retrievers then
        match transliteration variants and historical names the user did not type."""
        seen: set[str] = set()
        extras: list[str] = []
        for landmark_id in landmark_ids:
            for alias in self.for_landmark(landmark_id):
                key = normalize_text(alias)
                if key not in seen and not contains_phrase(query, alias):
                    seen.add(key)
                    extras.append(alias)
        return " ".join([query, *extras]) if extras else query

    def to_records(self) -> list[dict[str, Any]]:
        return [
            {"landmark_id": a.landmark_id, "text": a.text, "lang": a.lang, "source": a.source}
            for a in self._aliases
        ]

    @classmethod
    def from_records(cls, records: Iterable[Mapping[str, Any]]) -> AliasTable:
        return cls(
            Alias(
                str(r["landmark_id"]), str(r["text"]), str(r["lang"]), str(r.get("source", REGISTRY_SOURCE))
            )
            for r in records
        )
