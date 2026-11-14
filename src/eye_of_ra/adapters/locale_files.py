"""Translation catalogs and localized landmark names on disk (tourism product T1).

Catalogs are JSON files, one per locale, beside the page that uses them (``interfaces/static/locales``):
``{"format": 1, "locale", "version", "direction", "intl_locale", "native_name", "review", "messages"}``.
Localized landmark names are one file, ``landmarks.json``, keyed by the stable landmark, site and region ids
of the registry. English and Arabic names are not in it: the registry holds them and the service returns
them. Reading fails closed: a file that is not a well-formed catalog is an error, never an empty catalog.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from eye_of_ra.domain.locales import VERSION, Catalog, Locale, parse_locale

FORMAT: Final = 1
LANDMARK_NAMES_FILE: Final = "landmarks.json"
NAME_LOCALES: Final = (Locale.FR, Locale.ES)
"""The locales whose landmark names this repository stores; English and Arabic come from the registry."""
REVIEW_STATES: Final = frozenset({"source", "draft", "reviewed"})


class LocaleFileError(ValueError):
    """A catalog or names file that cannot be used."""


@dataclass(frozen=True, slots=True)
class LandmarkNames:
    version: str
    review: Mapping[str, str]
    names: Mapping[str, Mapping[str, str]]


def _object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise LocaleFileError(f"{path.name}: not readable JSON") from exc
    if not isinstance(value, dict) or value.get("format") != FORMAT:
        raise LocaleFileError(f"{path.name}: not a format {FORMAT} file")
    return value


def read_catalog(path: Path) -> Catalog:
    data = _object(path)
    locale = parse_locale(data.get("locale"))
    if locale is None or data.get("locale") != locale.value or path.stem != locale.value:
        raise LocaleFileError(f"{path.name}: the locale must be one of en, fr, es, ar and name the file")
    messages = data.get("messages")
    if not isinstance(messages, dict) or not messages:
        raise LocaleFileError(f"{path.name}: no messages")
    fields = ("version", "direction", "intl_locale", "native_name", "review")
    if not all(isinstance(data.get(name), str) and data[name] for name in fields):
        raise LocaleFileError(f"{path.name}: {', '.join(fields)} are required")
    if data["review"] not in REVIEW_STATES:
        raise LocaleFileError(f"{path.name}: review must be one of {', '.join(sorted(REVIEW_STATES))}")
    return Catalog(
        locale=locale,
        version=data["version"],
        direction=data["direction"],
        intl_locale=data["intl_locale"],
        native_name=data["native_name"],
        review=data["review"],
        messages=messages,
    )


def read_catalogs(folder: Path) -> dict[Locale, Catalog]:
    """Every catalog present in ``folder`` (``check_catalogs`` reports the missing ones)."""
    return {
        locale: read_catalog(folder / f"{locale.value}.json")
        for locale in Locale
        if (folder / f"{locale.value}.json").is_file()
    }


def read_landmark_names(path: Path) -> LandmarkNames:
    data = _object(path)
    version, review, names = data.get("version"), data.get("review"), data.get("names")
    if not isinstance(version, str) or not VERSION.match(version):
        raise LocaleFileError(f"{path.name}: version must be MAJOR.MINOR.PATCH")
    if not isinstance(review, dict) or set(review) != {locale.value for locale in NAME_LOCALES}:
        raise LocaleFileError(f"{path.name}: review must name the state of fr and es")
    if any(state not in REVIEW_STATES - {"source"} for state in review.values()):
        raise LocaleFileError(f"{path.name}: review states are draft or reviewed")
    if not isinstance(names, dict) or not names:
        raise LocaleFileError(f"{path.name}: no names")
    for identifier, localized in names.items():
        if not isinstance(localized, dict) or set(localized) != set(review):
            raise LocaleFileError(f"{path.name}: {identifier} must have a name in fr and es")
        if not all(isinstance(name, str) and name.strip() for name in localized.values()):
            raise LocaleFileError(f"{path.name}: {identifier} has an empty name")
    return LandmarkNames(version=version, review=review, names=names)
