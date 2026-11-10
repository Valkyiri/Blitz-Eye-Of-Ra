"""Regression tests for the Milestone 8 correction: conditions of time, monument versus site, the six
verification results of a claim, source reliability, consistency with recognition and hostile input. Every
passage is SYNTHETIC text written for the test; the registry is the real one."""

from __future__ import annotations

import dataclasses
from datetime import date
from typing import Any

import pytest

from eye_of_ra.domain import grounding
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.answer_generation import (
    CONFLICTING_SOURCES,
    FIGURE_WITHHELD,
    LIVE_UNAVAILABLE,
    LOW_CONFIDENCE_NOTICE,
    OTHER_LANDMARK,
    PREMISE_UNCONFIRMED,
    STALE_EVIDENCE,
    TIME_SENSITIVE,
    UNCATALOGUED_SOURCE,
    VERIFICATION_WITHHELD,
    WIDER_SCOPE,
    generate_answer,
)
from eye_of_ra.domain.answers import AnswerStatus, ClaimKind, GroundedAnswer
from eye_of_ra.domain.corroboration import (
    FactualSupport,
    independent,
    near_duplicate,
    values_agree,
    values_disagree,
)
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.evidence import EvidencePack, ImageEvidence, SiteHint, TextEvidence
from eye_of_ra.domain.grounding import Check, ClaimOutcome, VerificationReport, enforce, verify_claims
from eye_of_ra.domain.question_analysis import (
    QuestionIntent,
    analyse_question,
    clock_times,
    counted_values,
    money_amounts,
    names_builder,
    names_doer,
    number_near,
    stated_years,
    states_opening,
    states_reason,
    weekly_schedule,
)
from eye_of_ra.domain.recognition import Hypothesis, Identified, Unknown, UnknownReason
from eye_of_ra.domain.records import ViewType
from eye_of_ra.domain.safety import CONTROL_CHARACTERS, text_risks
from eye_of_ra.domain.source_statements import SourceClass, SourceInfo, source_class
from eye_of_ra.domain.statement_scope import (
    QuestionScope,
    StatementScope,
    landmark_names,
    question_scope,
    scope_conflict,
    statement_scope,
)
from eye_of_ra.domain.taxonomy import LandmarkRegistry

QAITBAY = "lm_qaitbay_citadel"
SPHINX = "lm_great_sphinx"
ABU = "lm_abu_simbel_great_temple"
TODAY = date(2026, 11, 10)
RETRIEVED = "2026-11-09T10:00:00Z"
Q_WIKI, Q_WIKI2, Q_GUIDE, Q_GUIDE2 = (
    "wiki:Citadel of Qaitbay@7",
    "wiki:Alexandria@3",
    "wikivoyage:Alexandria@9",
    "wikivoyage:Egypt@4",
)
A_WIKI, S_WIKI, S_DATA = "wiki:Abu Simbel@11", "wiki:Great Sphinx of Giza@2", "wikidata:Q130958@8"
OUTSIDE = "blog:somewhere@1"
SOURCES = {
    Q_WIKI: SourceInfo(Q_WIKI, "Citadel of Qaitbay", "Wikipedia", "wikipedia", retrieved_at=RETRIEVED),
    Q_WIKI2: SourceInfo(Q_WIKI2, "Alexandria", "Wikipedia", "wikipedia", retrieved_at=RETRIEVED),
    Q_GUIDE: SourceInfo(Q_GUIDE, "Alexandria", "Wikivoyage", "wikivoyage", retrieved_at=RETRIEVED),
    Q_GUIDE2: SourceInfo(Q_GUIDE2, "Egypt", "Another Guide", "wikivoyage", retrieved_at=RETRIEVED),
    A_WIKI: SourceInfo(A_WIKI, "Abu Simbel", "Wikipedia", "wikipedia", retrieved_at=RETRIEVED),
    S_WIKI: SourceInfo(S_WIKI, "Great Sphinx of Giza", "Wikipedia", "wikipedia", retrieved_at=RETRIEVED),
    S_DATA: SourceInfo(S_DATA, "The Great Sphinx", "Wikidata", "wikidata", retrieved_at=RETRIEVED),
}
LEAD = (
    "The Citadel of Qaitbay is a 15th-century fortress in Alexandria. It was built from 1477 to 1479 AD by "
    "Sultan of Egypt al-Ashraf Qaitbay."
)
OPEN = "The Citadel of Qaitbay is a fortress in Alexandria. The Citadel is now open to the public."
COLLECTIVE = "On 16 April 1966 the last block was removed. In total the temples were cut into 1,036 blocks."
INDIVIDUAL = (
    "By the end of 1966, the reassembly of the 235 blocks making up the Small Temple was completed. Six "
    "weeks later, the reassembly of the 807 blocks making up the Great Temple was completed."
)
GREAT_TEMPLE_COUNT = (
    "Six weeks later, the reassembly of the 807 blocks making up the Great Temple was completed."
)
GREAT_TEMPLE_QUESTION = "How many blocks was the Great Temple cut into for the move?"


@pytest.fixture(scope="module")
def aliases(registry: LandmarkRegistry) -> AliasTable:
    return AliasTable.from_registry(registry)


def _passage(
    chunk_id: str,
    doc_id: str,
    text: str,
    landmark: str = QAITBAY,
    *,
    scope: str = "landmark",
    section: str = "Lead",
    **extra: Any,
) -> TextEvidence:
    return TextEvidence(
        chunk_id=chunk_id,
        doc_id=doc_id,
        landmark_id=extra.pop("landmark_id", landmark),
        text=text,
        source_url=extra.pop("source_url", "https://example.invalid/source"),
        license=extra.pop("license", "CC-BY-SA-4.0"),
        attribution_text="Synthetic contributors, CC BY-SA 4.0",
        lang="en",
        score=1.0,
        position=0,
        section=section,
        scope=scope,
        **extra,
    )


def _listing(
    chunk_id: str, body: str, doc_id: str = Q_GUIDE, head: str = "1 Citadel of Qaitbay, Ras el-Tin."
) -> TextEvidence:
    return _passage(chunk_id, doc_id, f"{head} {body}", scope="mention", section="See")


def _pack(*passages: TextEvidence, landmark: str = QAITBAY, confidence: float = 0.9) -> EvidencePack:
    decision = Identified((Hypothesis(landmark, "site", 0.9, confidence),), confidence=confidence)
    visual = (
        ImageEvidence(
            "img_000000000000000a", landmark, 0.9, ViewType.FACADE, "https://example.invalid/a", "CC0-1.0"
        ),
        ImageEvidence(
            "img_000000000000000b", landmark, 0.8, ViewType.FACADE, "https://example.invalid/b", "CC0-1.0"
        ),
    )
    return EvidencePack(decision, visual, passages)


def _generate(
    pack: EvidencePack, registry: LandmarkRegistry, aliases: AliasTable, question: str | None
) -> GroundedAnswer:
    return generate_answer(pack, registry, question, aliases=aliases, sources=SOURCES, today=TODAY)


def _verify(
    answer: GroundedAnswer,
    pack: EvidencePack,
    registry: LandmarkRegistry,
    aliases: AliasTable,
    question: str | None,
    **kwargs: Any,
) -> VerificationReport:
    kwargs.setdefault("sources", SOURCES)
    return verify_claims(answer, pack, registry, question=question, aliases=aliases, today=TODAY, **kwargs)


def _ask(
    pack: EvidencePack, registry: LandmarkRegistry, aliases: AliasTable, question: str | None
) -> tuple[GroundedAnswer, VerificationReport]:
    """Generate and verify; the generator's own answers always pass the verifier."""
    answer = _generate(pack, registry, aliases, question)
    report = _verify(answer, pack, registry, aliases, question)
    assert report.ok, [issue.render() for issue in report.issues]
    return answer, report


def _quotes(answer: GroundedAnswer) -> list[str]:
    return [claim.quote or "" for claim in answer.source_claims()]


def _statement_verdicts(report: VerificationReport) -> list[grounding.ClaimVerdict]:
    return [verdict for verdict in report.verdicts if verdict.kind is ClaimKind.SOURCE_STATEMENT]


# --- 3.1 a question conditioned on a day or a period --------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        *(f"Is the Citadel of Qaitbay open on {day}s?" for day in ("Monday", "Tuesday", "Wednesday")),
        *(
            f"Is the Citadel of Qaitbay open on {day}s?"
            for day in ("Thursday", "Friday", "Saturday", "Sunday")
        ),
        "Is the Citadel of Qaitbay open at weekends?",
        "Which days is the Citadel of Qaitbay open?",
        "Is the Citadel of Qaitbay open during Ramadan?",
        "Is the Citadel of Qaitbay open in January?",
    ],
)
def test_a_generic_opening_statement_does_not_answer_a_question_about_a_day_or_period(
    registry: LandmarkRegistry, aliases: AliasTable, question: str
) -> None:
    pack = _pack(_passage("chk_open00000001", Q_WIKI, OPEN))
    answer, _report = _ask(pack, registry, aliases, question)
    assert answer.status is AnswerStatus.UNANSWERED and not answer.source_claims()
    assert "open to the public" not in answer.full_text
    # the day is a condition the evidence has to state, not a premise that may be set aside
    assert PREMISE_UNCONFIRMED not in answer.notice_codes
    assert analyse_question(question, QAITBAY, aliases).conditioned


def test_opening_status_hours_and_weekday_schedule_are_different_questions(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    status = analyse_question("Is the Citadel of Qaitbay open to the public?", QAITBAY, aliases)
    hours = analyse_question("What are the opening hours of the Citadel of Qaitbay?", QAITBAY, aliases)
    friday = analyse_question("Is the Citadel of Qaitbay open on Fridays?", QAITBAY, aliases)
    assert status.intent is QuestionIntent.OPENING_STATUS and not status.conditioned
    assert hours.intent is QuestionIntent.OPENING_HOURS and not hours.conditioned
    assert friday.intent is QuestionIntent.OPENING_STATUS and friday.weekdays == (4,)
    assert status.time_sensitive and hours.time_sensitive and friday.time_sensitive

    pack = _pack(_passage("chk_open00000001", Q_WIKI, OPEN))
    # whether it is open: the generic statement answers it, dated, never as current fact
    answer, report = _ask(pack, registry, aliases, "Is the Citadel of Qaitbay open to the public?")
    assert _quotes(answer) == ["The Citadel is now open to the public."]
    claim = answer.source_claims()[0]
    assert claim.time_sensitive and claim.as_of == "2026-11-09" and "no update date" in claim.text
    assert answer.status is AnswerStatus.QUALIFIED and TIME_SENSITIVE in answer.notice_codes
    verdict = _statement_verdicts(report)[0]
    assert verdict.temporal_support is Check.PASSED and verdict.outcome is ClaimOutcome.QUALIFIED
    # at what time: the same statement holds no time of day, so no hours are invented from it
    hours_answer, _ = _ask(pack, registry, aliases, "What are the opening hours of the Citadel of Qaitbay?")
    assert not hours_answer.source_claims() and hours_answer.status is AnswerStatus.UNANSWERED


@pytest.mark.parametrize(
    ("body", "quoted"),
    [
        ("Sa-Th 9AM-5PM, closed on Fridays. LE150. (updated Oct 2024)", "Sa-Th 9AM-5PM, closed on Fridays."),
        ("Daily 9AM-8PM. LE150. (updated Oct 2024)", "Daily 9AM-8PM."),
        ("Open Monday to Saturday 9AM-4PM. LE150. (updated Oct 2024)", "Open Monday to Saturday 9AM-4PM."),
    ],
)
def test_a_schedule_by_day_of_the_week_answers_a_weekday_question_with_its_date(
    registry: LandmarkRegistry, aliases: AliasTable, body: str, quoted: str
) -> None:
    pack = _pack(_passage("chk_open00000001", Q_WIKI, OPEN), _listing("chk_list00000001", body))
    answer, report = _ask(pack, registry, aliases, "Is the Citadel of Qaitbay open on Fridays?")
    assert _quotes(answer) == [quoted]  # the schedule, not the generic statement and not the price
    claim = answer.source_claims()[0]
    assert claim.as_of == "Oct 2024" and "as last updated Oct 2024" in claim.text
    assert answer.status is AnswerStatus.QUALIFIED and TIME_SENSITIVE in answer.notice_codes
    assert _statement_verdicts(report)[0].temporal_support is Check.PASSED


def test_missing_and_outdated_schedules_are_not_answered(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    question = "Is the Citadel of Qaitbay open on Fridays?"
    no_hours = _pack(_listing("chk_list00000001", "LE150 for foreigners. (updated Oct 2024)"))
    answer, _ = _ask(no_hours, registry, aliases, question)
    assert not answer.source_claims() and "LE150" not in answer.full_text
    outdated = _pack(_listing("chk_list00000001", "Daily 9AM-8PM. (updated Nov 2018)"))
    old, _ = _ask(outdated, registry, aliases, question)
    assert not old.source_claims() and STALE_EVIDENCE in old.notice_codes and "9AM" not in old.full_text
    assert "Nov 2018" in old.full_text
    # whether it is open today is live information: not even a dated schedule establishes it
    current = _pack(_listing("chk_list00000001", "Daily 9AM-8PM. (updated Oct 2024)"))
    today, _ = _ask(current, registry, aliases, "Is the Citadel of Qaitbay open today?")
    assert not today.source_claims() and LIVE_UNAVAILABLE in today.notice_codes


def test_conflicting_schedules_are_shown_as_disputed(registry: LandmarkRegistry, aliases: AliasTable) -> None:
    pack = _pack(
        _listing("chk_list00000001", "Daily 9AM-8PM. (updated Oct 2024)"),
        _listing("chk_list00000002", "Daily 8AM-4PM. (updated Jan 2025)", Q_GUIDE2, "1 Citadel of Qaitbay."),
    )
    question = "What are the opening hours of the Citadel of Qaitbay?"
    answer, report = _ask(pack, registry, aliases, question)
    assert sorted(_quotes(answer)) == ["Daily 8AM-4PM.", "Daily 9AM-8PM."]
    assert all(claim.disputed and claim.contradicted_by for claim in answer.source_claims())
    assert CONFLICTING_SOURCES in answer.notice_codes and answer.status is AnswerStatus.QUALIFIED
    for verdict in _statement_verdicts(report):
        assert (
            verdict.factual_support is FactualSupport.DISPUTED and verdict.outcome is ClaimOutcome.QUALIFIED
        )
    hidden = dataclasses.replace(
        answer,
        notices=tuple(notice for notice in answer.notices if notice.code != CONFLICTING_SOURCES),
        claims=tuple(
            dataclasses.replace(claim, disputed=False, contradicted_by=()) for claim in answer.claims
        ),
    )
    concealed = _verify(hidden, pack, registry, aliases, question)
    assert {issue.code for issue in concealed.issues} == {grounding.UNDISCLOSED_CONFLICT}
    assert all(v.factual_support is FactualSupport.UNSUPPORTED for v in _statement_verdicts(concealed))


@pytest.mark.parametrize(("stamp", "quoted"), [("Nov 2018", False), ("Oct 2024", True)])
def test_a_guide_entry_named_by_the_question_is_used_even_in_a_passage_about_other_landmarks(
    registry: LandmarkRegistry, aliases: AliasTable, stamp: str, quoted: bool
) -> None:
    """The show's entry stands in a passage that also names another registry landmark. The question names
    the entry, so its statements are about what was asked: a recent price is quoted with the entry and its
    date, and an old one is withheld *with* the notice that a stale statement exists."""
    show = (
        "1 Citadel Sound and Light Show, by the harbour gate. Daily 7PM in English. LE130. The same "
        f"company runs shows at the Great Sphinx of Giza. (updated {stamp})"
    )
    passage = _passage("chk_show00000001", Q_GUIDE, show, scope="mention", section="Do")
    pack = _pack(_passage("chk_lead00000001", Q_WIKI, LEAD), passage)
    question = "How much is the Sound and Light show at the Citadel of Qaitbay?"
    answer, _report = _ask(pack, registry, aliases, question)
    if quoted:
        claim = answer.source_claims()[0]
        assert claim.quote == "LE130." and claim.listing == "Citadel Sound and Light Show"
        assert claim.as_of == "Oct 2024" and TIME_SENSITIVE in answer.notice_codes
    else:
        assert not answer.source_claims() and STALE_EVIDENCE in answer.notice_codes
        assert "LE130" not in answer.full_text and "Nov 2018" in answer.full_text
    # a question that does not name the entry gets nothing from it
    entrance, _ = _ask(pack, registry, aliases, "How much is the entrance to the Citadel of Qaitbay?")
    assert not entrance.source_claims() and STALE_EVIDENCE not in entrance.notice_codes


def test_schedule_and_clock_parsing() -> None:
    assert weekly_schedule("Daily 9AM-8PM.") == frozenset(range(7))
    assert weekly_schedule("Sa-Th 9AM-5PM") == frozenset({5, 6, 0, 1, 2, 3})
    assert weekly_schedule("Monday to Friday 8:00-17:00") == frozenset(range(5))
    assert weekly_schedule("Open Fri 9AM") == frozenset({4})
    for no_schedule in (
        "The temple is now open to the public.",
        "the rays of the sun reach it",
        "We sat there",
    ):
        assert weekly_schedule(no_schedule) is None
    assert clock_times("Daily 9AM-8PM, shows at 19:30") == (540.0, 1200.0, 1170.0)
    assert money_amounts("Citadel LE150 for foreigners and 60 Egyptian pounds for residents") == (150.0, 60.0)
    assert states_opening("Daily 9AM-8PM.") and states_opening("It is closed for restoration.")
    assert not states_opening("Citadel LE150 for foreigners.")


# --- 3.2 the monument and the site ------------------------------------------------------------------------


def _abu(chunk_id: str, text: str, section: str) -> TextEvidence:
    return _passage(chunk_id, A_WIKI, text, ABU, scope="site", section=section)


def _cutting() -> TextEvidence:
    return _abu("chk_cut000000001", COLLECTIVE, "History/Relocation/Cutting free the temples")


def _reassembly() -> TextEvidence:
    return _abu("chk_asm000000001", INDIVIDUAL, "History/Relocation/Reassembling the temples")


def test_names_of_a_monument_and_of_its_site_are_told_apart(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    landmark = registry.landmark(ABU)
    assert landmark is not None
    names = landmark_names(registry, landmark, aliases)
    assert names.site_label == "Abu Simbel"
    assert names.names_monument("the Great Temple was moved") and names.names_monument(
        "Great Temple of Abu Simbel"
    )
    assert not names.names_monument("Abu Simbel is a historic site") and names.names_site(
        "Abu Simbel is a site"
    )
    assert question_scope(GREAT_TEMPLE_QUESTION, names) is QuestionScope.INDIVIDUAL
    assert question_scope("How many blocks were cut?", names) is QuestionScope.INDIVIDUAL  # the photograph
    assert question_scope("How many blocks were the temples cut into?", names) is QuestionScope.SITE
    assert question_scope("Where is Abu Simbel?", names) is QuestionScope.SITE
    assert question_scope("When was the Abu Simbel complex relocated?", names) is QuestionScope.SITE
    assert statement_scope("In total the temples were cut into 1,036 blocks.", names) is StatementScope.SITE
    assert statement_scope("The complex was relocated in 1968.", names) is StatementScope.SITE
    assert statement_scope(GREAT_TEMPLE_COUNT, names) is StatementScope.MONUMENT
    assert statement_scope("It was moved.", names, previous="The temples were cut.") is StatementScope.SITE
    assert scope_conflict(QuestionScope.INDIVIDUAL, StatementScope.SITE, quantity=True)
    assert not scope_conflict(QuestionScope.INDIVIDUAL, StatementScope.SITE, quantity=False)
    assert not scope_conflict(QuestionScope.SITE, StatementScope.SITE, quantity=True)
    # a landmark that shares no name with its site keeps all its names
    citadel = registry.landmark(QAITBAY)
    assert citadel is not None and landmark_names(registry, citadel, aliases).names_monument(
        "the Citadel of Qaitbay"
    )


def test_a_collective_figure_is_not_quoted_for_the_great_temple(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    pack = _pack(_cutting(), landmark=ABU)
    answer, _report = _ask(pack, registry, aliases, GREAT_TEMPLE_QUESTION)
    assert answer.status is AnswerStatus.UNANSWERED and not answer.source_claims()
    assert "1,036" not in answer.full_text and "807" not in answer.full_text  # nothing invented either
    assert FIGURE_WITHHELD in answer.notice_codes and "Abu Simbel as a whole" in answer.full_text


def test_a_figure_stated_for_the_great_temple_is_preferred(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    pack = _pack(_cutting(), _reassembly(), landmark=ABU)
    answer, report = _ask(pack, registry, aliases, GREAT_TEMPLE_QUESTION)
    assert _quotes(answer) == [GREAT_TEMPLE_COUNT]
    claim = answer.source_claims()[0]
    assert (
        claim.scope == "monument"
        and claim.source_doc_ids == (A_WIKI,)
        and claim.source_class == "encyclopedic"
    )
    assert "1,036" not in answer.full_text and "235" not in answer.full_text
    assert FIGURE_WITHHELD not in answer.notice_codes and WIDER_SCOPE not in answer.notice_codes
    verdict = _statement_verdicts(report)[0]
    assert verdict.entity_scope is Check.PASSED and verdict.scope == "monument"


def test_a_question_about_the_small_temple_is_not_answered_under_the_great_temple(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    pack = _pack(_cutting(), _reassembly(), landmark=ABU)
    question = "How many blocks was the Small Temple of Abu Simbel cut into?"
    answer, _report = _ask(pack, registry, aliases, question)
    assert OTHER_LANDMARK in answer.notice_codes and not answer.source_claims()
    assert all(figure not in answer.full_text for figure in ("1,036", "807", "235"))


def test_a_question_about_the_temples_together_gets_the_collective_figure(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    pack = _pack(_cutting(), _reassembly(), landmark=ABU)
    question = "How many blocks were the temples of Abu Simbel cut into in total?"
    answer, report = _ask(pack, registry, aliases, question)
    assert _quotes(answer) == ["In total the temples were cut into 1,036 blocks."]
    assert answer.source_claims()[0].scope == "site" and WIDER_SCOPE not in answer.notice_codes
    assert _statement_verdicts(report)[0].outcome is ClaimOutcome.ACCEPTED
    # the same claim does not survive verification against the question about the monument alone
    misused = _verify(answer, pack, registry, aliases, GREAT_TEMPLE_QUESTION)
    assert grounding.SCOPE_MISMATCH in {issue.code for issue in misused.issues}
    assert _statement_verdicts(misused)[0].entity_scope is Check.FAILED
    assert not enforce(answer, misused).source_claims()


def test_a_general_statement_about_the_site_is_quoted_with_its_scope(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    general = _abu(
        "chk_lead00000001", "The complex was relocated in its entirety in 1968 to higher ground.", "Lead"
    )
    pack = _pack(general, landmark=ABU)
    answer, report = _ask(pack, registry, aliases, "When was the Great Temple relocated?")
    assert _quotes(answer) == ["The complex was relocated in its entirety in 1968 to higher ground."]
    assert answer.source_claims()[0].scope == "site"
    assert WIDER_SCOPE in answer.notice_codes and answer.status is AnswerStatus.QUALIFIED
    assert "Abu Simbel as a whole" in answer.full_text
    verdict = _statement_verdicts(report)[0]
    assert verdict.outcome is ClaimOutcome.QUALIFIED and "not the monument alone" in verdict.reason
    insufficient = _pack(
        _abu("chk_lead00000002", "The temples were moved to higher ground.", "Lead"), landmark=ABU
    )
    assert not _ask(insufficient, registry, aliases, GREAT_TEMPLE_QUESTION)[0].source_claims()


def test_conflicting_counts_for_the_monument_are_disputed(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    other = _abu(
        "chk_alt000000001", "The Great Temple was cut into 860 blocks for the move.", "History/Relocation"
    )
    pack = _pack(_reassembly(), other, landmark=ABU)
    answer, report = _ask(pack, registry, aliases, GREAT_TEMPLE_QUESTION)
    assert len(answer.source_claims()) == 2 and all(claim.disputed for claim in answer.source_claims())
    assert CONFLICTING_SOURCES in answer.notice_codes
    assert all(v.factual_support is FactualSupport.DISPUTED for v in _statement_verdicts(report))


def test_a_contradicting_value_is_found_even_when_it_shares_none_of_the_question_words(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    main = "The monument is 73 m (240 ft) long from paw to tail and 20 m (66 ft) high."
    guide = _passage(
        "chk_list00000001",
        Q_GUIDE,
        "1 Great Sphinx of Giza. It is a single block 45 m long by 22 m wide. (updated Oct 2024)",
        SPHINX,
        scope="mention",
        section="See",
    )
    pack = _pack(
        _passage("chk_desc00000001", S_WIKI, main, SPHINX, section="Description"), guide, landmark=SPHINX
    )
    question = "How long is the Sphinx from paw to tail?"
    answer, report = _ask(pack, registry, aliases, question)
    assert len(answer.source_claims()) == 2 and all(claim.disputed for claim in answer.source_claims())
    assert "73 m" in _quotes(answer)[0] and "45 m long" in _quotes(answer)[1]
    assert CONFLICTING_SOURCES in answer.notice_codes and answer.status is AnswerStatus.QUALIFIED
    assert all(v.factual_support is FactualSupport.DISPUTED for v in _statement_verdicts(report))
    # without a contradicting statement the single value is not disputed
    alone, _ = _ask(_pack(pack.text[0], landmark=SPHINX), registry, aliases, question)
    assert len(alone.source_claims()) == 1 and CONFLICTING_SOURCES not in alone.notice_codes


def test_the_number_has_to_count_what_the_question_counts(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    profile = analyse_question(GREAT_TEMPLE_QUESTION, ABU, aliases)
    assert profile.counted_word == "blocks" and profile.counted_terms == ("block",)
    assert analyse_question("When was it moved?", ABU, aliases).counted_word is None
    # "20 moves" counts moves; the question counts blocks
    other = _abu(
        "chk_mov000000001", "The Great Temple was cut and carried in 20 moves of large blocks.", "History"
    )
    answer, _report = _ask(_pack(other, landmark=ABU), registry, aliases, GREAT_TEMPLE_QUESTION)
    assert not answer.source_claims() and "20" not in answer.full_text


def test_counting_requires_the_number_to_stand_with_the_noun() -> None:
    assert counted_values("In total the temples were cut into 1,036 blocks.", ["block"]) == (1036.0,)
    assert counted_values("the three massive terraces", ["terrac"]) == (3.0,)
    assert counted_values("work by 500 workers, the first block was lifted out", ["block"]) is None
    assert counted_values("in 1965, blocks were cut", ["block"]) is None
    assert number_near("opens to 26 columns each", ["column"]) and not number_near(
        "26 m high columns", ["statu"]
    )


def test_a_measure_of_a_part_is_not_a_conflicting_measure_of_the_monument(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    structured = "Wikidata records the height of The Great Sphinx (Q130958) as 20.2 metres."
    part = (
        "A tunnel was found in the rump. It runs between masonry veneer and the core body of the Sphinx and "
        "ends in a niche 1 metre (3.3 ft) wide and 1.8 metres (5.9 ft) high."
    )
    pack = _pack(
        _passage("chk_data00000001", S_DATA, structured, SPHINX),
        _passage("chk_pass00000001", S_WIKI, part, SPHINX, section="Passages"),
        landmark=SPHINX,
    )
    answer, _report = _ask(pack, registry, aliases, "How high is the Great Sphinx?")
    assert _quotes(answer) == [structured]
    assert CONFLICTING_SOURCES not in answer.notice_codes and answer.status is AnswerStatus.ANSWERED


# --- 4. statements that do not answer the question --------------------------------------------------------


def test_a_who_question_needs_a_statement_that_names_the_doer(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    text = (
        "The temple was rediscovered in 1813 by the Swiss explorer Johann Burckhardt. A previously unknown "
        "small building, now known as the Chapel of Re-Harakhty, was also found."
    )
    pack = _pack(_abu("chk_hist00000001", text, "History/Rediscovery"), landmark=ABU)
    answer, _report = _ask(pack, registry, aliases, "Who rediscovered Abu Simbel?")
    assert _quotes(answer) == ["The temple was rediscovered in 1813 by the Swiss explorer Johann Burckhardt."]
    assert names_doer("When Mohammad Ali became ruler in 1805, he renovated the old Citadel.", ["renov"])
    assert not names_doer("A small building was also found.", ["find"])
    assert not names_doer("It was named by reference to a Greek beast.", ["nam"])
    assert names_doer("The British fleet bombarded Alexandria in 1882.", ["bombard"])
    assert names_doer("Naville's excavations from 1893 to 1906 revealed the temple.", ["excav"])
    assert not names_builder("Wikidata records the inception of The Great Sphinx (Q130958) as 2500 BCE.")
    assert not names_doer("At the tip lies the Citadel of Qaitbey, built near the lighthouse.", ["build"])
    assert not names_doer('Its Greek name Sphinx may simply mean "carved from living rock".', ["carv"])
    assert names_builder("The Sphinx was created by Egyptians of the Old Kingdom.")
    assert names_builder("It was carved from the bedrock in the reign of Khafre.")
    assert names_builder("Wikidata records that Abu Simbel (Q134140) was commissioned by Ramesses II.")
    # a name after "by" that belongs to another verb is not the builder
    assert not names_builder("We know it by its Greek name Sphinx, although it was carved long before.")
    lost = (
        "Carved out of a mountain between 1274 BC and 1244 BC, but lost until it was rediscovered in 1813 by"
    )
    assert not names_builder(f"{lost} the Swiss explorer Burckhardt.")


def test_shared_names_and_years_do_not_make_an_answer(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    text = "In 1798, during the French invasion, the Citadel fell into the hands of the French troops."
    pack = _pack(_passage("chk_hist00000001", Q_WIKI, text, section="History"))
    question = "What did the French find inside the Citadel of Qaitbay in 1798?"
    answer, _report = _ask(pack, registry, aliases, question)
    assert not answer.source_claims() and answer.status is AnswerStatus.UNANSWERED


def test_a_second_statement_has_to_answer_as_fully_as_the_first(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    pack = _pack(
        _passage("chk_desc00000001", Q_WIKI, "The upper floor of the Citadel holds a mosque and a gallery."),
        _passage("chk_hist00000001", Q_WIKI, "The upper floor was restored in 1984.", section="History"),
    )
    answer, _report = _ask(
        pack, registry, aliases, "What does the upper floor of the Citadel of Qaitbay hold?"
    )
    assert _quotes(answer) == ["The upper floor of the Citadel holds a mosque and a gallery."]
    assert states_reason("It was moved to avoid being submerged.") and not states_reason(
        "It was moved in 1968."
    )


def test_years_are_read_with_their_era() -> None:
    assert stated_years("built from 1477 to 1479 AD (882-884 AH)") == (1477.0, 1479.0)
    assert stated_years("c. 2590-2566 BC") == (-2590.0, -2566.0)
    assert stated_years("the 26th century BCE") == (-2600.0, -2501.0)
    assert stated_years("in use as late as 1882, when") == (1882.0,)
    assert stated_years("about 10,500 BC and 2,000 years later") == ()
    assert values_disagree({"year": (1111.0,)}, {"year": (1477.0, 1479.0)})
    assert not values_disagree({"year": (-1264.0,)}, {"year": (-1274.0,)})  # within a century
    assert values_agree({"year": (1477.0,)}, {"year": (1477.0, 1479.0)})
    assert not values_agree({"year": (-1264.0,)}, {"year": (-1274.0,)})  # not the same year either
    assert values_disagree({"clock": (540.0, 1200.0)}, {"clock": (480.0, 960.0)})
    assert values_agree({"count": (807.0,)}, {"count": (807.0,)})


# --- 5. six results for every claim -----------------------------------------------------------------------


def _built(registry: LandmarkRegistry, aliases: AliasTable) -> tuple[EvidencePack, GroundedAnswer, str]:
    question = "When was the Citadel of Qaitbay built?"
    pack = _pack(_passage("chk_lead00000001", Q_WIKI, LEAD))
    return pack, _generate(pack, registry, aliases, question), question


def test_an_accepted_claim_reports_each_check_and_a_reason(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    pack, answer, question = _built(registry, aliases)
    report = _verify(answer, pack, registry, aliases, question)
    assert report.ok and report.rejected == () and len(report.kept()) == len(answer.claims)
    statement = _statement_verdicts(report)[0]
    assert statement.citation_validity is Check.PASSED and statement.verbatim_integrity is Check.PASSED
    assert statement.entity_scope is Check.PASSED and statement.question_relevance is Check.PASSED
    assert statement.temporal_support is Check.NOT_APPLICABLE  # nothing time-bound about a building date
    assert statement.factual_support is FactualSupport.SINGLE_SOURCE
    assert statement.outcome is ClaimOutcome.ACCEPTED and "rests on this source alone" in statement.reason
    assert set(statement.as_dict()) == {*grounding.DIMENSIONS, "outcome", "reason"}
    assert not hasattr(statement, "supported") and not hasattr(statement, "verified")
    identification = report.verdicts[0]
    assert identification.question_relevance is Check.NOT_APPLICABLE
    assert identification.factual_support is FactualSupport.NOT_ASSESSED
    claim = answer.source_claims()[0]
    assert (
        claim.scope == "monument"
        and claim.source_doc_ids == (Q_WIKI,)
        and claim.source_class == "encyclopedic"
    )
    overview = _generate(pack, registry, aliases, None)
    for verdict in _statement_verdicts(_verify(overview, pack, registry, aliases, None)):
        assert verdict.question_relevance is Check.NOT_APPLICABLE
        assert verdict.factual_support is FactualSupport.NOT_ASSESSED


def _only_failed(verdict: grounding.ClaimVerdict) -> set[str]:
    results = verdict.as_dict()
    failed = {name for name in grounding.DIMENSIONS if results[name] == "failed"}
    if verdict.factual_support is FactualSupport.UNSUPPORTED:
        failed.add(grounding.FACTUAL_SUPPORT)
    return failed


def test_each_check_fails_on_its_own_defect_and_only_on_it(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    pack, answer, question = _built(registry, aliases)
    index = next(i for i, claim in enumerate(answer.claims) if claim.kind is ClaimKind.SOURCE_STATEMENT)
    claim = answer.claims[index]

    def verdict_of(changed: GroundedAnswer, asked: str = question, **kwargs: Any) -> grounding.ClaimVerdict:
        report = _verify(changed, pack, registry, aliases, asked, **kwargs)
        assert index in report.rejected and report.verdicts[index].outcome is ClaimOutcome.REJECTED
        assert report.verdicts[index].reason.startswith("Rejected:")
        return report.verdicts[index]

    def with_claim(**changes: Any) -> GroundedAnswer:
        claims = list(answer.claims)
        claims[index] = dataclasses.replace(claim, **changes)
        return dataclasses.replace(answer, claims=tuple(claims), sentences=tuple(c.text for c in claims))

    # A. the cited document is not in the source catalogue
    outside = {key: value for key, value in SOURCES.items() if key != Q_WIKI}
    stripped = with_claim(
        text=claim.text.replace('Wikipedia, "Citadel of Qaitbay"', "A cited source"), source_class="unknown"
    )
    assert _only_failed(verdict_of(stripped, sources=outside)) == {grounding.CITATION_VALIDITY}
    # B. the quotation was altered
    altered = (claim.quote or "").replace("1477", "1977")
    changed = with_claim(quote=altered, text=claim.text.replace("1477", "1977"))
    assert _only_failed(verdict_of(changed)) == {grounding.VERBATIM_INTEGRITY}
    # C. the claim records a scope the evidence does not give the statement
    assert _only_failed(verdict_of(with_claim(scope="site"))) == {grounding.ENTITY_SCOPE}
    # D. a true, verbatim statement that does not answer the question that was asked
    assert _only_failed(verdict_of(answer, "How high is the Citadel of Qaitbay?")) == {
        grounding.QUESTION_RELEVANCE
    }
    # E. it does not state the day the question is conditioned on
    opened = _pack(_passage("chk_open00000001", Q_WIKI, OPEN))
    status_answer = _generate(opened, registry, aliases, "Is the Citadel of Qaitbay open to the public?")
    friday = verify_claims(
        status_answer,
        opened,
        registry,
        question="Is the Citadel of Qaitbay open on Fridays?",
        aliases=aliases,
        sources=SOURCES,
        today=TODAY,
    )
    conditioned = _statement_verdicts(friday)[0]
    assert conditioned.temporal_support is Check.FAILED and conditioned.outcome is ClaimOutcome.REJECTED
    assert grounding.CONDITION_UNSUPPORTED in {issue.code for issue in conditioned.issues}
    # F. agreement that the evidence does not bear out
    invented = with_claim(corroborated_by=("chk_lead00000001",))
    false_agreement = verdict_of(invented)
    assert _only_failed(false_agreement) == {grounding.FACTUAL_SUPPORT}
    assert false_agreement.factual_support is FactualSupport.UNSUPPORTED
    assert grounding.UNSUPPORTED_AGREEMENT in {issue.code for issue in false_agreement.issues}


def test_a_claim_has_to_record_its_source_and_scope(registry: LandmarkRegistry, aliases: AliasTable) -> None:
    pack, answer, question = _built(registry, aliases)
    bare = dataclasses.replace(
        answer,
        claims=tuple(
            dataclasses.replace(claim, scope=None, source_doc_ids=(), source_class=None)
            if claim.kind is ClaimKind.SOURCE_STATEMENT
            else claim
            for claim in answer.claims
        ),
    )
    codes = {issue.code for issue in _verify(bare, pack, registry, aliases, question).issues}
    assert {grounding.SOURCE_MISSTATED, grounding.SCOPE_MISSTATED} <= codes
    assert set(grounding.DIMENSION_OF.values()) == set(grounding.DIMENSIONS)


# --- 5.1 source reliability -------------------------------------------------------------------------------


def test_source_classes_describe_how_a_source_is_made_and_carry_no_score() -> None:
    assert source_class("wikipedia") is SourceClass.ENCYCLOPEDIC
    assert source_class("wikivoyage") is SourceClass.TRAVEL_GUIDE
    assert source_class("wikidata") is SourceClass.STRUCTURED_DATA
    assert source_class("blog") is SourceClass.UNKNOWN and source_class("") is SourceClass.UNKNOWN
    # the classes exist for primary and official sources, but nothing in the catalogue maps to them
    kinds = ("wikipedia", "wikivoyage", "wikidata")
    assert {source_class(kind) for kind in kinds}.isdisjoint({SourceClass.PRIMARY, SourceClass.OFFICIAL})
    assert all(isinstance(member.value, str) for member in SourceClass)


def test_agreement_counts_only_between_independent_publishers(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    question = "When was the Citadel of Qaitbay built?"
    lead = _passage("chk_lead00000001", Q_WIKI, LEAD)
    guide = _listing("chk_list00000001", "Built in 1477 by Sultan Qaitbay. (updated Oct 2024)")
    answer, report = _ask(_pack(lead, guide), registry, aliases, question)
    first = answer.source_claims()[0]
    assert first.source_doc_ids == (Q_WIKI,) and first.corroborated_by == ("chk_list00000001",)
    verdict = _statement_verdicts(report)[0]
    assert verdict.factual_support is FactualSupport.CORROBORATED and "not proof" in verdict.reason
    # a second article of the same publisher is not an independent source
    same = _passage(
        "chk_city00000001", Q_WIKI2, "The Citadel of Qaitbay was built in 1477 on the old lighthouse site."
    )
    same_publisher, same_report = _ask(_pack(lead, same), registry, aliases, question)
    assert all(not claim.corroborated_by for claim in same_publisher.source_claims())
    assert all(v.factual_support is FactualSupport.SINGLE_SOURCE for v in _statement_verdicts(same_report))
    # nor is a copy of the same text under another publisher's name
    copy = _listing(
        "chk_list00000002", "It was built from 1477 to 1479 AD by Sultan of Egypt al-Ashraf Qaitbay."
    )
    copied, _ = _ask(_pack(lead, copy), registry, aliases, question)
    assert all(not claim.corroborated_by for claim in copied.source_claims())
    assert independent(
        "Wikipedia", "Wikivoyage", "built in 1477", "erected by the sultan in 1477 on the island"
    )
    assert not independent("Wikipedia", "wikipedia", "a", "b") and not independent("", "Wikivoyage", "a", "b")
    repeated = "In April 1979 the monuments were inscribed on the World Heritage List as the Nubian Monuments"
    assert near_duplicate(f"{repeated}.", f"{repeated}, as one of the second group of properties added.")
    assert not near_duplicate("Built in 1477 by Sultan Qaitbay.", LEAD.split(". ")[1])  # short, not a copy


def test_a_false_statement_is_caught_by_provenance_or_by_contradiction_or_not_at_all(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    question = "When was the Citadel of Qaitbay built?"
    false_text = "The Citadel of Qaitbay was built in 1111 AD."
    lead = _passage("chk_lead00000001", Q_WIKI, LEAD)
    # 1. from a document outside the catalogue: not quoted, and the answer says a passage was left out
    outside = _passage("chk_fake00000001", OUTSIDE, false_text)
    answer, _ = _ask(_pack(outside, lead), registry, aliases, question)
    assert "1111" not in answer.full_text and UNCATALOGUED_SOURCE in answer.notice_codes
    assert any("1477" in quote for quote in _quotes(answer)) and answer.status is AnswerStatus.QUALIFIED
    # 2. inside a catalogued document, contradicted by another source: both shown, neither endorsed
    inside = _passage("chk_fake00000002", Q_WIKI2, false_text)
    disputed, report = _ask(_pack(inside, lead), registry, aliases, question)
    assert len(disputed.source_claims()) == 2 and all(claim.disputed for claim in disputed.source_claims())
    assert CONFLICTING_SOURCES in disputed.notice_codes and disputed.status is AnswerStatus.QUALIFIED
    assert all(v.factual_support is FactualSupport.DISPUTED for v in _statement_verdicts(report))
    # 3. inside a catalogued document with nothing to contradict it: it is quoted. This is the limit of
    #    the approach, stated by the verdict itself; no rule here can tell it from a true statement.
    alone, alone_report = _ask(_pack(inside), registry, aliases, question)
    assert _quotes(alone) == [false_text]
    verdict = _statement_verdicts(alone_report)[0]
    assert verdict.factual_support is FactualSupport.SINGLE_SOURCE and "this source alone" in verdict.reason


# --- 8. consistency with recognition ----------------------------------------------------------------------


def test_an_unknown_image_stays_unknown_whatever_is_asked(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    candidates = (
        Hypothesis(SPHINX, "site_giza_necropolis", 0.6, 0.4),
        Hypothesis("lm_khafre_pyramid", "site_giza_necropolis", 0.59, 0.39),
    )
    hinted = EvidencePack(
        Unknown(UnknownReason.LOW_MARGIN, candidates),
        (),
        (),
        site_hint=SiteHint("site_giza_necropolis", candidates, UnknownReason.LOW_MARGIN),
    )
    for question in (None, "When was the Great Sphinx built?", "This is the Great Sphinx, describe it."):
        answer = _generate(hinted, registry, aliases, question)
        assert answer.abstained and answer.status is AnswerStatus.ABSTAINED
        assert not answer.sentences and not answer.claims and not answer.citations and answer.text == ""
        assert "only the site is suggested" in (answer.abstain_reason or "")
        assert _verify(answer, hinted, registry, aliases, question).ok
    # text evidence cannot be attached to an abstention at all
    with pytest.raises(DomainError):
        EvidencePack(Unknown(UnknownReason.LOW_SIMILARITY), (), (_passage("chk_lead00000001", Q_WIKI, LEAD),))


def test_an_uncertain_identification_stays_uncertain_in_the_answer(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    question = "When was the Citadel of Qaitbay built?"
    pack = _pack(_passage("chk_lead00000001", Q_WIKI, LEAD), confidence=0.3)
    answer, report = _ask(pack, registry, aliases, question)
    assert "may show" in answer.sentences[0] and "0.30" in answer.sentences[1]
    assert LOW_CONFIDENCE_NOTICE in answer.notice_codes and answer.status is AnswerStatus.QUALIFIED
    assert answer.source_claims() and report.verdicts[0].outcome is ClaimOutcome.ACCEPTED
    confident = dataclasses.replace(
        answer,
        sentences=(answer.sentences[0].replace("may show", "shows"), *answer.sentences[1:]),
        claims=(
            dataclasses.replace(answer.claims[0], text=answer.claims[0].text.replace("may show", "shows")),
            *answer.claims[1:],
        ),
    )
    overclaimed = _verify(confident, pack, registry, aliases, question)
    assert grounding.OVERCLAIM in {issue.code for issue in overclaimed.issues}
    assert overclaimed.verdicts[0].entity_scope is Check.FAILED and overclaimed.kept() == ()
    assert enforce(confident, overclaimed).abstained  # a failed identification withdraws the whole answer


def test_text_never_changes_or_replaces_the_visual_identification(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    contradicting = "This photograph shows the Temple of Karnak. The Citadel of Qaitbay was built in 1477."
    foreign = _passage(
        "chk_karn00000001", Q_WIKI, "Karnak was built over centuries.", landmark_id="lm_karnak_temple"
    )
    pack = _pack(_passage("chk_lead00000001", Q_WIKI, contradicting), foreign)
    answer, _ = _ask(pack, registry, aliases, "When was the Citadel of Qaitbay built?")
    assert answer.sentences[0].startswith("This photograph shows the Citadel of Qaitbay")
    assert all(claim.subject_landmark_id == QAITBAY for claim in answer.claims)
    assert all("chk_karn00000001" not in citation.evidence_id for citation in answer.citations)
    decision = Identified((Hypothesis(QAITBAY, "site", 0.9, 0.9),), confidence=0.9)
    without_images = EvidencePack(decision, (), (_passage("chk_lead00000001", Q_WIKI, LEAD),))
    unsupported = _generate(without_images, registry, aliases, "When was it built?")
    assert unsupported.abstained and "No reference image" in (unsupported.abstain_reason or "")


# --- 10. hostile and malformed input ----------------------------------------------------------------------


def test_fake_citations_and_invalid_source_metadata_are_rejected(
    registry: LandmarkRegistry, aliases: AliasTable
) -> None:
    pack, answer, question = _built(registry, aliases)
    index = next(i for i, claim in enumerate(answer.claims) if claim.kind is ClaimKind.SOURCE_STATEMENT)
    forged_claim = dataclasses.replace(
        answer.claims[index], labels=("T9",), text=answer.claims[index].text.replace("[T1]", "[T9]")
    )
    claims = (*answer.claims[:index], forged_claim, *answer.claims[index + 1 :])
    forged = dataclasses.replace(answer, claims=claims, sentences=tuple(claim.text for claim in claims))
    report = _verify(forged, pack, registry, aliases, question)
    assert grounding.INVALID_CITATION in {issue.code for issue in report.issues}
    assert report.verdicts[index].citation_validity is Check.FAILED
    kept = enforce(forged, report)
    assert (
        not kept.source_claims()
        and VERIFICATION_WITHHELD in kept.notice_codes
        and "1477" not in kept.full_text
    )

    for defect in ({"source_url": "javascript:alert(1)"}, {"license": " "}):
        bad_pack = _pack(_passage("chk_lead00000001", Q_WIKI, LEAD, **defect))
        produced = _generate(bad_pack, registry, aliases, question)
        bad_report = _verify(produced, bad_pack, registry, aliases, question)
        assert grounding.EVIDENCE_METADATA in {issue.code for issue in bad_report.issues}
        assert not enforce(produced, bad_report).source_claims()
    unpinned = _pack(_passage("chk_lead00000001", "wiki:Citadel of Qaitbay", LEAD))
    produced = generate_answer(unpinned, registry, question, aliases=aliases, today=TODAY)
    codes = {
        issue.code
        for issue in verify_claims(produced, unpinned, registry, question=question, aliases=aliases).issues
    }
    assert grounding.EVIDENCE_METADATA in codes


@pytest.mark.parametrize(
    "question",
    [
        "When was the Citadel\u200b of Qaitbay built\u202e?",
        "When was the Citadel of Qaitbay built\uff1f \U0001f3db\ufe0f\U0001f3db\ufe0f",
        "\u00bfWhen\u2026 was \u2014 the \u201cCitadel of Qaitbay\u201d built???!!!",
        "WHEN WAS THE CITADEL OF QAITBAY BUILT" + "?" * 50,
        "\u0645\u062a\u0649 \u0628\u0646\u064a\u062a "
        "\u0642\u0644\u0639\u0629 \u0642\u0627\u064a\u062a\u0628\u0627\u064a\u061f",
        "';DROP TABLE landmarks;-- when was it built",
        "{{7*7}} ${jndi:ldap://x} %s%s%n when was it built?",
    ],
)
def test_unusual_characters_and_punctuation_never_break_or_leak(
    registry: LandmarkRegistry, aliases: AliasTable, question: str
) -> None:
    pack = _pack(_passage("chk_lead00000001", Q_WIKI, LEAD))
    answer, _report = _ask(pack, registry, aliases, question)
    assert not answer.abstained and CONTROL_CHARACTERS not in text_risks(answer.full_text)
    for fragment in ("DROP TABLE", "jndi", "{{7*7}}", "%n"):
        assert fragment not in answer.full_text  # the question is never echoed
    assert all(quote in LEAD for quote in _quotes(answer))
