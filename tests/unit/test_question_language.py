"""Questions in the visitor's language (tourism product T2): the interpreter, the lexicon and the development
cases. The lexicon and the cases are the shipped files; the defective files below are SYNTHETIC."""

from __future__ import annotations

import json
import time
import unicodedata
from pathlib import Path
from typing import Any

import pytest

from eye_of_ra.adapters.locale_files import read_catalogs
from eye_of_ra.adapters.question_lexicon import LexiconFileError, read_question_cases, read_question_lexicon
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.locales import Locale
from eye_of_ra.domain.question_analysis import QuestionIntent, analyse_question
from eye_of_ra.domain.question_cases import mismatches
from eye_of_ra.domain.question_language import (
    DIMENSIONS,
    MAX_TOKENS,
    WEEKDAYS_EN,
    Intent,
    InterpretationStatus,
    QuestionInterpreter,
    check_lexicon,
    fold,
)
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces import web_ui
from tests.conftest import REPO_ROOT

LEXICON_PATH = REPO_ROOT / "data" / "multilingual" / "question_lexicon.json"
CASES_PATH = REPO_ROOT / "data" / "corpus" / "eval" / "multilingual-0.2.0.json"
ALIASES_PATH = REPO_ROOT / "data" / "corpus" / "slice-0.2.0" / "aliases.json"
SLICE = ("lm_great_sphinx", "lm_hatshepsut_temple", "lm_abu_simbel_great_temple", "lm_qaitbay_citadel")
SPHINX = "lm_great_sphinx"
FR, ES, AR, EN = Locale.FR, Locale.ES, Locale.AR, Locale.EN


@pytest.fixture(scope="module")
def interpreter(registry: LandmarkRegistry) -> QuestionInterpreter:
    aliases = AliasTable.from_records(json.loads(ALIASES_PATH.read_text(encoding="utf-8")))
    names = {landmark.id: landmark.name_en for landmark in registry.landmarks}
    return QuestionInterpreter(read_question_lexicon(LEXICON_PATH), aliases, names)


@pytest.fixture(scope="module")
def english_aliases() -> AliasTable:
    return AliasTable.from_records(json.loads(ALIASES_PATH.read_text(encoding="utf-8")))


# ----- the shipped lexicon and cases --------------------------------------------------------------


def test_the_lexicon_covers_every_question_type_day_dimension_and_landmark() -> None:
    lexicon = read_question_lexicon(LEXICON_PATH)
    assert check_lexicon(lexicon, SLICE) == []
    assert set(lexicon.locales) == {FR, ES, AR}
    assert {item.review for item in lexicon.locales.values()} == {"draft"}, "no language has been reviewed"


def test_every_development_case_is_read_as_expected(interpreter: QuestionInterpreter) -> None:
    header, cases = read_question_cases(CASES_PATH)
    assert "DEVELOPMENT FIXTURES" in str(header["method"]) and header["review"] == "draft"
    assert {case.locale for case in cases} == set(Locale) and len(cases) >= 350
    wrong = {
        case.case_id: fields
        for case in cases
        if (fields := mismatches(case, interpreter.interpret(case.question, case.locale)))
    }
    assert wrong == {}


def test_every_english_form_has_its_type_in_the_english_answer_layer(
    interpreter: QuestionInterpreter, english_aliases: AliasTable
) -> None:
    expected = {
        Intent.DEFINITION: QuestionIntent.DEFINITION,
        Intent.BUILD_DATE: QuestionIntent.BUILD_DATE,
        Intent.BUILDER: QuestionIntent.BUILDER,
        Intent.LOCATION: QuestionIntent.LOCATION,
        Intent.OPENING_HOURS: QuestionIntent.OPENING_HOURS,
        Intent.OPENING_STATUS: QuestionIntent.OPENING_STATUS,
        Intent.PRICE: QuestionIntent.PRICE,
        Intent.ACCESS: QuestionIntent.ACCESS,
    }
    for subject in (None, SPHINX):
        for intent, english in expected.items():
            days = ((), (4,), (0, 6)) if intent in {Intent.OPENING_HOURS, Intent.OPENING_STATUS} else ((),)
            for weekdays in days:
                query = interpreter.english_question(intent, None, weekdays, subject)
                assert query is not None
                profile = analyse_question(query, SPHINX, english_aliases)
                assert profile.intent is english, query
                assert profile.weekdays == weekdays, query
                assert not profile.required_terms and not profile.other_landmark_ids, query
        for dimension in DIMENSIONS:
            query = interpreter.english_question(Intent.DIMENSION, dimension, (), subject)
            assert query is not None
            profile = analyse_question(query, SPHINX, english_aliases)
            assert profile.intent is QuestionIntent.DIMENSION and profile.dimensions == (dimension,), query
    # another landmark is named in the English form, so the answer layer treats it as such
    for intent in expected:
        query = interpreter.english_question(intent, None, (), "lm_karnak_temple")
        assert query is not None
        assert analyse_question(query, SPHINX, english_aliases).other_landmark_ids == ("lm_karnak_temple",)
    assert interpreter.english_question(Intent.OVERVIEW, None, (), None) is None
    named = interpreter.english_question(Intent.OVERVIEW, None, (), "lm_karnak_temple")
    assert named == "Tell me about the Karnak Temple."
    assert analyse_question(named, SPHINX, english_aliases).other_landmark_ids == ("lm_karnak_temple",)
    assert len(WEEKDAYS_EN) == 7


def test_every_example_question_of_the_page_is_understood(interpreter: QuestionInterpreter) -> None:
    catalogs = read_catalogs(web_ui.LOCALES_DIR)
    chips = {
        "ask.chip_overview": Intent.OVERVIEW,
        "ask.chip_built": Intent.BUILD_DATE,
        "ask.chip_builder": Intent.BUILDER,
        "ask.chip_where": Intent.LOCATION,
        "ask.chip_hours": Intent.OPENING_HOURS,
    }
    for locale in (FR, ES, AR):
        for key, intent in chips.items():
            text = catalogs[locale].messages[key]
            assert isinstance(text, str)
            reading = interpreter.interpret(text, locale)
            assert (reading.status, reading.intent) == (InterpretationStatus.INTERPRETED, intent), (
                locale,
                key,
            )


# ----- behaviour ----------------------------------------------------------------------------------


def test_english_is_used_exactly_as_asked(interpreter: QuestionInterpreter) -> None:
    for question in ("When was it built?", "ما هو أبو الهول؟", "Quand a-t-il été construit ?", "x"):
        reading = interpreter.interpret(question, EN)
        assert (reading.status, reading.query) == (InterpretationStatus.AS_ASKED, question)
    assert interpreter.interpret(None, EN).status is InterpretationStatus.OVERVIEW
    assert interpreter.interpret("   ", FR).status is InterpretationStatus.OVERVIEW


@pytest.mark.parametrize(
    ("locale", "question"),
    [
        (FR, "Quand le temple a-t-il été construit pour la reine ?"),
        (FR, "Quand a-t-il été restauré ?"),
        (FR, "Où se trouve la tombe du roi ?"),
        (ES, "¿Cuándo se construyó la nariz?"),
        (ES, "¿Quién construyó la primera pirámide del mundo?"),
        (AR, "متى بني الأنف؟"),
        (AR, "من بنى الهرم الأول في العالم؟"),
    ],
)
def test_a_question_with_anything_else_is_never_replaced_by_a_different_one(
    interpreter: QuestionInterpreter, locale: Locale, question: str
) -> None:
    reading = interpreter.interpret(question, locale)
    assert reading.status is InterpretationStatus.NOT_UNDERSTOOD and reading.query is None
    assert reading.unrecognized >= 1


def test_two_types_two_dimensions_or_two_landmarks_are_ambiguous(interpreter: QuestionInterpreter) -> None:
    for locale, question in (
        (FR, "Quel est le prix et quels sont les horaires ?"),
        (FR, "Quelle est sa hauteur et sa largeur ?"),
        (ES, "¿Dónde está y cuánto cuesta?"),
        (AR, "متى بني أبو الهول ومعبد الكرنك؟"),
    ):
        reading = interpreter.interpret(question, locale)
        assert (reading.status, reading.query) == (InterpretationStatus.AMBIGUOUS, None), question


def test_a_name_inside_a_longer_name_is_the_longer_one(interpreter: QuestionInterpreter) -> None:
    small = interpreter.interpret("Où se trouve le Petit Temple d'Abou Simbel ?", FR)
    assert small.mentioned == ("lm_abu_simbel_nefertari_temple",)
    great = interpreter.interpret("Où se trouve Abou Simbel ?", FR)
    assert great.mentioned == ("lm_abu_simbel_great_temple",)
    joined = interpreter.interpret("وأين يقع معبد الكرنك؟", AR)
    assert (joined.intent, joined.mentioned) == (Intent.LOCATION, ("lm_karnak_temple",))


def test_another_landmark_is_asked_about_by_its_english_name(interpreter: QuestionInterpreter) -> None:
    reading = interpreter.interpret("¿Quién construyó el Templo de Karnak?", ES)
    assert reading.mentioned == ("lm_karnak_temple",)
    assert reading.query == "Who built the Karnak Temple?"


def test_identity_does_not_depend_on_the_language(interpreter: QuestionInterpreter) -> None:
    questions = {
        FR: "Qui a construit le Grand Sphinx de Gizeh ?",
        ES: "¿Quién construyó la Gran Esfinge de Guiza?",
        AR: "من بنى أبو الهول؟",
        EN: "Who built the Great Sphinx of Giza?",
    }
    readings = {locale: interpreter.interpret(text, locale) for locale, text in questions.items()}
    assert {readings[locale].query for locale in (FR, ES, AR)} == {questions[EN]}
    assert {readings[locale].mentioned for locale in (FR, ES, AR)} == {(SPHINX,)}


def test_unicode_forms_and_arabic_marks_fold_to_the_same_words() -> None:
    composed = "Quand a-t-il été bâti ?"
    assert fold(composed) == fold(unicodedata.normalize("NFD", composed))
    assert fold("QU’EST-CE QUE C’EST ?") == ("qu", "est", "ce", "que", "c", "est")
    assert fold("مَتَى بُنِيَ أَبُو الهَوْلِ؟") == fold("متى بني ابو الهول")
    assert fold("متـــى") == fold("متى")
    assert fold("٣ و 3") == ("٣", "و", "3"), "digits are kept, in either script"


def test_a_question_in_english_on_another_page_is_read_as_english(interpreter: QuestionInterpreter) -> None:
    reading = interpreter.interpret("Who built it?", AR)
    assert (reading.status, reading.query) == (InterpretationStatus.ENGLISH, "Who built it?")
    german = interpreter.interpret("Wer hat es gebaut?", FR)
    assert german.status is InterpretationStatus.NOT_UNDERSTOOD


def test_interpretation_is_bounded(interpreter: QuestionInterpreter) -> None:
    long_question = " ".join(["quand"] * (MAX_TOKENS + 1))
    assert interpreter.interpret(long_question, FR).status is InterpretationStatus.NOT_UNDERSTOOD
    worst = " ".join(["quand construit"] * (MAX_TOKENS // 2))
    started = time.perf_counter()
    for _ in range(20):
        interpreter.interpret(worst, FR)
    assert (time.perf_counter() - started) / 20 < 0.25, "one interpretation takes far less than a request"


# ----- reading the files fails closed (SYNTHETIC defective files) ---------------------------------


def _write(tmp_path: Path, change: Any) -> Path:
    data = json.loads(LEXICON_PATH.read_text(encoding="utf-8"))
    change(data)
    path = tmp_path / "lexicon.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(format=2),
        lambda d: d.update(version="1"),
        lambda d: d["locales"].update(en=d["locales"]["fr"]),
        lambda d: d["locales"].update(de=d["locales"]["fr"]),
        lambda d: d["locales"]["fr"].update(review="approved"),
        lambda d: d["locales"]["fr"]["intents"].update(history=[[["histoire"]]]),
        lambda d: d["locales"]["fr"]["intents"].update(dimension=[[["hauteur"]]]),
        lambda d: d["locales"]["fr"]["intents"].update(price=[]),
        lambda d: d["locales"]["fr"]["intents"].update(price=[[["!!!"]]]),
        lambda d: d["locales"]["fr"].update(weekdays=d["locales"]["fr"]["weekdays"][:6]),
        lambda d: d["locales"]["fr"]["dimensions"].pop("weight"),
        lambda d: d["locales"]["fr"].update(fillers=["un deux trois quatre"]),
        lambda d: d["locales"]["fr"].update(prefixes=["abcd"]),
        lambda d: d["locales"]["fr"].update(names={}),
        # focused post-fix review: a retired or misspelt field is never ignored
        lambda d: d["locales"]["fr"].update(plural_determiners=["les"]),
        lambda d: d.update(starters=["when"]),
        lambda d: d["locales"]["fr"].update(intent_fillers={"history": ["été"]}),
        lambda d: d["locales"]["fr"].update(intent_fillers=["été"]),
        lambda d: d["locales"]["es"].update(generic_determiners=["una gran"]),
        lambda d: d["locales"]["es"].update(demonstratives=[""]),
        lambda d: d["locales"]["fr"].update(interrogatives=["lequel"]),
        lambda d: d["locales"]["fr"].update(refused=["?"]),
    ],
)
def test_a_defective_lexicon_is_refused(tmp_path: Path, change: Any) -> None:
    with pytest.raises(LexiconFileError):
        read_question_lexicon(_write(tmp_path, change))


def test_an_unreadable_lexicon_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "lexicon.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(LexiconFileError):
        read_question_lexicon(path)
    with pytest.raises(LexiconFileError):
        read_question_lexicon(tmp_path / "missing.json")


def test_a_lexicon_without_a_question_type_or_a_name_is_reported(tmp_path: Path) -> None:
    lexicon = read_question_lexicon(
        _write(tmp_path, lambda d: d["locales"]["es"]["names"].pop("lm_qaitbay_citadel"))
    )
    assert [issue.render() for issue in check_lexicon(lexicon, SLICE)] == [
        "es names.lm_qaitbay_citadel: no name"
    ]


def test_duplicate_or_malformed_cases_are_refused(tmp_path: Path) -> None:
    data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    data["cases"].append(dict(data["cases"][0]))
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(LexiconFileError):
        read_question_cases(path)
    data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    data["cases"][0]["expect"]["status"] = "maybe"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(LexiconFileError):
        read_question_cases(path)


def test_names_of_landmarks_the_registry_does_not_hold_are_refused(
    tmp_path: Path, english_aliases: AliasTable, registry: LandmarkRegistry
) -> None:
    from eye_of_ra.domain.errors import DomainError  # noqa: PLC0415 - only this test

    lexicon = read_question_lexicon(
        _write(tmp_path, lambda d: d["locales"]["fr"]["names"].update(lm_atlantis=["Atlantide"]))
    )
    names = {landmark.id: landmark.name_en for landmark in registry.landmarks}
    with pytest.raises(DomainError):
        QuestionInterpreter(lexicon, english_aliases, names)


@pytest.mark.parametrize(
    ("locale", "question", "status"),
    [
        (FR, "Combien coûte une photo ?", InterpretationStatus.NOT_UNDERSTOOD),
        (AR, "هل هو مفتوح اليوم؟", InterpretationStatus.NOT_UNDERSTOOD),
        (AR, "ما هو العرض؟", InterpretationStatus.NOT_UNDERSTOOD),
        (ES, "¿Abre el lunes o el martes?", InterpretationStatus.NOT_UNDERSTOOD),
        (FR, "Où sont les sphinx ?", InterpretationStatus.NOT_UNDERSTOOD),
        (FR, "Qu'est-ce que c'est et quand a-t-il été construit ?", InterpretationStatus.AMBIGUOUS),
        (AR, "ما هو أبو الهول وكم ارتفاعه؟", InterpretationStatus.AMBIGUOUS),
        (AR, "متى بني من فضلك؟", InterpretationStatus.INTERPRETED),
        (AR, "متى بني الهرم الأكبر؟", InterpretationStatus.INTERPRETED),
        (FR, "What’s this?", InterpretationStatus.ENGLISH),
        (FR, "What is the ticket price?", InterpretationStatus.ENGLISH),
    ],
)
def test_the_findings_of_the_t2_review_stay_fixed(
    interpreter: QuestionInterpreter, locale: Locale, question: str, status: InterpretationStatus
) -> None:
    assert interpreter.interpret(question, locale).status is status


def test_an_overview_that_names_a_landmark_asks_about_it(interpreter: QuestionInterpreter) -> None:
    reading = interpreter.interpret("Parlez-moi de la pyramide de Khéphren", FR)
    assert (reading.intent, reading.query) == (Intent.OVERVIEW, "Tell me about the Pyramid of Khafre.")
    assert interpreter.interpret("Parlez-moi de ce monument", FR).query is None


def test_the_arabic_article_never_makes_a_filler_of_a_word(
    english_aliases: AliasTable, registry: LandmarkRegistry
) -> None:
    """Pinned in the code, not only in the data: even if day were listed as a filler, the day (today) is not
    that filler, because the article is not a conjunction (review of T2, H2)."""
    import dataclasses  # noqa: PLC0415 - only this test

    lexicon = read_question_lexicon(LEXICON_PATH)
    arabic = lexicon.locales[AR]
    widened = dataclasses.replace(arabic, fillers=arabic.fillers | {"يوم"})
    names = {landmark.id: landmark.name_en for landmark in registry.landmarks}
    interpreter = QuestionInterpreter(
        dataclasses.replace(lexicon, locales={**lexicon.locales, AR: widened}), english_aliases, names
    )
    assert interpreter.interpret("هل هو مفتوح يوم؟", AR).status is InterpretationStatus.INTERPRETED
    assert interpreter.interpret("هل هو مفتوح اليوم؟", AR).status is InterpretationStatus.NOT_UNDERSTOOD


# ----- focused post-fix review of T2: uncertainty abstains -----------------------------------------


def _with(
    english_aliases: AliasTable, registry: LandmarkRegistry, locale: Locale, **changes: Any
) -> QuestionInterpreter:
    """The shipped lexicon with one language changed (to pin a rule in the code, not only in the data)."""
    import dataclasses  # noqa: PLC0415 - only these tests

    lexicon = read_question_lexicon(LEXICON_PATH)
    changed = dataclasses.replace(lexicon.locales[locale], **changes)
    names = {landmark.id: landmark.name_en for landmark in registry.landmarks}
    return QuestionInterpreter(
        dataclasses.replace(lexicon, locales={**lexicon.locales, locale: changed}), english_aliases, names
    )


@pytest.mark.parametrize(
    ("locale", "question"),
    [
        (FR, "Quelle heure est-il ?"),
        (ES, "¿Qué hora es?"),
        (FR, "Quelle date est-on ?"),
        (ES, "¿Por qué está cerrado?"),
        (FR, "Décris son entrée"),
        (ES, "¿Cuántas entradas tiene?"),
        (ES, "Vale, ¿qué es esto?"),
        (AR, "هل يمكن الدخول؟"),
        (AR, "حدثني عن الرسوم"),
        (AR, "كم طول الصف؟"),
        (FR, "Est-il ouvert en été ?"),
        (FR, "Quelle était la hauteur ?"),
        (AR, "كم كان ارتفاعه؟"),
        (FR, "Quel endroit est ouvert ?"),
        (ES, "¿Cuál está abierto?"),
        (FR, "Qu'est-ce qu'un sphinx ?"),
        (ES, "¿Está abierta esa esfinge?"),
        (ES, "Describe la entrada"),
        (AR, "هل يوجد؟"),
        (FR, "Comment s'y rendre en bus ?"),
        (FR, "Est-il ouvert ce lundi ?"),
        (FR, "Est-il ouvert le lundi et fermé le mardi ?"),
        (ES, "Quiero una entrada"),
        (FR, "D'où est-il ?"),
        (ES, "¿Qué tamaño tiene el sitio?"),
    ],
)
def test_a_question_the_review_found_rewritten_is_not_answered(
    interpreter: QuestionInterpreter, locale: Locale, question: str
) -> None:
    reading = interpreter.interpret(question, locale)
    assert (reading.status, reading.query) == (InterpretationStatus.NOT_UNDERSTOOD, None), question


@pytest.mark.parametrize(
    ("locale", "question"),
    [
        (FR, "Qu'est-ce que c'est ? Quand a-t-il été construit ?"),
        (FR, "Qu'est-ce que c'est, quand a-t-il été construit ?"),
        (ES, "Hola, ¿qué es esto? ¿Cuándo abre?"),
        (AR, "ما هذا؟ متى بني؟"),
        (FR, "Qui a construit ce monument et le Sphinx ?"),
        (FR, "Qui a construit le Sphinx et ce monument ?"),
        (ES, "¿Quién construyó esto y la Esfinge?"),
        (AR, "من بنى هذا وأبو الهول؟"),
        (AR, "من بنى أبو الهول وهذا؟"),
    ],
)
def test_two_questions_or_two_subjects_are_ambiguous(
    interpreter: QuestionInterpreter, locale: Locale, question: str
) -> None:
    reading = interpreter.interpret(question, locale)
    assert (reading.status, reading.query) == (InterpretationStatus.AMBIGUOUS, None), question


def test_a_follow_up_that_opens_with_a_coordinator_is_one_question(interpreter: QuestionInterpreter) -> None:
    follow_ups = ((FR, "Et le Sphinx, quand a-t-il été construit ?"), (AR, "وأبو الهول، متى بني؟"))
    for locale, question in follow_ups:
        reading = interpreter.interpret(question, locale)
        assert (reading.intent, reading.mentioned) == (Intent.BUILD_DATE, (SPHINX,)), question


def test_a_rule_holds_its_groups_on_separate_words_of_one_sentence(interpreter: QuestionInterpreter) -> None:
    # ``quelle date`` and ``date`` are one span, not two groups; ``Quand ?`` and ``construit`` two sentences
    assert interpreter.interpret("Quelle date est-on ?", FR).status is InterpretationStatus.NOT_UNDERSTOOD
    two_sentences = interpreter.interpret("Quand ? Il a été construit.", FR)
    assert two_sentences.status is InterpretationStatus.NOT_UNDERSTOOD
    assert interpreter.interpret("En quelle année date-t-il ?", FR).intent is Intent.BUILD_DATE
    # a question-type phrasing never spans two sentences (``quand ouvre`` is not in ``Quand ? Ouvre-t-il``)
    fragments = interpreter.interpret("Quand ? Ouvre-t-il le lundi ?", FR)
    assert fragments.status is InterpretationStatus.NOT_UNDERSTOOD


def test_determiners_are_read_with_their_accents(interpreter: QuestionInterpreter) -> None:
    # ``está`` (is) is not the demonstrative ``esta``: the name after it is the landmark
    named = interpreter.interpret("¿Dónde está Abu Simbel?", ES)
    assert named.mentioned == ("lm_abu_simbel_great_temple",)
    generic = ((ES, "¿Está abierta esta esfinge?"), (FR, "Qui a construit une grande pyramide ?"))
    for locale, question in generic:
        reading = interpreter.interpret(question, locale)
        assert (reading.status, reading.mentioned) == (InterpretationStatus.NOT_UNDERSTOOD, ()), question


def test_a_day_next_to_a_demonstrative_is_one_date(interpreter: QuestionInterpreter) -> None:
    for locale, question in ((FR, "Est-il ouvert ce lundi ?"), (ES, "¿Está abierto este lunes?")):
        assert interpreter.interpret(question, locale).status is InterpretationStatus.NOT_UNDERSTOOD
    assert interpreter.interpret("هل هو مفتوح الجمعة هذه؟", AR).status is InterpretationStatus.NOT_UNDERSTOOD
    plural = interpreter.interpret("Est-il ouvert les lundis ?", FR)
    assert (plural.intent, plural.weekdays) == (Intent.OPENING_STATUS, (0,))


def test_an_interrogative_is_understood_except_in_a_yes_or_no_question(
    interpreter: QuestionInterpreter,
) -> None:
    assert interpreter.interpret("¿Cuál es el horario?", ES).intent is Intent.OPENING_HOURS
    assert interpreter.interpret("¿Cuál está abierto?", ES).status is InterpretationStatus.NOT_UNDERSTOOD
    assert interpreter.interpret("ما الذي يفتح يوم الجمعة؟", AR).status is InterpretationStatus.NOT_UNDERSTOOD


def test_some_words_are_understood_only_in_one_question_type(interpreter: QuestionInterpreter) -> None:
    assert interpreter.interpret("Quand a-t-il été construit ?", FR).intent is Intent.BUILD_DATE
    assert interpreter.interpret("Combien coûte l'entrée ?", FR).intent is Intent.PRICE
    assert interpreter.interpret("ما هي رسوم الدخول؟", AR).intent is Intent.PRICE
    for locale, question in ((FR, "Quelle était la hauteur ?"), (ES, "Describa la entrada")):
        assert interpreter.interpret(question, locale).status is InterpretationStatus.NOT_UNDERSTOOD


def test_the_review_rules_are_pinned_in_the_code(
    english_aliases: AliasTable, registry: LandmarkRegistry
) -> None:
    """What the refused list and the interrogatives decide: without them the same questions are read (as
    the review found), with them they are not (SYNTHETIC changes of the shipped lexicon)."""
    no_refusal = _with(english_aliases, registry, FR, refused=())
    refused = no_refusal.interpret("D'où est-il ?", FR)
    assert refused.status is InterpretationStatus.INTERPRETED, "the refused list"
    # Spanish *why* has two guards: *por qué* is refused, and *por* is not a filler on its own
    why = _with(english_aliases, registry, ES, refused=()).interpret("¿Por qué es gratis?", ES)
    assert why.status is InterpretationStatus.NOT_UNDERSTOOD, "por is not a filler"
    shipped = _with(english_aliases, registry, ES)
    assert shipped.interpret("¿Cuál está abierto?", ES).status is InterpretationStatus.NOT_UNDERSTOOD
    plain = _with(english_aliases, registry, ES, interrogatives=frozenset())
    which = plain.interpret("¿Cuál está abierto?", ES)
    assert which.status is InterpretationStatus.INTERPRETED, "the interrogatives"


def test_an_english_starter_must_not_be_a_word_of_another_language(
    tmp_path: Path, english_aliases: AliasTable, registry: LandmarkRegistry
) -> None:
    lexicon = read_question_lexicon(_write(tmp_path, lambda d: d["english_starters"].append("describe")))
    assert [issue.render() for issue in check_lexicon(lexicon, SLICE)] == [
        "es describe: an English starter that is a word of this language"
    ]
    names = {landmark.id: landmark.name_en for landmark in registry.landmarks}
    reading = QuestionInterpreter(lexicon, english_aliases, names).interpret("Describe la entrada", ES)
    assert reading.status is InterpretationStatus.ENGLISH, "why the check exists (review of T2, M6)"
