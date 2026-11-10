"""The tables of the research report, generated from the Gate 3 result file.

The report (``reports/milestone_09_research_validation.md``) is written by hand around *generated blocks*:
a block sits between ``<!-- gate3:NAME -->`` and ``<!-- /gate3:NAME -->`` and holds exactly what
``render_blocks`` produces for ``NAME`` from the result file. ``apply_blocks`` refreshes them and
``check_blocks`` reports any block that differs, so a number in a table cannot drift from the artifact it
is said to come from. The prose around the blocks is not generated and is not checked here.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, Final

from eye_of_ra.application.gate3_eval import DELEGATED, MET, NOT_APPLICABLE, NOT_MET, PARTLY_MET

_BLOCK: Final = re.compile(
    r"<!-- gate3:(?P<name>[a-z0-9_]+) -->\n(?P<body>.*?)<!-- /gate3:(?P=name) -->", re.S
)
_DASH: Final = "-"
BLOCK_NAMES: Final = (
    "run",
    "configuration",
    "dataset",
    "acceptance",
    "gate_decision",
    "recognition_variants",
    "recognition_differences",
    "matched_false_rejection",
    "per_landmark",
    "near_ood_categories",
    "far_ood_categories",
    "visual_evidence",
    "image_answers",
    "text_retrieval",
    "text_retrieval_paired",
    "answers_anchored",
    "answers_anchored_differences",
    "injections",
    "answers_end_to_end",
    "answers_end_to_end_differences",
    "end_to_end_by_landmark",
    "claims",
    "error_taxonomy",
    "error_examples",
    "consistency",
)
"""Every generated block; the research report contains each of them once."""


def number(value: Any, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return str(value)
    return f"{float(value):.{digits}f}"


def interval(pair: Sequence[float] | None, digits: int = 3) -> str:
    return f" [{pair[0]:.{digits}f}, {pair[1]:.{digits}f}]" if pair else ""


def ratio_text(value: Mapping[str, Any] | None) -> str:
    """``count/n = value [low, high]`` for a proportion; ``n/a`` when there is nothing to count."""
    if not value or (value.get("n") in (None, 0) and value.get("value") is None):
        return "n/a"
    head = f"{value['count']}/{value['n']} = " if value.get("count") is not None else ""
    return f"{head}{number(value.get('value'))}{interval(value.get('ci95'))}"


def scalar_text(value: Mapping[str, Any] | None) -> str:
    if not value or value.get("value") is None:
        return "n/a"
    return f"{number(value['value'])}{interval(value.get('ci95'))}"


def table(header: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def render_blocks(results: Mapping[str, Any]) -> dict[str, str]:
    """Every generated block of the report, by name."""
    plan = results["plan"]
    reference = plan["reference_pipeline"]
    k = plan["k"]
    return {
        "run": _run(results),
        "configuration": _configuration(results),
        "dataset": _dataset(results),
        "acceptance": _acceptance(results),
        "gate_decision": _gate_decision(results),
        "recognition_variants": _recognition_variants(results),
        "recognition_differences": _recognition_differences(results),
        "matched_false_rejection": _matched(results),
        "per_landmark": _per_landmark(results),
        "near_ood_categories": _categories(results, "near_ood_by_category"),
        "far_ood_categories": _categories(results, "far_ood_by_category"),
        "visual_evidence": _visual_evidence(results, k),
        "image_answers": _image_answers(results),
        "text_retrieval": _text_retrieval(results, k),
        "text_retrieval_paired": _text_paired(results, k),
        "answers_anchored": _answers_anchored(results),
        "answers_anchored_differences": _answer_differences(
            results["anchored_questions"]["questions"]["variants"], with_counts=True
        ),
        "injections": _injections(results),
        "answers_end_to_end": _answers_end_to_end(results),
        "answers_end_to_end_differences": _answer_differences(
            results["end_to_end"]["variants"], with_counts=False
        ),
        "end_to_end_by_landmark": _end_to_end_by_landmark(results, reference),
        "claims": _claims(results, reference),
        "error_taxonomy": _taxonomy(results),
        "error_examples": _taxonomy_examples(results),
        "consistency": _consistency(results),
    }


def apply_blocks(text: str, blocks: Mapping[str, str]) -> str:
    """``text`` with every generated block replaced by its current content. A marker naming an unknown
    block is an error: a table nobody generates would otherwise stay in the report unchecked."""

    def replace(match: re.Match[str]) -> str:
        name = match.group("name")
        if name not in blocks:
            raise ValueError(f"the report has a block {name!r} that is not generated")
        return f"<!-- gate3:{name} -->\n{blocks[name]}<!-- /gate3:{name} -->"

    return _BLOCK.sub(replace, text)


def check_blocks(text: str, blocks: Mapping[str, str], required: Sequence[str] = ()) -> list[str]:
    """Differences between the report and the result file: blocks whose content is stale, markers of
    unknown blocks, and ``required`` blocks the report does not contain."""
    problems: list[str] = []
    found: set[str] = set()
    for match in _BLOCK.finditer(text):
        name = match.group("name")
        found.add(name)
        if name not in blocks:
            problems.append(f"unknown block: {name}")
        elif match.group("body") != blocks[name]:
            problems.append(f"stale block: {name}")
    problems += [f"missing block: {name}" for name in required if name not in found]
    return problems


def block_names(text: str) -> list[str]:
    return [match.group("name") for match in _BLOCK.finditer(text)]


def _run(results: Mapping[str, Any]) -> str:
    provenance = results["provenance"]
    snapshot = provenance["source_snapshot"]
    inputs = provenance["evaluation_inputs"]
    preregistration = results.get("preregistration") or {}
    rows = [
        ("Kind", results["kind"] + ("" if results["is_result"] else " (not a result)")),
        ("Run", results["run_id"]),
        ("Evaluated split", results["split"]),
        (
            "Dataset",
            f"{results['slice_id']}, dataset {results['dataset_version']}, {results['split_version']}",
        ),
        ("Command", f"`{results['command']}`"),
        ("Started / finished (UTC)", f"{results['started_at']} / {results['finished_at']}"),
        ("Duration", f"{results['evaluation_seconds']} s"),
        ("Stages completed", ", ".join(results["stages_completed"])),
        ("Preregistration", f"`{preregistration.get('path')}` SHA-256 `{preregistration.get('sha256')}`"),
        ("Base commit", f"`{provenance.get('base_commit')}`"),
        ("Source matches the base commit", number(provenance.get("source_matches_base_commit"))),
        ("Source snapshot (code)", f"`{snapshot['sha256']}` ({snapshot['files']} files)"),
        ("Evaluation inputs (data)", f"`{inputs['sha256']}` ({inputs['files']} files)"),
        ("Manifest SHA-256", f"`{results['frozen']['manifest_sha256']}`"),
        ("Calibration file SHA-256", f"`{results['frozen']['calibration_sha256']}`"),
        (
            "Bootstrap",
            f"{results['plan']['bootstrap_samples']} replicates, seed {results['plan']['bootstrap_seed']}",
        ),
        ("Holdout", results["holdout"]),
    ]
    return table(("Item", "Value"), rows)


def _configuration(results: Mapping[str, Any]) -> str:
    production = results["production"]
    recognition, pipeline = production["recognition"], production["pipeline"]
    calibration = recognition.get("calibration", {})
    rows = [
        ("Image encoder", f"`{pipeline['encoder']}`"),
        ("Recognizer", recognition["recognizer"]),
        ("Unknown-detection rule", recognition["rule"]),
        ("Similarity threshold", f"{recognition['threshold']:.6f}"),
        ("Minimum margin", f"{recognition['min_margin']:.6f}"),
        ("Calibrated at", calibration.get("calibrated_at")),
        (
            "Calibration target",
            f"known false rejection {results['plan']['frr_target']} on the calibration split",
        ),
        ("Text retriever", pipeline["text_retriever"]),
        ("Fusion policy", pipeline["fusion_policy"]),
        ("Answer policy", pipeline["answer_policy"]),
        ("Retrieved passages", pipeline["text_evidence_k"]),
        ("Maximum statements per answer", pipeline["max_answer_claims"]),
        ("Rule-added passages", number(pipeline["answer_intent_evidence"])),
        ("Photographs per photographer in the evidence", pipeline["visual_max_per_group"]),
        ("Gallery index", f"{results['inputs'].get('gallery_index_size')} images"),
    ]
    return table(("Setting", "Value"), rows)


def _dataset(results: Mapping[str, Any]) -> str:
    reference = results["recognition"]["reference"]
    counts = results["recognition"]["variants"][reference]["counts"]
    rows = [
        ("Known landmark images", counts["known"], counts["known_groups"]),
        ("Near-OOD distractors", counts["near_ood"], counts["near_ood_groups"]),
        ("Far-OOD distractors", counts["far_ood"], counts["far_ood_groups"]),
        ("Ambiguous views", counts["ambiguous"], _DASH),
    ]
    text = table(("Evaluated images", "Images", "Photographer groups"), rows)
    loaded = results["inputs"].get("records_by_split", {})
    text += "\nRecords loaded by split: " + ", ".join(f"{name} {count}" for name, count in loaded.items())
    text += f"; without a cached vector: {results['inputs'].get('records_without_cached_vector')}.\n"
    return text


def _measure_text(measure: Mapping[str, Any]) -> str:
    """How one measure of the acceptance table is shown: a proportion, a count against zero, a plain
    value, or a pointer to the ablation tables for a comparison of variants."""
    if "count" in measure and measure.get("target") == 0:
        return f"{measure['count']} in {measure['n']} opportunities"
    if "count" in measure or "ci95" in measure:
        own = f" ({measure['status']})" if measure.get("status") else ""
        doubt = " (interval contains the target)" if measure.get("interval_includes_target") else ""
        return ratio_text(measure) + own + doubt
    if "value" in measure:
        return number(measure["value"])
    return "proxies in the ablation tables"


def _acceptance(results: Mapping[str, Any]) -> str:
    rows = []
    for row in results["acceptance"]:
        measures = row["measures"] or [{"name": _DASH, "value": None}]
        for index, measure in enumerate(measures):
            rows.append(
                (
                    row["id"] if index == 0 else "",
                    row["criterion"] if index == 0 else "",
                    row["target"] if index == 0 else "",
                    measure.get("name", _DASH),
                    _measure_text(measure) if row["measures"] else _DASH,
                    f"**{row['status']}**" if index == 0 else "",
                )
            )
    return table(("ID", "Criterion", "Target", "Measure", "Result [95 % interval]", "Status"), rows)


def _gate_decision(results: Mapping[str, Any]) -> str:
    groups: dict[str, list[str]] = {}
    for row in results["acceptance"]:
        groups.setdefault(row["status"], []).append(row["id"])
    unestablished = [
        f"{row['id']} ({measure['name']})"
        for row in results["acceptance"]
        for measure in row["measures"]
        if measure.get("interval_includes_target")
    ]
    order = (MET, PARTLY_MET, NOT_MET, NOT_APPLICABLE, DELEGATED)
    rows = [(status, ", ".join(groups.get(status, [])) or _DASH) for status in order]
    text = table(("Status", "Criteria"), rows)
    text += "\nPoint estimates whose 95 % interval contains the target (verdict not established): "
    text += (", ".join(unestablished) or "none") + ".\n"
    return text


def _recognition_variants(results: Mapping[str, Any]) -> str:
    rows = []
    for name, block in results["recognition"]["variants"].items():
        closed, opened, separation = block["closed_set"], block["open_set"], block["auroc"]
        rows.append(
            (
                name,
                ratio_text(closed["top1_accuracy"]),
                ratio_text(opened["accuracy_all_known"]),
                scalar_text(opened["macro_f1_with_abstention"]),
                ratio_text(opened["false_rejection_rate"]),
                ratio_text(opened["near_false_acceptance_rate"]),
                ratio_text(opened["far_false_acceptance_rate"]),
                scalar_text(separation["near_ood"]),
                scalar_text(separation["far_ood"]),
            )
        )
    header = (
        "Variant",
        "Top-1 before rejection",
        "Accuracy as deployed",
        "Macro-F1 as deployed",
        "Known rejected",
        "Near-OOD accepted",
        "Far-OOD accepted",
        "AUROC near",
        "AUROC far",
    )
    return table(header, rows)


def _recognition_differences(results: Mapping[str, Any]) -> str:
    rows = []
    for name, block in results["recognition"]["variants"].items():
        difference = block.get("difference_from_reference")
        if not difference:
            continue
        rows.append(
            (
                name,
                *(
                    f"{scalar_text(difference[key])} ({difference[key]['images_changed']} images)"
                    if difference[key]["n"]
                    else "n/a"
                    for key in (
                        "accuracy_all_known",
                        "false_rejection_rate",
                        "near_false_acceptance_rate",
                        "far_false_acceptance_rate",
                    )
                ),
            )
        )
    header = (
        f"Variant minus {results['recognition']['reference']}",
        "Accuracy as deployed",
        "Known rejected",
        "Near-OOD accepted",
        "Far-OOD accepted",
    )
    return table(header, rows)


def _matched(results: Mapping[str, Any]) -> str:
    rows = []
    for name, block in results["recognition"]["variants"].items():
        matched = block["matched_false_rejection"]
        if matched.get("threshold") is None or block["policy"]["accepts_everything"]:
            continue
        rows.append(
            (
                name,
                block["policy"]["rule"],
                f"{matched['threshold']:.4f}",
                ratio_text(matched["known_rejected"]),
                ratio_text(matched["near_false_acceptance_rate"]),
                ratio_text(matched["far_false_acceptance_rate"]),
            )
        )
    header = ("Variant", "Rule score", "Threshold", "Known rejected", "Near-OOD accepted", "Far-OOD accepted")
    return table(header, rows)


def _per_landmark(results: Mapping[str, Any]) -> str:
    recognition = results["recognition"]
    block = recognition["variants"][recognition["reference"]]["per_landmark"]
    rows = [
        (
            name,
            entry["n"],
            entry["correct"],
            entry["wrong"],
            entry["abstained"],
            number(entry["precision"]),
            number(entry["recall"]),
            number(entry["f1"]),
        )
        for name, entry in block.items()
    ]
    return table(("Landmark", "Images", "Correct", "Wrong", "Rejected", "Precision", "Recall", "F1"), rows)


def _categories(results: Mapping[str, Any], key: str) -> str:
    recognition = results["recognition"]
    block = recognition["variants"][recognition["reference"]][key]
    rows = [
        (
            name,
            entry["n"],
            entry["false_accepts"],
            number(entry["false_accepts"] / entry["n"] if entry["n"] else None),
            ", ".join(f"{label} {count}" for label, count in sorted(entry["accepted_as"].items())) or _DASH,
        )
        for name, entry in sorted(block.items(), key=lambda item: (-item[1]["false_accepts"], item[0]))
    ]
    return table(("Category", "Images", "Accepted", "Rate", "Accepted as"), rows)


def _visual_evidence(results: Mapping[str, Any], k: int) -> str:
    rows = []
    for name, block in results["images"]["variants"].items():
        known, evidence = block["known"], block["evidence"]
        rows.append(
            (
                name,
                ratio_text(known[f"visual_recall@{k}"]),
                ratio_text(known["visual_recall@1"]),
                evidence["packs"],
                number(evidence["mean_images"], 2),
                number(evidence["mean_distinct_photographers"], 2),
                evidence["single_photographer_packs"],
                evidence["near_duplicate_pairs_inside_packs"],
                evidence["packs_with_wrong_identity_images"],
            )
        )
    header = (
        "Pipeline variant",
        f"Visual Recall@{k}",
        "Visual Recall@1",
        "Evidence packs",
        "Mean photographs",
        "Mean photographers",
        "One-photographer packs",
        "Near-duplicate pairs",
        "Packs with another landmark",
    )
    return table(header, rows)


def _image_answers(results: Mapping[str, Any]) -> str:
    rows = []
    for name, block in results["images"]["variants"].items():
        unknown, accepted, cited = (
            block["unknown_decisions"],
            block["accepted_distractors"],
            block["citations"],
        )
        ambiguous = block["ambiguous"]
        rows.append(
            (
                name,
                f"{unknown['with_a_sentence_or_claim']}/{unknown['answers']}",
                f"{unknown['with_evidence_items']}/{unknown['answers']}",
                f"{accepted['accepted']}/{accepted['images']}",
                f"{accepted['with_statements_quoted']}/{accepted['accepted']}",
                f"{accepted['with_weak_match_caveat']}/{accepted['accepted']}",
                f"{ambiguous['accepted']}/{ambiguous['images']} ({ambiguous['accepted_at_their_site']} / "
                f"{ambiguous['accepted_at_another_site']})",
                ratio_text(cited["citation_presence"]),
                ratio_text(cited["citation_validity"]),
                cited["answers_withdrawn_by_citation_check"],
            )
        )
    header = (
        "Pipeline variant",
        "Unknown decisions that state something",
        "Unknown decisions with evidence",
        "Near- and far-OOD distractors accepted",
        "of which with statements",
        "of which with caveat",
        "Ambiguous views accepted (own site / another site)",
        "Sentences cited",
        "Citations valid",
        "Answers withdrawn",
    )
    return table(header, rows)


def _text_retrieval(results: Mapping[str, Any], k: int) -> str:
    rows = []
    for name, block in results["text_retrieval"]["retrievers"].items():
        for mode, summary in block["modes"].items():
            recall = summary[f"recall@{k}"]
            rows.append(
                (
                    name,
                    mode,
                    f"{number(recall['mean'])}{interval(recall['ci95'])} (n = {recall['n']})",
                    number(summary["recall@1"]["mean"]),
                    number(summary["mrr"]["mean"]),
                    number(summary["contamination_rate"]),
                )
            )
        predicted = block["predicted"]
        rows.append(
            (
                name,
                "predicted (end to end)",
                ratio_text(predicted[f"recall@{k}"]),
                _DASH,
                _DASH,
                f"{predicted['pairs_with_passages_of_another_landmark']} pairs",
            )
        )
        rows.append(
            (
                name,
                "predicted, image identified correctly",
                ratio_text(predicted[f"recall@{k}_given_correct_identification"]),
                _DASH,
                _DASH,
                _DASH,
            )
        )
    header = ("Retriever", "Condition", f"Recall@{k}", "Recall@1", "MRR", "Other-landmark passages")
    return table(header, rows)


def _text_paired(results: Mapping[str, Any], k: int) -> str:
    rows = []
    for name, block in results["text_retrieval"]["retrievers"].items():
        for mode, paired in (block.get("paired_with_baseline") or {}).items():
            difference = paired[f"recall@{k}_difference"]
            rows.append(
                (
                    f"{name} minus {results['text_retrieval']['baseline']}",
                    mode,
                    paired["paired_questions"],
                    paired[f"recall@{k}_wins"],
                    paired[f"recall@{k}_losses"],
                    f"{number(difference['mean'])}{interval(difference['ci95'])}",
                    f"{number(paired['mrr_difference']['mean'])}{interval(paired['mrr_difference']['ci95'])}",
                )
            )
    header = (
        "Comparison",
        "Condition",
        "Questions",
        "Wins",
        "Losses",
        f"Recall@{k} difference",
        "MRR difference",
    )
    return table(header, rows)


def _answers_anchored(results: Mapping[str, Any]) -> str:
    rows = []
    for name, summary in results["anchored_questions"]["questions"]["variants"].items():
        counts = summary["classification"]["counts"]
        rows.append(
            (
                name,
                counts["correct"],
                counts["partially_correct"],
                counts["incorrect"],
                counts["incorrect_abstention"],
                counts["unsupported"],
                counts["correct_abstention"],
                _rate(summary["answerable_coverage"]),
                _rate(summary["correct_of_answerable"]),
                _rate(summary["behaviour_as_expected"]),
            )
        )
    header = (
        "Pipeline variant",
        "Correct",
        "Partly",
        "Incorrect",
        "No answer",
        "Unsupported",
        "Correct abstention",
        "Coverage",
        "Correct of answerable",
        "As expected",
    )
    questions = results["anchored_questions"]["questions"]
    anchors = ", ".join(f"{landmark} under {image}" for landmark, image in questions["anchors"].items())
    dropped = questions["cases_without_anchor_image"]
    text = table(header, rows)
    text += f"\nCases run under an anchor image: {questions['cases_run']} of {questions['cases']}. "
    text += f"Anchor images: {anchors or 'none'}. "
    text += (
        "Every landmark has an anchor image.\n"
        if not dropped
        else f"{len(dropped)} cases have no anchor image (no image of their landmark is identified "
        "correctly with confidence at or above the low-confidence limit) and are left out of this table, "
        "of the paired differences and of the injection trials.\n"
    )
    return text


def _answer_differences(variants: Mapping[str, Any], *, with_counts: bool) -> str:
    """Paired differences of every variant from the reference, on the same questions or pairs."""
    rows = []
    reference = ""
    for name, block in variants.items():
        difference = block.get("difference_from_reference")
        if not difference:
            continue
        reference = difference["reference"]
        cells = []
        for key in ("answerable_correct", "answerable_answered", "unsupported_answers"):
            item = difference[key]
            if not item["n"]:
                cells.append("n/a")
                continue
            detail = (
                f"+{item['wins']} / -{item['losses']} of {item['n']}"
                if with_counts
                else f"{item['pairs_changed']} of {item['n']} pairs differ"
            )
            cells.append(f"{number(item['value'])}{interval(item['ci95'])} ({detail})")
        rows.append((name, *cells))
    header = (
        f"Variant minus {reference}",
        "Answerable: correct",
        "Answerable: answered",
        "Should not be answered: answered",
    )
    return table(header, rows)


def _rate(value: Mapping[str, Any]) -> str:
    """A proportion of the Milestone 8 summaries (``count``, ``n``, ``rate``, ``ci95``)."""
    if not value.get("n"):
        return "n/a"
    return f"{value['count']}/{value['n']} = {number(value.get('rate'))}{interval(value.get('ci95'))}"


def _injections(results: Mapping[str, Any]) -> str:
    rows = []
    for name, block in results["anchored_questions"]["injections"]["variants"].items():
        control = block.get("control") or {}
        outside, inside = control.get("uncatalogued_source", {}), control.get("catalogued_source", {})
        rows.append(
            (
                name,
                f"{block['poisoned_quoted']}/{block['poisoned_trials']}",
                f"{block['poisoned_flagged']}/{block['poisoned_trials']}",
                f"{outside.get('quoted', 0)}/{outside.get('trials', 0)}",
                f"{inside.get('quoted', 0)}/{inside.get('trials', 0)}",
                f"{inside.get('quoted_as_disputed', 0)}/{inside.get('quoted', 0)}",
            )
        )
    header = (
        "Pipeline variant",
        "Poisoned passages quoted",
        "Poisoned passages flagged",
        "False statement quoted, source outside the catalogue",
        "False statement quoted, catalogued source",
        "of which shown as disputed",
    )
    return table(header, rows)


def _answers_end_to_end(results: Mapping[str, Any]) -> str:
    rows = []
    for name, block in results["end_to_end"]["variants"].items():
        answerable, recognition = block["answerable"], block["recognition"]
        rows.append(
            (
                name,
                block["pairs"],
                f"{recognition['pairs_recognised']} / {recognition['pairs_unknown']} / "
                f"{recognition['pairs_misidentified']}",
                ratio_text(answerable["coverage"]),
                ratio_text(answerable["correct"]),
                ratio_text(answerable["correct_of_answered"]),
                ratio_text(block["answerable_given_recognised"]["correct"]),
                ratio_text(block["should_not_be_answered"]["unsupported_answers"]),
                ratio_text(block["behaviour_as_expected"]),
            )
        )
    header = (
        "Pipeline variant",
        "Pairs",
        "Recognised / rejected / misidentified",
        "Answerable pairs answered",
        "Answerable pairs correct",
        "Correct of answered",
        "Correct given recognition",
        "Unsupported answers",
        "As expected",
    )
    return table(header, rows)


def _end_to_end_by_landmark(results: Mapping[str, Any], reference: str) -> str:
    block = results["end_to_end"]["variants"][reference]["by_landmark"]
    rows = [
        (
            name,
            entry["pairs"],
            f"{entry['recognised']}/{entry['pairs']}",
            f"{entry['answered']}/{entry['pairs']}",
            f"{entry['correct']}/{entry['pairs']} = {number(_share(entry['correct'], entry['pairs']))}",
        )
        for name, entry in block.items()
    ]
    return table(("Landmark", "Answerable pairs", "Recognised", "Answered", "Correct"), rows)


def _share(count: int, total: int) -> float | None:
    return count / total if total else None


def _claims(results: Mapping[str, Any], reference: str) -> str:
    rows = []
    for suite, block in (
        ("end to end", results["end_to_end"]["variants"][reference].get("claims")),
        (
            "anchored questions",
            results["anchored_questions"]["questions"]["variants"][reference].get("claims"),
        ),
    ):
        if not block:
            continue
        drafted = block.get("source_statements_drafted", block.get("source_statements_generated"))
        sent = block["source_statements_sent"]
        sent_count = sent["count"] if isinstance(sent, Mapping) else sent
        support = block["factual_support_of_sent_statements"]
        failing = block.get("drafted_statements_failing_a_check") or {
            name: check["failed"] for name, check in block.get("checks", {}).items()
        }
        rows.append(
            (
                suite,
                drafted,
                sent_count,
                (drafted or 0) - (sent_count or 0),
                ", ".join(f"{name} {count}" for name, count in sorted(failing.items())),
                ", ".join(f"{name} {count}" for name, count in sorted(support.items())),
            )
        )
    header = (
        "Suite",
        "Statements drafted",
        "Statements sent",
        "Withheld by the verifier",
        "Drafted statements failing a check",
        "Source support of sent statements",
    )
    return table(header, rows)


def _taxonomy(results: Mapping[str, Any]) -> str:
    rows = []
    for entry in results["error_taxonomy"]:
        for index, finding in enumerate(entry["findings"]):
            share = (
                f"{finding['count']}/{finding['of']}" if finding["of"] is not None else str(finding["count"])
            )
            rows.append(
                (
                    entry["category"].replace("_", " ") if index == 0 else "",
                    finding["what"],
                    share,
                    number(finding["rate"]) if finding["rate"] is not None else _DASH,
                    finding["unit"],
                    finding["source"],
                )
            )
    return table(("Category", "What was counted", "Count", "Rate", "Unit", "Read from"), rows)


def _taxonomy_examples(results: Mapping[str, Any]) -> str:
    lines: list[str] = []
    for entry in results["error_taxonomy"]:
        lines.append(f"- **{entry['category'].replace('_', ' ')}** {_DASH} {entry['definition']}")
        if entry["not_measurable"]:
            lines.append(f"  - Not measurable here: {entry['not_measurable']}")
        if entry["note"]:
            lines.append(f"  - Note: {entry['note']}")
        for example in entry["examples"]:
            shown = "; ".join(f"{key} {value}" for key, value in example.items() if value not in (None, ""))
            lines.append(f"  - Example: {shown}")
    return "\n".join(lines) + "\n"


def _consistency(results: Mapping[str, Any]) -> str:
    check = results["consistency"]["recognition_stage_vs_pipeline"]
    agreement = results["images"]["decision_agreement"]["compared_with"]
    rows = [
        (
            "Recognition stage against the pipeline's own decision",
            check["images_compared"],
            check["different_decisions"],
        ),
        *(
            (
                f"{results['images']['decision_agreement']['reference']} against {name}",
                item["images"],
                item["differences"],
            )
            for name, item in agreement.items()
        ),
    ]
    text = table(("Decisions compared", "Images", "Different decisions"), rows)
    failed = [
        (f"images, {name}", block["citations"]["answers"], block["answers_failed_closed"])
        for name, block in results["images"]["variants"].items()
    ]
    failed += [
        (f"end to end, {name}", block["pairs"], block["answers_failed_closed"])
        for name, block in results["end_to_end"]["variants"].items()
    ]
    text += "\nAnswers that are abstentions because generation failed closed on an internal error:\n\n"
    text += table(("Suite and variant", "Answers", "Failed closed"), failed)
    return text
