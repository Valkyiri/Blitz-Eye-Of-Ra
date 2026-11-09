"""Landmark aliases: canonical names, registry aliases and structured-source aliases (Wikidata, CC0) in any
language, used to detect which landmarks a question names and to expand retrieval queries (ARCHITECTURE.md
§3 step 5, FR-8, D-010)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.domain.text_normalization import contains_phrase, normalize_text

_MIN_ALIAS_CHARS: Final = 3
REGISTRY_SOURCE: Final = "registry"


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
            unique.setdefault((alias.landmark_id, normalize_text(alias.text).replace("'", "")), alias)
        self._aliases: tuple[Alias, ...] = tuple(unique.values())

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
        """Landmark ids whose alias appears in ``text`` as a whole phrase."""
        return frozenset(alias.landmark_id for alias in self._aliases if contains_phrase(text, alias.text))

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
