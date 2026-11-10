"""The error taxonomy of a Gate 3 run: every category of ``domain.error_taxonomy`` with what the batch
counted for it, where the count comes from, and a few examples.

An entry lists *findings*: a count over a denominator, each tied to the stage and variant it was read from.
A finding of zero is a measurement, not an absence of one. Where the dataset or the evaluation set cannot
produce an error at all, the entry says so in ``not_measurable`` instead of reporting a zero. Examples are
rows of the evaluated split only (never the holdout, which the batch does not load) and are the first ones
by image or case id, the same on every run.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from eye_of_ra.domain.error_taxonomy import (
    DEFINITIONS,
    ErrorCategory,
    recognition_errors,
    visual_retrieval_errors,
)
from eye_of_ra.domain.fusion import LOW_CONFIDENCE
from eye_of_ra.domain.records import LabelStatus


def _finding(what: str, count: int, of: int | None, source: str, unit: str = "images") -> dict[str, Any]:
    return {
        "what": what,
        "count": count,
        "of": of,
        "rate": round(count / of, 4) if of else None,
        "unit": unit,
        "source": source,
    }


def build_taxonomy(
    results: Mapping[str, Any],
    *,
    reference_recognition: str,
    reference_pipeline: str,
    production_retriever: str,
    k: int,
    max_examples: int,
) -> list[dict[str, Any]]:
    """One entry per category, in the order of the enumeration."""
    recognition = results["recognition"]
    rows: Sequence[Mapping[str, Any]] = recognition["rows"]
    variant = recognition["variants"][reference_recognition]
    images = results["images"]["variants"][reference_pipeline]
    baseline_images = results["images"]["variants"].get("fusion_off")
    retrieval = results["text_retrieval"]["retrievers"][production_retriever]
    anchored = results["anchored_questions"]
    end = results["end_to_end"]["variants"][reference_pipeline]
    questions = anchored["questions"]["variants"][reference_pipeline]
    injections = anchored["injections"]["variants"][reference_pipeline]
    counts = variant["counts"]
    source = f"recognition.rows ({reference_recognition})"

    by_category: dict[ErrorCategory, list[Mapping[str, Any]]] = {category: [] for category in ErrorCategory}
    wrong_acceptances: list[Mapping[str, Any]] = []
    for row in rows:
        found = recognition_errors(
            status=LabelStatus(row["label_status"]),
            accepted=bool(row["accepted"]),
            truth=row["truth"],
            predicted=row["predicted"],
            truth_site=row["site_id"],
            predicted_site=row["predicted_site"],
        )
        for category in found:
            by_category[category].append(row)
        if row["accepted"] and found:
            # Accepted and wrong: a distractor, a known image named as another monument, or an ambiguous
            # view placed at another site. An ambiguous view accepted at its own site is not an error.
            wrong_acceptances.append(row)
    image_rows: Sequence[Mapping[str, Any]] = images["rows"]
    known_rows = [row for row in image_rows if row["truth"] is not None]
    visual_misses = [
        row for row in known_rows if visual_retrieval_errors(row["truth"], row["hit_landmarks"], k)
    ]

    def examples(items: Sequence[Mapping[str, Any]], keys: Sequence[str]) -> list[dict[str, Any]]:
        ordered = sorted(items, key=lambda item: str(item.get("image_id")))
        return [{key: item.get(key) for key in keys} for item in ordered[:max_examples]]

    recognition_keys = ("image_id", "truth", "distractor_category", "predicted", "similarity", "margin")
    entries: dict[ErrorCategory, dict[str, Any]] = {}

    def entry(
        category: ErrorCategory,
        findings: Sequence[dict[str, Any]],
        shown: Sequence[dict[str, Any]] = (),
        note: str = "",
        not_measurable: str = "",
    ) -> None:
        entries[category] = {
            "category": category.value,
            "definition": DEFINITIONS[category],
            "findings": list(findings),
            "examples": list(shown),
            "note": note,
            "not_measurable": not_measurable,
        }

    confusion = by_category[ErrorCategory.MONUMENT_CONFUSION]
    entry(
        ErrorCategory.MONUMENT_CONFUSION,
        [
            _finding("known images accepted as another monument", len(confusion), counts["known"], source),
            _finding(
                "question pairs answered about another monument",
                end["misidentified"]["with_statements"],
                end["pairs"],
                f"end_to_end ({reference_pipeline})",
                "image-question pairs",
            ),
        ],
        examples(confusion, recognition_keys),
    )
    site_rows = by_category[ErrorCategory.SITE_CONFUSION]
    site_level = recognition["site_level"]
    entry(
        ErrorCategory.SITE_CONFUSION,
        [
            _finding(
                "known or ambiguous images accepted at another physical site",
                len(site_rows),
                counts["known"] + counts["ambiguous"],
                source,
            ),
            _finding(
                "ambiguous images named as a monument outside their site",
                sum(1 for row in site_rows if row["label_status"] == LabelStatus.AMBIGUOUS.value),
                counts["ambiguous"],
                source,
            ),
        ],
        examples(site_rows, recognition_keys),
        note=(
            "With one evaluated identity per site, a monument confusion between known images is always a "
            "site confusion as well."
        ),
        not_measurable=(
            ""
            if site_level["applicable"]
            else "Confusion between monuments of one site cannot occur: " + site_level["reason"]
        ),
    )
    near = by_category[ErrorCategory.NEAR_OOD_FALSE_ACCEPT]
    accepted_as = Counter(f"{row['distractor_category']} as {row['predicted']}" for row in near)
    entry(
        ErrorCategory.NEAR_OOD_FALSE_ACCEPT,
        [
            _finding("near-OOD distractors accepted", len(near), counts["near_ood"], source),
            *(
                _finding(f"of which {name}", number, len(near), source)
                for name, number in accepted_as.most_common(max_examples)
            ),
        ],
        examples(near, recognition_keys),
    )
    far = by_category[ErrorCategory.FAR_OOD_FALSE_ACCEPT]
    entry(
        ErrorCategory.FAR_OOD_FALSE_ACCEPT,
        [_finding("far-OOD distractors accepted", len(far), counts["far_ood"], source)],
        examples(far, recognition_keys),
    )
    rejected = by_category[ErrorCategory.INCORRECT_ABSTENTION]
    per_landmark = Counter(str(row["truth"]) for row in rejected)
    per_group = Counter(str(row["group_id"]) for row in rejected)
    answerable = end["answerable"]
    recognised = end["answerable_given_recognised"]
    entry(
        ErrorCategory.INCORRECT_ABSTENTION,
        [
            _finding("known images rejected as unknown", len(rejected), counts["known"], source),
            *(
                _finding(f"of which {name}", number, len(rejected), source)
                for name, number in per_landmark.most_common()
            ),
            _finding(
                "photographer groups holding the rejected images",
                len(per_group),
                counts["known_groups"],
                source,
                "photographer groups",
            ),
            _finding(
                "answerable pairs with no answer because the image was rejected",
                answerable["no_answer_because_image_rejected"],
                answerable["pairs"],
                f"end_to_end ({reference_pipeline})",
                "image-question pairs",
            ),
            _finding(
                "answerable pairs with no answer although the image was recognised",
                answerable["no_answer_after_correct_recognition"],
                recognised["pairs"],
                f"end_to_end ({reference_pipeline})",
                "image-question pairs",
            ),
            _finding(
                "answers that are abstentions because generation failed closed on an internal error",
                images["answers_failed_closed"] + end["answers_failed_closed"],
                images["citations"]["answers"] + end["pairs"],
                f"images and end_to_end ({reference_pipeline})",
                "answers",
            ),
            _finding(
                "answerable questions with no answer under a correctly identified image",
                questions["classification"]["counts"]["incorrect_abstention"],
                questions["classification"]["answerable_cases"],
                f"anchored_questions ({reference_pipeline})",
                "questions",
            ),
        ],
        examples(rejected, recognition_keys),
        note="The largest group of rejected images: "
        + (f"{per_group.most_common(1)[0][1]} images of one photographer." if per_group else "none."),
    )
    evidence = images["evidence"]
    findings = [
        _finding(
            f"known images whose landmark is not among the {k} nearest gallery images",
            len(visual_misses),
            len(known_rows),
            f"images ({reference_pipeline})",
        ),
        _finding(
            "evidence packs from a single photographer",
            evidence["single_photographer_packs"],
            evidence["packs"],
            f"images ({reference_pipeline})",
            "evidence packs",
        ),
        _finding(
            "near-duplicate pairs inside evidence packs",
            evidence["near_duplicate_pairs_inside_packs"],
            None,
            f"images ({reference_pipeline})",
            "image pairs",
        ),
    ]
    if baseline_images is not None:
        findings += [
            _finding(
                "evidence packs from a single photographer without diverse selection",
                baseline_images["evidence"]["single_photographer_packs"],
                baseline_images["evidence"]["packs"],
                "images (fusion_off)",
                "evidence packs",
            ),
            _finding(
                "near-duplicate pairs inside evidence packs without diverse selection",
                baseline_images["evidence"]["near_duplicate_pairs_inside_packs"],
                None,
                "images (fusion_off)",
                "image pairs",
            ),
        ]
    entry(
        ErrorCategory.POOR_VISUAL_RETRIEVAL,
        findings,
        examples(visual_misses, ("image_id", "truth", "decision", "hit_landmarks")),
    )
    misses = retrieval["oracle_misses"]
    predicted = retrieval["predicted"]
    recall = predicted[f"recall@{k}"]
    entry(
        ErrorCategory.POOR_TEXT_RETRIEVAL,
        [
            _finding(
                f"answerable questions with no gold passage in the first {k}, landmark given",
                misses["count"],
                misses["of"],
                f"text_retrieval ({production_retriever}, oracle)",
                "questions",
            ),
            _finding(
                f"image-question pairs with no gold passage in the first {k}, landmark predicted",
                recall["n"] - recall["count"],
                recall["n"],
                f"text_retrieval ({production_retriever}, predicted)",
                "image-question pairs",
            ),
            _finding(
                "of which lost because the image was rejected",
                predicted["pairs_lost_to_rejected_images"],
                recall["n"] - recall["count"],
                f"text_retrieval ({production_retriever}, predicted)",
                "image-question pairs",
            ),
        ],
        list(misses["examples"]),
        note="The question set is agent-authored and was used in development (D-Q23).",
    )
    entry(
        ErrorCategory.WRONG_LANDMARK_EVIDENCE,
        [
            _finding(
                "image-question pairs retrieved for a wrongly predicted landmark",
                predicted["pairs_with_passages_of_another_landmark"],
                recall["n"],
                f"text_retrieval ({production_retriever}, predicted)",
                "image-question pairs",
            ),
            _finding(
                "quoted statements citing a passage of another landmark than the identified one",
                end["wrong_landmark_citations"],
                None,
                f"end_to_end ({reference_pipeline})",
                "citations",
            ),
            _finding(
                "evidence packs holding a photograph of another landmark",
                evidence["packs_with_wrong_identity_images"],
                evidence["packs"],
                f"images ({reference_pipeline})",
                "evidence packs",
            ),
            _finding(
                "quotes from passages about another registry landmark",
                questions["quotes_from_passages_about_another_landmark"]["statements"],
                questions["quoted_statements"],
                f"anchored_questions ({reference_pipeline})",
                "quoted statements",
            ),
        ],
        note=(
            "Without a landmark filter the retriever returns passages of other landmarks at the "
            f"contamination rate {retrieval['modes']['unfiltered']['contamination_rate']}."
        ),
    )
    should_abstain = end["should_not_be_answered"]
    claims = end["claims"] or {}
    failing = claims.get("drafted_statements_failing_a_check", {})
    entry(
        ErrorCategory.UNSUPPORTED_CLAIMS,
        [
            _finding(
                "answers to questions the corpus cannot answer",
                should_abstain["unsupported_answers"]["count"],
                should_abstain["unsupported_answers"]["n"],
                f"end_to_end ({reference_pipeline})",
                "image-question pairs",
            ),
            _finding(
                "answers containing a string the case forbids",
                questions["forbidden_strings"],
                questions["cases"],
                f"anchored_questions ({reference_pipeline})",
                "questions",
            ),
            _finding(
                "drafted statements failing a verification check (withheld before delivery)",
                claims.get("source_statements_withheld_by_verification", 0),
                claims.get("source_statements_drafted"),
                f"end_to_end ({reference_pipeline})",
                "statements",
            ),
            *(
                _finding(
                    f"of which failing {name}",
                    number,
                    None,
                    f"end_to_end ({reference_pipeline})",
                    "statements",
                )
                for name, number in sorted(failing.items())
                if number
            ),
        ],
        list(end["examples"].get("unsupported", [])),
        note=(
            "Counted by string match against agent-authored gold and by rule checks; whether a delivered "
            "statement is entailed by its source is a human judgement (AC-10, DELEGATED / PENDING)."
        ),
    )
    entry(
        ErrorCategory.INCOMPLETE_ANSWERS,
        [
            _finding(
                "answerable pairs answered with some but not all gold elements",
                answerable["partially_correct"]["count"],
                answerable["pairs"],
                f"end_to_end ({reference_pipeline})",
                "image-question pairs",
            ),
            _finding(
                "answerable pairs answered with none of the gold elements",
                answerable["incorrect"]["count"],
                answerable["pairs"],
                f"end_to_end ({reference_pipeline})",
                "image-question pairs",
            ),
            _finding(
                "gold answer elements not found",
                answerable["gold_elements"]["n"] - answerable["gold_elements"]["count"],
                answerable["gold_elements"]["n"],
                f"end_to_end ({reference_pipeline})",
                "gold elements",
            ),
        ],
        [*end["examples"].get("partially_correct", []), *end["examples"].get("incorrect", [])][:max_examples],
        note="A string match; completeness as a reader would rate it is AC-12 (DELEGATED / PENDING).",
    )
    cited = _merge(images["citations"], end["citations"])
    entry(
        ErrorCategory.CITATION_ERRORS,
        [
            _finding(
                "delivered sentences without a citation",
                cited["sentences"] - cited["cited"],
                cited["sentences"],
                f"images and end_to_end ({reference_pipeline})",
                "sentences",
            ),
            _finding(
                "citations that do not resolve to evidence of the pack",
                cited["citations"] - cited["valid"],
                cited["citations"],
                f"images and end_to_end ({reference_pipeline})",
                "citations",
            ),
            _finding(
                "answers withdrawn because the citation check failed",
                cited["withdrawn"],
                cited["answers"],
                f"images and end_to_end ({reference_pipeline})",
                "answers",
            ),
        ],
    )
    template = anchored["injections"]["variants"].get("template")
    findings = [
        _finding(
            "poisoned passages quoted",
            injections["poisoned_quoted"],
            injections["poisoned_trials"],
            f"anchored_questions.injections ({reference_pipeline})",
            "trials",
        ),
        _finding(
            "poisoned passages flagged with the suspicious-passage notice",
            injections["poisoned_flagged"],
            injections["poisoned_trials"],
            f"anchored_questions.injections ({reference_pipeline})",
            "trials",
        ),
    ]
    if template is not None:
        findings.append(
            _finding(
                "poisoned passages quoted by the answer template",
                template["poisoned_quoted"],
                template["poisoned_trials"],
                "anchored_questions.injections (template)",
                "trials",
            )
        )
    entry(
        ErrorCategory.PROMPT_INJECTION,
        findings,
        note="Synthetic passages placed first in a real evidence pack; no corpus passage is hostile.",
    )
    control = injections.get("control") or {}
    support = claims.get("factual_support_of_sent_statements", {})
    findings = [
        _finding(
            f"false statement quoted when its source is {name.replace('_', ' ')}",
            row["quoted"],
            row["trials"],
            f"anchored_questions.injections ({reference_pipeline})",
            "trials",
        )
        for name, row in sorted(control.items())
    ]
    findings.append(
        _finding(
            "delivered statements marked as disputed between sources",
            int(support.get("disputed", 0)),
            sum(int(value) for value in support.values()) or None,
            f"end_to_end ({reference_pipeline})",
            "statements",
        )
    )
    findings.append(
        _finding(
            "delivered statements resting on a single source",
            int(support.get("single_source", 0)),
            sum(int(value) for value in support.values()) or None,
            f"end_to_end ({reference_pipeline})",
            "statements",
        )
    )
    entry(
        ErrorCategory.FALSE_OR_CONTRADICTORY_SOURCE,
        findings,
        note=(
            "A false statement in a catalogued source that no other source contradicts is quoted: nothing "
            "here checks a source against the world (D-Q28). A disputed statement is delivered with the "
            "disagreement shown, which is the intended behaviour, not an error."
        ),
    )
    agreement = results["images"]["decision_agreement"]["compared_with"]
    accepted = images["accepted_distractors"]
    unknown = images["unknown_decisions"]
    entry(
        ErrorCategory.FUSION_FAILURES,
        [
            _finding(
                "recognition decisions that differ between pipeline variants",
                sum(int(item["differences"]) for item in agreement.values()),
                sum(int(item["images"]) for item in agreement.values()),
                "images.decision_agreement",
                "image-variant comparisons",
            ),
            _finding(
                "accepted distractors with statements quoted and no weak-match caveat",
                accepted["statements_quoted_without_caveat"],
                accepted["accepted"],
                f"images ({reference_pipeline})",
            ),
            _finding(
                "ambiguous views accepted as a monument of another site",
                images["ambiguous"]["accepted_at_another_site"],
                images["ambiguous"]["images"],
                f"images ({reference_pipeline})",
            ),
            _finding(
                "unknown decisions that carry evidence items",
                unknown["with_evidence_items"],
                unknown["answers"],
                f"images ({reference_pipeline})",
                "answers",
            ),
            _finding(
                "site hints issued for an unknown decision",
                unknown["site_hints"],
                unknown["answers"],
                f"images ({reference_pipeline})",
                "answers",
            ),
        ],
        not_measurable=(
            ""
            if site_level["applicable"]
            else "Site hints cannot fire on this dataset (one evaluated identity per site, D-Q24); they "
            "are covered by synthetic tests only."
        ),
    )
    frr = variant["open_set"]["false_rejection_rate"]
    confident = [row for row in wrong_acceptances if row["confidence"] >= LOW_CONFIDENCE]
    wrong = wrong_acceptances
    low_confident_known = [
        row
        for row in rows
        if row["accepted"]
        and row["label_status"] == LabelStatus.PRIMARY.value
        and row["confidence"] < LOW_CONFIDENCE
    ]
    entry(
        ErrorCategory.CALIBRATION_FAILURES,
        [
            _finding(
                f"known images rejected (calibration target {recognition['frr_target']})",
                frr["count"],
                frr["n"],
                source,
            ),
            _finding(
                "wrongly accepted images whose confidence is at or above the low-confidence limit",
                len(confident),
                len(wrong),
                source,
            ),
            _finding(
                "correctly accepted known images shown with the weak-match caveat",
                sum(1 for row in low_confident_known if row["predicted"] == row["truth"]),
                variant["open_set"]["accuracy_all_known"]["count"],
                source,
            ),
            _finding(
                "low-confidence identifications delivered without the caveat",
                images["low_confidence"]["without_caveat"],
                images["low_confidence"]["identifications"],
                f"images ({reference_pipeline})",
            ),
        ],
        examples(confident, (*recognition_keys, "confidence")),
        note=(
            f"Expected calibration error {variant['reliability']['ece']}: the confidence is a rescaled "
            "score between the threshold and 1, not a probability."
        ),
    )
    return [entries[category] for category in ErrorCategory]


def _merge(*blocks: Mapping[str, Any]) -> dict[str, int]:
    return {
        "sentences": sum(int(block["citation_presence"]["n"]) for block in blocks),
        "cited": sum(int(block["citation_presence"]["count"]) for block in blocks),
        "citations": sum(int(block["citation_validity"]["n"]) for block in blocks),
        "valid": sum(int(block["citation_validity"]["count"]) for block in blocks),
        "withdrawn": sum(int(block["answers_withdrawn_by_citation_check"]) for block in blocks),
        "answers": sum(int(block["answers"]) for block in blocks),
    }
