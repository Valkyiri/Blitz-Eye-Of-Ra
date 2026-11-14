"""Use case: answer a question asked in the visitor's language (tourism product T2).

The question is interpreted (``domain.question_language``); a usable interpretation is answered by the
unchanged English pipeline with its English form, so the evidence, the claims, the citations and the checks
are those of English and nothing is translated. A question that is not understood, or asks two things, is not
answered: the photograph is still identified and its reference photographs shown, the text evidence retrieved
for an overview is dropped, and the answer abstains with the reason. An unknown photograph keeps the
pipeline's own answer, which never names a landmark.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Final

from eye_of_ra.application.pipeline import (
    CONFLICTING_EVIDENCE,
    INTENT_EVIDENCE_ADDED,
    LOW_SUPPORT,
    NO_PASSAGE_FOR_QUESTION,
    NO_TEXT_EVIDENCE,
    QUESTION_NAMES_OTHER_LANDMARK,
    WIDER_SCOPE_EVIDENCE,
    PipelineResult,
    SlicePipeline,
)
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.answers import GroundedAnswer
from eye_of_ra.domain.fusion import PASSAGE_NAMES_OTHER_LANDMARK
from eye_of_ra.domain.question_language import (
    InterpretationStatus,
    QuestionInterpretation,
    QuestionInterpreter,
    QuestionLexicon,
)
from eye_of_ra.domain.recognition import Identified

NOT_UNDERSTOOD_REASON: Final = (
    "The question was not understood in the language it was asked in, so it was not answered. Questions of "
    "these types are understood: what it is, when it was built, who built it, where it is, its size, opening "
    "hours, whether it is open, ticket prices and how to get there."
)
TEXT_FLAGS: Final = frozenset(
    {
        CONFLICTING_EVIDENCE,
        INTENT_EVIDENCE_ADDED,
        LOW_SUPPORT,
        NO_PASSAGE_FOR_QUESTION,
        NO_TEXT_EVIDENCE,
        PASSAGE_NAMES_OTHER_LANDMARK,
        QUESTION_NAMES_OTHER_LANDMARK,
        WIDER_SCOPE_EVIDENCE,
    }
)
"""Flags that describe the text passages; a refused question returns none, so none of these is kept."""
AMBIGUOUS_REASON: Final = (
    "The question asks about more than one thing or names more than one landmark, so it was not answered. "
    "Ask about one thing at a time."
)


def interpreter_for(pipeline: SlicePipeline, lexicon: QuestionLexicon) -> QuestionInterpreter:
    """An interpreter over the pipeline's registry and alias table (the registry's names when it has none)."""
    aliases = (
        pipeline.aliases if pipeline.aliases is not None else AliasTable.from_registry(pipeline.registry)
    )
    names = {landmark.id: landmark.name_en for landmark in pipeline.registry.landmarks}
    return QuestionInterpreter(lexicon, aliases, names)


def answer_interpreted(
    run: Callable[[str | None], PipelineResult], interpretation: QuestionInterpretation
) -> PipelineResult:
    """``run`` answers one question (``None`` for an overview) for one photograph; this answers the
    interpretation of the visitor's question with it."""
    if interpretation.usable:
        return run(interpretation.query)
    result = run(None)
    if not isinstance(result.decision, Identified):
        return result
    reason = (
        AMBIGUOUS_REASON if interpretation.status is InterpretationStatus.AMBIGUOUS else NOT_UNDERSTOOD_REASON
    )
    return dataclasses.replace(
        result,
        pack=dataclasses.replace(
            result.pack, text=(), coverage_flags=result.pack.coverage_flags - TEXT_FLAGS
        ),
        answer=GroundedAnswer((), (), abstained=True, abstain_reason=reason),
        verification=(),
        claim_verification=None,
    )
