"""The per-language evaluation of tourism product T2 on the SYNTHETIC service: the three parts report per
language, compare every grouped answer with English, and count what must stay at zero. The command's refusals
are checked as well; its real run needs the built slice and is recorded in reports/."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from eye_of_ra.adapters.question_lexicon import read_question_cases
from eye_of_ra.application.multilingual import interpreter_for
from eye_of_ra.application.multilingual_eval import (
    Runner,
    evaluate_answers,
    evaluate_reading,
    evaluate_unknown,
    signature,
    unknown_questions,
)
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.locales import Locale
from eye_of_ra.domain.question_cases import Expectation, QuestionCase
from eye_of_ra.domain.question_language import InterpretationStatus, QuestionInterpreter
from eye_of_ra.domain.taxonomy import LandmarkRegistry
from eye_of_ra.interfaces.cli import main
from eye_of_ra.interfaces.composition import load_question_lexicon
from tests import fakes
from tests.api_world import DECODER, ApiWorld, build_world
from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.integration
CASES = REPO_ROOT / "data" / "corpus" / "eval" / "multilingual-0.2.0.json"
SPHINX = "lm_great_sphinx"


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory, registry: LandmarkRegistry) -> ApiWorld:
    return build_world(tmp_path_factory.mktemp("multilingual-eval"), registry)


@pytest.fixture(scope="module")
def interpreter(world: ApiWorld) -> QuestionInterpreter:
    return interpreter_for(world.pipeline, load_question_lexicon(Settings(_env_file=None)))


def _runner(world: ApiWorld, payload: bytes) -> Runner:
    image = DECODER.decode(payload)[0]
    return lambda question: world.pipeline.answer(image, question)


def test_reading_is_reported_per_language(interpreter: QuestionInterpreter) -> None:
    _header, cases = read_question_cases(CASES)
    report = evaluate_reading(interpreter, cases)
    assert list(report) == ["en", "fr", "es", "ar"]
    for locale, entry in report.items():
        assert entry["as_expected"] == entry["cases"] > 0 and entry["mismatches"] == [], locale
    wrong = QuestionCase(
        "x",
        Locale.FR,
        SPHINX,
        "probe",
        "Quand a-t-il été construit ?",
        Expectation(InterpretationStatus.AMBIGUOUS),
    )
    assert evaluate_reading(interpreter, [wrong])["fr"]["mismatches"] == [
        {"case_id": "x", "fields": ["status"]}
    ]


def test_answers_match_english_and_refusals_are_clean(
    world: ApiWorld, interpreter: QuestionInterpreter
) -> None:
    _header, cases = read_question_cases(CASES)
    chosen = [
        case for case in cases if case.landmark_id == SPHINX and (case.group_id or "").startswith("sph-")
    ]
    chosen += [
        case for case in cases if case.category in {"unsupported", "ambiguous_question", "wrong_landmark"}
    ]
    runners = {
        landmark: _runner(world, fakes.landmark_jpeg(landmark, 61)) for landmark in fakes.LANDMARK_COLOURS
    }
    report = evaluate_answers(interpreter, chosen, runners.get)
    assert report["skipped_cases"] == []
    per_language = report["per_language"]
    assert (
        per_language["en"]["english_as_asked"]["true"] == per_language["en"]["english_as_asked"]["cases"] > 0
    )
    for locale in ("fr", "es", "ar"):
        summary = per_language[locale]
        for key in ("same_as_english_form", "same_status_as_english", "refused_cleanly"):
            assert summary[key]["true"] == summary[key]["cases"] > 0, (locale, key)
        assert summary["non_english_statements"] == summary["citation_issues"] == 0, locale
        assert summary["answers_about_another_landmark"] == 0, locale


def test_a_landmark_without_a_photograph_is_skipped(interpreter: QuestionInterpreter) -> None:
    case = QuestionCase(
        "y", Locale.ES, SPHINX, "supported", "¿Dónde está?", Expectation(InterpretationStatus.INTERPRETED)
    )
    assert evaluate_answers(interpreter, [case], lambda _landmark: None)["skipped_cases"] == ["y"]


def test_unknown_photographs_are_answered_and_named_in_no_language(
    world: ApiWorld, interpreter: QuestionInterpreter, registry: LandmarkRegistry
) -> None:
    _header, cases = read_question_cases(CASES)
    questions = unknown_questions(cases, "sph-built-plain")
    assert set(questions) == set(Locale)
    runners = [_runner(world, fakes.distractor_jpeg(index)) for index in range(4)]
    runners.append(_runner(world, fakes.landmark_jpeg(SPHINX, 61)))
    names = [name for landmark in registry.landmarks for name in (landmark.name_en, landmark.name_ar)]
    report = evaluate_unknown(interpreter, questions, runners, names)
    for locale, entry in report.items():
        assert entry["photographs"] == 5 and entry["not_identified"] >= 3, locale
        assert entry["answered_when_not_identified"] == entry["landmark_named_when_not_identified"] == 0, (
            locale
        )


def test_the_signature_names_what_an_answer_says_and_cites(world: ApiWorld) -> None:
    found = signature(_runner(world, fakes.landmark_jpeg(SPHINX, 61))("When was it built?"))
    assert set(found) == {"status", "abstained", "sentences", "cited", "text_evidence", "notices"}
    assert found["cited"] and found["sentences"]


def test_the_command_refuses_to_overwrite_or_to_read_reserved_splits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    existing = tmp_path / "report.json"
    existing.write_text("{}", encoding="utf-8")
    assert main(["evaluate-multilingual", "--out", str(existing)]) == 2
    assert "never overwritten" in capsys.readouterr().err
    for split in ("test", "holdout"):
        assert (
            main(["evaluate-multilingual", "--splits", split, "--out", str(tmp_path / f"{split}.json")]) == 2
        )
        assert "only the val and calib splits" in capsys.readouterr().err
    broken = tmp_path / "cases.json"
    broken.write_text(json.dumps({"format": 1, "groups": [], "cases": []}), encoding="utf-8")
    assert main(["evaluate-multilingual", "--cases", str(broken), "--out", str(tmp_path / "x.json")]) == 2
    assert "no cases" in capsys.readouterr().err
    assert not (tmp_path / "x.json").exists() and not (tmp_path / "test.json").exists()
