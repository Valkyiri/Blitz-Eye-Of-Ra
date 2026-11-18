"""The localization layer (tourism product T1): locale identifiers, fallback, the rules every translation
catalog must follow, and the catalogs and landmark names that ship with the page. Catalog defects in the
first tests are SYNTHETIC; the later tests read the real files."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters.locale_files import LocaleFileError, read_catalog, read_catalogs, read_landmark_names
from eye_of_ra.domain.locales import (
    DIRECTION,
    PLURAL_CATEGORIES,
    Catalog,
    Locale,
    check_catalog,
    check_catalogs,
    fallback_chain,
    parse_locale,
    placeholders,
    resolve,
)
from eye_of_ra.interfaces import api_errors, web_ui
from tests.conftest import REPO_ROOT

LOCALES = web_ui.LOCALES_DIR
CATALOGS = read_catalogs(LOCALES)
SOURCE = CATALOGS[Locale.EN]


def _catalog(locale: Locale, messages: dict[str, Any], **fields: str) -> Catalog:
    values = {"version": "1.0.0", "direction": DIRECTION[locale], "intl_locale": locale.value}
    values.update(fields)
    return Catalog(
        locale, values["version"], values["direction"], values["intl_locale"], "x", "draft", messages
    )


# ----- identifiers and fallback ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        ("en", Locale.EN),
        ("fr-CA", Locale.FR),
        ("ES", Locale.ES),
        ("ar_EG", Locale.AR),
        ("ar-Arab-EG", Locale.AR),
    ],
)
def test_a_language_tag_names_a_supported_locale_by_its_primary_subtag(tag: str, expected: Locale) -> None:
    assert parse_locale(tag) is expected


@pytest.mark.parametrize(
    "tag", [None, "", "de", "xx", "<script>", "en/../../x", "e", "a" * 40, "fr--CA", "1en"]
)
def test_anything_else_is_not_a_locale(tag: str | None) -> None:
    assert parse_locale(tag) is None


def test_the_first_supported_request_wins_and_english_is_the_last_resort() -> None:
    assert resolve(["de-DE", "es-MX", "fr"]) is Locale.ES
    assert resolve(["<script>", None, "xx"]) is Locale.EN
    assert fallback_chain(Locale.AR) == (Locale.AR, Locale.EN) and fallback_chain(Locale.EN) == (Locale.EN,)
    assert {locale: DIRECTION[locale] for locale in Locale} == {
        Locale.EN: "ltr",
        Locale.FR: "ltr",
        Locale.ES: "ltr",
        Locale.AR: "rtl",
    }


# ----- the rules a catalog must follow -------------------------------------------------------------------


def test_a_catalog_is_checked_key_by_key_against_the_source() -> None:
    source = _catalog(
        Locale.EN, {"a.b": "Hello {name}", "a.c": {"one": "{count} item", "other": "{count} items"}}
    )
    good = _catalog(
        Locale.AR,
        {
            "a.b": "مرحبًا {name}",
            "a.c": {
                form: "عنصر" if form in {"zero", "one", "two"} else "{count} عناصر"
                for form in PLURAL_CATEGORIES[Locale.AR]
            },
        },
    )
    assert check_catalog(good, source) == []
    problems = {
        "missing": _catalog(Locale.FR, {"a.c": {"one": "{count}", "many": "{count}", "other": "{count}"}}),
        "not in the source catalog": _catalog(Locale.FR, {**good.messages, "a.z": "x"}),
        "plural forms must be exactly": _catalog(
            Locale.FR, {"a.b": "Bonjour {name}", "a.c": {"one": "x", "other": "y"}}
        ),
        "placeholders": _catalog(
            Locale.FR, {"a.b": "Bonjour {nom}", "a.c": {"one": "x", "many": "y", "other": "z"}}
        ),
        "text where the source has plural forms": _catalog(Locale.FR, {"a.b": "Bonjour {name}", "a.c": "x"}),
    }
    for expected, catalog in problems.items():
        assert any(expected in issue.problem for issue in check_catalog(catalog, source)), expected


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("<b>Bonjour</b> {name}", "markup"),
        ("Bonjour &amp; {name}", "character reference"),
        ("Bonjour " + chr(0x202E) + " {name}", "bidirectional control"),
        ("Bonjour e" + chr(0x301) + " {name}", "normal form C"),
        ("Bonjour {name} }", "brace"),
        ("   ", "empty"),
    ],
)
def test_text_that_could_become_markup_or_change_direction_is_refused(text: str, problem: str) -> None:
    source = _catalog(Locale.EN, {"a.b": "Hello {name}"})
    issues = check_catalog(_catalog(Locale.FR, {"a.b": text}), source)
    assert any(problem in issue.problem for issue in issues), (text, issues)


def test_direction_version_and_every_locale_are_required() -> None:
    source = _catalog(Locale.EN, {"a.b": "x"})
    wrong = _catalog(Locale.AR, {"a.b": "س"}, direction="ltr", version="1")
    problems = {issue.problem for issue in check_catalog(wrong, source)}
    assert {"direction must be rtl", "version must be MAJOR.MINOR.PATCH"} <= problems
    assert {issue.locale for issue in check_catalogs({Locale.EN: source})} == {"fr", "es", "ar"}


def test_a_catalog_file_is_read_fail_closed(tmp_path: Path) -> None:
    good = json.loads((LOCALES / "fr.json").read_text(encoding="utf-8"))
    cases = {
        "not readable JSON": "{",
        "not a format 1 file": json.dumps({**good, "format": 2}),
        "name the file": json.dumps({**good, "locale": "es"}),
        "no messages": json.dumps({**good, "messages": {}}),
        "review must be one of": json.dumps({**good, "review": "approved"}),
        "are required": json.dumps({**good, "intl_locale": ""}),
    }
    for expected, content in cases.items():
        (tmp_path / "fr.json").write_text(content, encoding="utf-8")
        with pytest.raises(LocaleFileError, match=expected):
            read_catalog(tmp_path / "fr.json")


# ----- the catalogs that ship with the page --------------------------------------------------------------


def test_the_four_catalogs_are_complete_and_well_formed() -> None:
    assert set(CATALOGS) == set(Locale)
    assert check_catalogs(CATALOGS) == []
    assert {locale: catalog.review for locale, catalog in CATALOGS.items()} == {
        Locale.EN: "source",
        Locale.FR: "draft",
        Locale.ES: "draft",
        Locale.AR: "draft",
    }
    for catalog in CATALOGS.values():
        raw = json.loads((LOCALES / f"{catalog.locale.value}.json").read_text(encoding="utf-8"))
        assert raw["version"] == catalog.version and re.fullmatch(r"\d+\.\d+\.\d+", catalog.version)


def _texts(locale: Locale) -> list[str]:
    texts: list[str] = []
    for message in CATALOGS[locale].messages.values():
        texts.extend([message] if isinstance(message, str) else message.values())
    return texts


def test_french_and_spanish_keep_their_letters_and_typography() -> None:
    french, spanish = " ".join(_texts(Locale.FR)), " ".join(_texts(Locale.ES))
    for letter in "éèàçêîô’«»":
        assert letter in french, letter
    assert chr(0xA0) + "?" in french and chr(0xA0) + ":" in french  # no-break space before ? and :
    for letter in "ñáéíóú¿«»":
        assert letter in spanish, letter
    assert unicodedata.normalize("NFC", french) == french and unicodedata.normalize("NFC", spanish) == spanish


def test_arabic_is_written_in_arabic_with_arabic_punctuation() -> None:
    messages = CATALOGS[Locale.AR].messages
    for key in ("ask.chip_built", "ask.chip_builder", "ask.chip_where", "ask.chip_hours"):
        text = messages[key]
        assert isinstance(text, str) and text.endswith("؟") and "?" not in text, key
    assert messages["format.list_separator"] == "، "
    assert CATALOGS[Locale.AR].intl_locale == "ar-EG" and CATALOGS[Locale.AR].direction == "rtl"
    arabic_letters = sum(1 for text in _texts(Locale.AR) for char in text if "؀" <= char <= "ۿ")
    assert arabic_letters > 5000
    # A plural message names every one of the six Arabic categories
    service_ready = messages["service.ready"]
    assert isinstance(service_ready, dict) and set(service_ready) == PLURAL_CATEGORIES[Locale.AR]


def test_every_error_the_service_can_send_has_a_sentence_in_every_language() -> None:
    codes = {
        value
        for name, value in vars(api_errors).items()
        if name.isupper()
        and isinstance(value, str)
        and re.fullmatch(r"[a-z_]+", value)
        and name != "REQUEST_ID_HEADER"
    }
    assert {"overloaded", "processing_timeout", "invalid_image", "unsupported_pixel_format"} <= codes
    for locale, catalog in CATALOGS.items():
        missing = sorted(code for code in codes if f"error.{code}" not in catalog.messages)
        assert not missing, (locale, missing)


def test_every_value_the_service_can_send_for_display_has_a_text() -> None:
    """The page words these values by key family (review of T1: the factual-support results were shown as
    raw English values on French, Spanish and Arabic pages). Every value of each enumeration has a text."""
    from eye_of_ra.domain.answers import AnswerStatus, ClaimKind  # noqa: PLC0415 - only this test needs them
    from eye_of_ra.domain.corroboration import FactualSupport  # noqa: PLC0415
    from eye_of_ra.domain.grounding import Check  # noqa: PLC0415
    from eye_of_ra.domain.recognition import UnknownReason  # noqa: PLC0415
    from eye_of_ra.domain.records import ViewType  # noqa: PLC0415

    families: dict[str, list[str]] = {
        "answer.status_": [value.value for value in AnswerStatus],
        "claim.kind_": [value.value for value in ClaimKind],
        "check.result_": [value.value for value in (*Check, *FactualSupport)],
        "unknown.": [value.value for value in UnknownReason],
        "view.": [value.value for value in ViewType],
    }
    for locale, catalog in CATALOGS.items():
        for prefix, values in families.items():
            missing = [value for value in values if f"{prefix}{value}" not in catalog.messages]
            assert not missing, (locale, prefix, missing)
    # English words these values as the page did before T1 (the value with spaces), so English is unchanged
    for value in FactualSupport:
        assert SOURCE.messages[f"check.result_{value.value}"] == value.value.replace("_", " ")


def _script_keys() -> tuple[set[str], set[str]]:
    script = (web_ui.STATIC_DIR / "app.js").read_text(encoding="utf-8")
    literal = set(re.findall(r'(?:\bt|\bhas|tParts)\(\s*"([a-z_]+\.[a-z0-9_.]+)"', script))
    literal |= set(re.findall(r'"([a-z]+\.[a-z0-9_]+)"', script)) & set(SOURCE.messages)
    families = set(re.findall(r"`([a-z_]+\.[a-z_]*)\$\{", script))
    return literal, families


def test_every_key_the_page_uses_exists_and_every_key_is_used() -> None:
    literal, families = _script_keys()
    html = (web_ui.STATIC_DIR / web_ui.INDEX_FILE).read_text(encoding="utf-8")
    in_page = set(re.findall(r'data-i18n="([^"]+)"', html))
    in_page |= {
        pair.split("=")[1]
        for value in re.findall(r'data-i18n-attr="([^"]+)"', html)
        for pair in value.split(";")
    }
    used = literal | in_page
    assert used <= set(SOURCE.messages), sorted(used - set(SOURCE.messages))
    assert families == {
        "error.",
        "unknown.",
        "answer.status_",
        "check.result_",
        "check.",
        "claim.kind_",
        "claim.scope_",
        "view.",
        "question.intent_",
        "question.dimension_",
        "kind.",
    }
    unused = sorted(
        key
        for key in SOURCE.messages
        if key not in used and not any(key.startswith(family) for family in families)
    )
    assert unused == [], unused


def test_the_english_catalog_is_the_text_of_the_page() -> None:
    """English keeps the page as it was: every translated element of the HTML holds the English text."""
    html = (web_ui.STATIC_DIR / web_ui.INDEX_FILE).read_text(encoding="utf-8")
    for key, text in re.findall(r'data-i18n="([^"]+)"[^>]*>([^<]*)<', html):
        assert SOURCE.messages[key] == text, key
    for attribute, value, keys in re.findall(r'([a-z-]+)="([^"]*)"[^>]*data-i18n-attr="([^"]+)"', html):
        for pair in keys.split(";"):
            name, key = pair.split("=")
            if name == attribute:
                assert SOURCE.messages[key] == value, key
    assert SOURCE.messages["page.title"] == re.search(r"<title>([^<]*)</title>", html).group(1)  # type: ignore[union-attr]


def test_the_measured_numbers_are_placeholders_in_every_language() -> None:
    for catalog in CATALOGS.values():
        text = catalog.messages["about.measured"]
        assert isinstance(text, str)
        assert placeholders(text) == {"rejected", "known", "accepted", "lookalikes", "far_accepted", "far"}
        assert not re.search(r"\d", text), "a figure written into a translation instead of a placeholder"


# ----- localized landmark names ---------------------------------------------------------------------------


def test_every_landmark_the_service_serves_has_a_name_in_french_and_spanish() -> None:
    names = read_landmark_names(LOCALES / "landmarks.json")
    assert names.review == {"fr": "draft", "es": "draft"}
    spec = json.loads((REPO_ROOT / "data" / "slice" / "slice-0.2.0.json").read_text(encoding="utf-8"))
    registry = json.loads((REPO_ROOT / "data" / "landmarks.json").read_text(encoding="utf-8"))
    landmarks = {item["id"]: item for item in registry["landmarks"]}
    served = {item["landmark_id"] for item in spec["landmarks"]}
    needed = served | {landmarks[i]["site_id"] for i in served} | {landmarks[i]["region_id"] for i in served}
    assert needed <= set(names.names), sorted(needed - set(names.names))
    known = (
        set(landmarks)
        | {site["id"] for site in registry["sites"]}
        | {region["id"] for region in registry["regions"]}
    )
    assert set(names.names) <= known, "a name for an id the registry does not have"
    for identifier, localized in names.names.items():
        assert set(localized) == {"fr", "es"} and all(
            unicodedata.normalize("NFC", n) == n for n in localized.values()
        )
        assert identifier not in json.dumps(localized)


def test_the_names_file_holds_no_english_or_arabic_names_and_no_facts() -> None:
    raw = json.loads((LOCALES / "landmarks.json").read_text(encoding="utf-8"))
    assert set(raw) == {"format", "version", "review", "note", "names"}
    assert "draft" in raw["note"] and "has not been reviewed" in raw["note"]
    for localized in raw["names"].values():
        assert not any("؀" <= char <= "ۿ" for name in localized.values() for char in name)


def test_names_files_are_read_fail_closed(tmp_path: Path) -> None:
    good = json.loads((LOCALES / "landmarks.json").read_text(encoding="utf-8"))
    cases = {
        "version must be": {**good, "version": "1"},
        "review must name": {**good, "review": {"fr": "draft"}},
        "review states are": {**good, "review": {"fr": "source", "es": "draft"}},
        "must have a name in fr and es": {**good, "names": {"lm_great_sphinx": {"fr": "x"}}},
        "has an empty name": {**good, "names": {"lm_great_sphinx": {"fr": " ", "es": "x"}}},
    }
    for expected, content in cases.items():
        (tmp_path / "landmarks.json").write_text(json.dumps(content), encoding="utf-8")
        with pytest.raises(LocaleFileError, match=expected):
            read_landmark_names(tmp_path / "landmarks.json")


# ----- the check CI runs by name (tourism product T3) ------------------------------------------------------


def test_check_locales_passes_the_shipped_files_and_names_each_defect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """``eye-of-ra check-locales`` over the shipped catalogs, names file and lexicon, then over a copy with a
    French key removed and a name for an id the registry does not have (SYNTHETIC defects)."""
    from eye_of_ra.interfaces.cli import main  # noqa: PLC0415 - the command under test

    assert main(["check-locales"]) == 0
    shipped = capsys.readouterr().out
    assert (
        "RESULT: OK" in shipped
        and "catalog ar 1.5.0" in shipped
        and "portal catalog ar 1.1.1" in shipped
        and "guide catalog ar 1.0.1" in shipped
        and "question lexicon 0.3.0" in shipped
    )

    broken = tmp_path / "locales"
    broken.mkdir()
    for name in web_ui.LOCALE_FILES:
        (broken / name).write_bytes((web_ui.LOCALES_DIR / name).read_bytes())
    french = json.loads((broken / "fr.json").read_text(encoding="utf-8"))
    del french["messages"]["request.retry"]
    (broken / "fr.json").write_text(json.dumps(french, ensure_ascii=False), encoding="utf-8")
    names = json.loads((broken / "landmarks.json").read_text(encoding="utf-8"))
    names["names"]["lm_not_in_the_registry"] = {"fr": "Inconnu", "es": "Desconocido"}
    (broken / "landmarks.json").write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(web_ui, "LOCALES_DIR", broken)
    assert main(["check-locales"]) == 1
    found = capsys.readouterr().out
    assert "fr request.retry: missing" in found
    assert "names lm_not_in_the_registry: not an id of the registry" in found
    assert "RESULT: 2 issue(s)" in found

    (broken / "ar.json").write_text("{", encoding="utf-8")
    assert main(["check-locales"]) == 1
    assert "not readable JSON" in capsys.readouterr().err


def test_no_arabic_separator_can_be_read_as_the_digit_zero() -> None:
    """Review of T3 (L8): a middle dot beside an Arabic-Indic digit reads as the zero U+0660; beside a
    number the Arabic catalog uses a full stop or the Arabic comma."""
    number = r"(?:[\u0660-\u0669]|\{(?:count|size|images|sources|score|value|number|limit|lead|threshold)\})"
    beside = re.compile(rf"\u00b7\s*{number}|{number}\s*\u00b7")
    for key, message in CATALOGS[Locale.AR].messages.items():
        for text in [message] if isinstance(message, str) else list(message.values()):
            assert not beside.search(str(text)), key
