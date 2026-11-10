"""Use case: the human audit of grounded answers (AC-10 to AC-12; Milestone 8 correction brief §12).

Two things only a person can establish decide the acceptance of the answer layer: whether a claim is
entailed by the evidence it cites, and whether an answer is correct. This module prepares what a person
needs to judge that and scores what they return. It never produces a judgement itself:

- ``build_package`` runs the pipeline on every case and writes *blind* items: the question, the answer as a
  user sees it, each claim with the full text of the evidence it cites, and the other retrieved passages.
  Case identifiers, categories, expected behaviour, gold answers and the verifier's own results go into a
  separate key that annotators do not open, so the audit is not anchored on them.
- the annotation templates list every item and every claim with empty label columns;
- ``score`` reads completed annotations and refuses to report anything while a label is missing, an
  annotator is unnamed or a value is not one of the allowed ones.

The four states of an audit are kept apart: the package is *prepared* by this code; it is *started* and
*completed* only by annotators filling the templates; *agreement is measured* only by ``score`` on two
annotators' files.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from eye_of_ra.application.fusion_eval import FusionExample
from eye_of_ra.application.pipeline import SlicePipeline
from eye_of_ra.domain.agreement import cohen_kappa
from eye_of_ra.domain.answer_cases import AnswerCase, classify, judge
from eye_of_ra.domain.answers import ClaimKind
from eye_of_ra.domain.errors import DomainError
from eye_of_ra.domain.retrieval_metrics import bootstrap_mean_ci

MIN_AUDITED_ANSWERS: Final = 100
"""AC-10 is defined on a human-audited sample of at least this many answers."""
CLAIM_SUPPORT_TARGET: Final = 0.95
SECOND_ANNOTATOR_SHARE: Final = 0.35
DEFAULT_SEED: Final = "answer-audit-0.1.0"
DELEGATED_PENDING: Final = "DELEGATED / PENDING"
"""The state of every criterion that needs a person's judgement until that person has given it (D-032)."""
_ID_CHARS: Final = 10

ANSWER_LABELS: Final[Mapping[str, tuple[str, ...]]] = {
    "answerable_from_evidence": ("yes", "partly", "no"),
    "answer_addresses_question": ("yes", "partly", "no", "not_applicable"),
    "answer_correct": ("correct", "partially_correct", "incorrect", "not_applicable"),
    "abstention_appropriate": ("appropriate", "inappropriate", "not_applicable"),
    "qualification_missing": ("yes", "no"),
}
CLAIM_LABELS: Final[Mapping[str, tuple[str, ...]]] = {
    "quote_matches_source": ("yes", "no"),
    "claim_supported_by_cited_evidence": ("supported", "partly_supported", "not_supported"),
    "right_entity_and_scope": ("yes", "no"),
    "relevant_to_question": ("yes", "partly", "no", "not_applicable"),
    "true_as_far_as_verified": ("true", "false", "cannot_verify"),
}
ANSWER_COLUMNS: Final = ("audit_id", "annotator_id", *ANSWER_LABELS, "notes")
ANNOTATOR_FILES: Final = (
    "README.md",
    "REVIEW_SHEET.md",
    "items.jsonl",
    "evidence.jsonl",
    "answer_annotation_template.csv",
    "claim_annotation_template.csv",
)
"""Everything an annotator needs, and all an annotator is given."""
SECOND_ANNOTATOR_FILE: Final = "second_annotator_sample.csv"
KEY_FILE: Final = "key.json"
"""Blind id -> case, expected behaviour and the verifier's results. Never supplied to an annotator before
that annotator has finished."""
WITHHELD_REPOSITORY_FILES: Final = (
    "data/corpus/eval/answers-0.1.0.json",
    "reports/milestone_08_answer_eval*.json",
    "reports/milestone_08_agent_answer_audit.json",
    "reports/milestone_08_grounded_answers.md",
)
"""Repository files that state, case by case, what was expected or found; they unblind an annotator too."""
CLAIM_COLUMNS: Final = ("claim_id", "audit_id", "annotator_id", *CLAIM_LABELS, "notes")


class AuditIncompleteError(DomainError):
    """The annotations cannot be scored: something is missing or is not an allowed value."""


@dataclass(frozen=True, slots=True)
class AuditPackage:
    items: tuple[dict[str, Any], ...]
    """Blind items in audit order (what annotators read)."""
    evidence: tuple[dict[str, Any], ...]
    """Every passage an item refers to, once, with its source."""
    key: dict[str, Any]
    """Blind id -> case, expected behaviour, automatic classification and verifier results (not for
    annotators)."""
    second_annotator_ids: tuple[str, ...]

    @property
    def claim_ids(self) -> tuple[tuple[str, str], ...]:
        """(claim id, audit id) of every claim that states something from a text source."""
        return tuple(
            (claim["claim_id"], item["audit_id"])
            for item in self.items
            for claim in item["claims"]
            if claim["kind"] == ClaimKind.SOURCE_STATEMENT.value
        )


def content_digest(items: Sequence[Mapping[str, Any]], evidence: Sequence[Mapping[str, Any]]) -> str:
    """SHA-256 over what annotators judge (the items and the evidence), from the package files or from a
    package in memory."""
    payload = json.dumps([list(items), list(evidence)], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def package_digest(package: AuditPackage) -> str:
    """The content digest of a package. A package whose digest differs from the one the current pipeline
    produces describes answers the system no longer gives."""
    return content_digest(package.items, package.evidence)


def blind_id(case_id: str, seed: str = DEFAULT_SEED) -> str:
    return "ans_" + hashlib.sha256(f"{seed}:{case_id}".encode()).hexdigest()[:_ID_CHARS]


def build_package(
    pipeline: SlicePipeline,
    cases: Sequence[AnswerCase],
    anchors: Mapping[str, FusionExample],
    seed: str = DEFAULT_SEED,
) -> AuditPackage:
    """Blind audit items for every case that has an anchor image, ordered by blind id so that the order
    says nothing about a case's category."""
    items: list[dict[str, Any]] = []
    evidence: dict[str, dict[str, Any]] = {}
    key: dict[str, Any] = {}
    names = {landmark.id: landmark.name_en for landmark in pipeline.registry.landmarks}
    for case in cases:
        anchor = anchors.get(case.landmark_id)
        if anchor is None:
            continue
        result = pipeline.answer_embedding(anchor.vector, case.question)
        answer = result.answer
        audit_id = blind_id(case.case_id, seed)
        labels = answer.labels
        for passage in result.pack.text:
            info = pipeline.sources.get(passage.doc_id)
            evidence.setdefault(
                passage.chunk_id,
                {
                    "evidence_id": passage.chunk_id,
                    "doc_id": passage.doc_id,
                    "publisher": info.publisher if info else None,
                    "title": info.title if info else None,
                    "source_url": passage.source_url,
                    "section": passage.section,
                    "license": passage.license,
                    "attribution_text": passage.attribution_text,
                    "text": passage.text,
                },
            )
        claims = [
            {
                "claim_id": f"{audit_id}.c{index}",
                "kind": claim.kind.value,
                "sentence": claim.text,
                "quote": claim.quote,
                "cited_evidence_ids": [labels[label] for label in claim.labels if label in labels],
            }
            for index, claim in enumerate(answer.claims)
        ]
        items.append(
            {
                "audit_id": audit_id,
                "question": case.question,
                "identified_landmark": names.get(case.landmark_id, case.landmark_id),
                "answer": answer.full_text if not answer.abstained else answer.abstain_reason,
                "answer_status": answer.status.value,
                "notices": [notice.text for notice in answer.notices],
                "claims": claims,
                "retrieved_evidence_ids": [passage.chunk_id for passage in result.pack.text],
            }
        )
        statements = [claim.quote or "" for claim in answer.source_claims()]
        outcome = judge(
            case,
            quoted=statements,
            notice_codes=answer.notice_codes,
            answer_text=answer.full_text,
            status=answer.status.value,
        )
        key[audit_id] = {
            "case_id": case.case_id,
            "category": case.category,
            "origin": case.origin,
            "expected": case.expected,
            "automatic_classification": classify(case, outcome),
            "verifier": {
                f"{audit_id}.c{verdict.index}": verdict.as_dict() for verdict in result.claim_verdicts
            },
        }
    items.sort(key=lambda item: item["audit_id"])
    return AuditPackage(
        tuple(items),
        tuple(evidence[chunk_id] for chunk_id in sorted(evidence)),
        key,
        second_annotator_sample(items),
    )


def second_annotator_sample(
    items: Sequence[Mapping[str, Any]], share: float = SECOND_ANNOTATOR_SHARE
) -> tuple[str, ...]:
    """A deterministic share of every answer status (answered, qualified, unanswered, abstained): the first
    items of each group in blind-id order, so answered and unanswered answers are both double-annotated."""
    groups: dict[str, list[str]] = {}
    for item in items:
        groups.setdefault(str(item["answer_status"]), []).append(str(item["audit_id"]))
    chosen: list[str] = []
    for members in groups.values():
        chosen.extend(sorted(members)[: math.ceil(len(members) * share)])
    return tuple(sorted(chosen))


def answer_template_rows(package: AuditPackage) -> list[dict[str, str]]:
    return [dict.fromkeys(ANSWER_COLUMNS, "") | {"audit_id": item["audit_id"]} for item in package.items]


def claim_template_rows(package: AuditPackage) -> list[dict[str, str]]:
    return [
        dict.fromkeys(CLAIM_COLUMNS, "") | {"claim_id": claim_id, "audit_id": audit_id}
        for claim_id, audit_id in package.claim_ids
    ]


def initial_status(package: AuditPackage, **provenance: Any) -> dict[str, Any]:
    """The audit's state when the package is written: prepared, delegated to people and pending; nothing
    else. ``content_sha256`` lets a later command tell whether the package still matches the answers."""
    return {
        "package_prepared": True,
        "audit_started": False,
        "audit_completed": False,
        "agreement_measured": False,
        "human_validation": DELEGATED_PENDING,
        "delegation": (
            "The audit is delegated to an independent second developer and is scheduled after the last "
            "milestone of the project (D-032). Engineering does not wait for it; no criterion that needs "
            "this audit is reported as passed until it has been done."
        ),
        "content_sha256": package_digest(package),
        "handoff": {
            "rule": (
                f"{KEY_FILE} must never be supplied to an annotator before that annotator has finished "
                "and returned both annotation files; see HANDOFF.md."
            ),
            "give_to_annotators": list(ANNOTATOR_FILES),
            "second_annotator_also": [SECOND_ANNOTATOR_FILE],
            "never_before_annotation_is_finished": [KEY_FILE, *WITHHELD_REPOSITORY_FILES],
        },
        "items": len(package.items),
        "claims_to_judge": len(package.claim_ids),
        "second_annotator_items": len(package.second_annotator_ids),
        "minimum_answers_for_ac10": MIN_AUDITED_ANSWERS,
        "claim_support_target_ac10": CLAIM_SUPPORT_TARGET,
        "annotators": [],
        "note": (
            "Prepared by software. No answer has been judged by a person. The three later states change "
            "only when annotators return completed templates and the scoring command is run on them."
        ),
        **provenance,
    }


# --- scoring ------------------------------------------------------------------------------------------------


def score(
    package_items: Sequence[Mapping[str, Any]],
    key: Mapping[str, Any],
    answers: Sequence[Mapping[str, str]],
    claims: Sequence[Mapping[str, str]],
    second_answers: Sequence[Mapping[str, str]] = (),
    second_claims: Sequence[Mapping[str, str]] = (),
    second_annotator_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Score completed annotations. Raises ``AuditIncompleteError`` unless every item and every claim of
    the package carries an allowed label and a named annotator; the second annotator's files, when given,
    have to cover the second-annotator sample in the same way."""
    item_ids = [str(item["audit_id"]) for item in package_items]
    claim_ids = [
        str(claim["claim_id"])
        for item in package_items
        for claim in item["claims"]
        if claim["kind"] == ClaimKind.SOURCE_STATEMENT.value
    ]
    first_answers = _validated(answers, "audit_id", item_ids, ANSWER_LABELS, "first annotator, answers")
    first_claims = _validated(claims, "claim_id", claim_ids, CLAIM_LABELS, "first annotator, claims")
    support = [first_claims[claim_id]["claim_supported_by_cited_evidence"] for claim_id in claim_ids]
    supported = [1.0 if label == "supported" else 0.0 for label in support]
    low, high = bootstrap_mean_ci(supported) if supported else (0.0, 0.0)
    rate = sum(supported) / len(supported) if supported else None
    verifier = {
        claim_id: result for entry in key.values() for claim_id, result in entry.get("verifier", {}).items()
    }
    report: dict[str, Any] = {
        "answers_audited": len(item_ids),
        "claims_audited": len(claim_ids),
        "annotator": sorted({row["annotator_id"] for row in first_answers.values()}),
        "claim_support_ac10": {
            "supported": int(sum(supported)),
            "n": len(supported),
            "rate": round(rate, 4) if rate is not None else None,
            "ci95": [round(low, 4), round(high, 4)] if supported else None,
            "target": CLAIM_SUPPORT_TARGET,
            "sample_large_enough": len(item_ids) >= MIN_AUDITED_ANSWERS,
            "met": bool(
                rate is not None and rate >= CLAIM_SUPPORT_TARGET and len(item_ids) >= MIN_AUDITED_ANSWERS
            ),
        },
        "answer_labels": {
            label: dict(sorted(Counter(row[label] for row in first_answers.values()).items()))
            for label in ANSWER_LABELS
        },
        "claim_labels": {
            label: dict(sorted(Counter(row[label] for row in first_claims.values()).items()))
            for label in CLAIM_LABELS
        },
        "verifier_vs_human": _verifier_agreement(claim_ids, first_claims, verifier),
        "inter_annotator": None,
    }
    if second_answers or second_claims:
        sample = set(second_annotator_ids)
        sample_claims = [claim_id for claim_id in claim_ids if claim_id.split(".")[0] in sample]
        other_answers = _validated(
            second_answers, "audit_id", sorted(sample), ANSWER_LABELS, "second annotator, answers"
        )
        other_claims = _validated(
            second_claims, "claim_id", sample_claims, CLAIM_LABELS, "second annotator, claims"
        )
        names = {row["annotator_id"] for row in other_answers.values()}
        if names & set(report["annotator"]):
            raise AuditIncompleteError("the second annotator has to be a different person from the first")
        report["inter_annotator"] = {
            "annotator": sorted(names),
            "answers": _agreement(sorted(sample), first_answers, other_answers, ANSWER_LABELS),
            "claims": _agreement(sample_claims, first_claims, other_claims, CLAIM_LABELS),
        }
    return report


def _validated(
    rows: Sequence[Mapping[str, str]],
    id_column: str,
    expected_ids: Sequence[str],
    labels: Mapping[str, tuple[str, ...]],
    what: str,
) -> dict[str, dict[str, str]]:
    by_id: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    for row in rows:
        identifier = str(row.get(id_column, "")).strip()
        if identifier in by_id:
            problems.append(f"{identifier}: listed twice")
        by_id[identifier] = {key: str(value).strip() for key, value in row.items()}
    for identifier in expected_ids:
        entry = by_id.get(identifier)
        if entry is None:
            problems.append(f"{identifier}: not annotated")
            continue
        if not entry.get("annotator_id"):
            problems.append(f"{identifier}: no annotator")
        for label, allowed in labels.items():
            if entry.get(label, "") not in allowed:
                problems.append(
                    f"{identifier}: {label} is {entry.get(label, '')!r}, expected one of {allowed}"
                )
    if problems:
        shown = "; ".join(problems[:5])
        raise AuditIncompleteError(f"{what}: {len(problems)} problem(s), e.g. {shown}")
    return {identifier: by_id[identifier] for identifier in expected_ids}


def _verifier_agreement(
    claim_ids: Sequence[str],
    human: Mapping[str, Mapping[str, str]],
    verifier: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """How the person's support label compares with the verifier's outcome for the claims that were sent.
    Every sent claim passed the verifier, so this is the share of them a person also finds supported; a
    kappa needs claims the verifier rejected, which are not in a sent answer."""
    table: Counter[str] = Counter()
    for claim_id in claim_ids:
        outcome = str(verifier.get(claim_id, {}).get("outcome", "unknown"))
        table[f"verifier_{outcome}__human_{human[claim_id]['claim_supported_by_cited_evidence']}"] += 1
    agreed = sum(count for name, count in table.items() if name.endswith("__human_supported"))
    return {
        "table": dict(sorted(table.items())),
        "sent_claims_a_person_also_finds_supported": agreed,
        "n": len(claim_ids),
        "rate": round(agreed / len(claim_ids), 4) if claim_ids else None,
    }


def _agreement(
    identifiers: Sequence[str],
    first: Mapping[str, Mapping[str, str]],
    second: Mapping[str, Mapping[str, str]],
    labels: Mapping[str, tuple[str, ...]],
) -> dict[str, Any]:
    table: dict[str, Any] = {}
    for label in labels:
        left = [first[identifier][label] for identifier in identifiers]
        right = [second[identifier][label] for identifier in identifiers]
        same = sum(1 for a, b in zip(left, right, strict=True) if a == b)
        kappa = cohen_kappa(left, right) if identifiers else None
        table[label] = {
            "n": len(identifiers),
            "raw_agreement": round(same / len(identifiers), 4) if identifiers else None,
            "cohen_kappa": round(kappa, 4) if kappa is not None else None,
        }
    return table


# --- what annotators read -----------------------------------------------------------------------------------


def instructions_markdown(package: AuditPackage) -> str:
    """Annotation instructions for the package (the README of the audit directory)."""
    answer_values = "\n".join(
        f"| `{label}` | {', '.join(values)} |" for label, values in ANSWER_LABELS.items()
    )
    claim_values = "\n".join(f"| `{label}` | {', '.join(values)} |" for label, values in CLAIM_LABELS.items())
    second = len(package.second_annotator_ids)
    return f"""# Answer audit: instructions for annotators

Status: **package prepared; audit delegated and pending (not started).** No answer in this package has been
judged by a person. The files here were generated by software from the answer evaluation set;
`audit_status.json` records the state.

The audit is delegated to an independent second developer and is scheduled after the last milestone of the
project (DECISIONS.md, D-032). Until it is done, every criterion that depends on it is reported as
DELEGATED / PENDING and nothing here counts as acceptance. Before starting, run `eye-of-ra
answer-audit-package --check`: if the answers have changed since this package was written, regenerate it
first (the blind identifiers stay the same).

## What you are judging

{len(package.items)} answers that the system gave to questions about a photographed landmark, and the
{len(package.claim_ids)} statements those answers quote from text sources. For every answer you decide
whether the question could be answered from the evidence, whether the answer addresses it and is correct,
and whether declining to answer was right. For every quoted statement you decide whether the source says
it, whether the cited passage supports it, whether it is about the right monument, whether it is relevant
to the question, and, as far as you can check independently, whether it is true.

Your judgement is the measurement. Do not try to guess what the system "meant", and do not consult the
system's own checks: they are deliberately not in the files you read.

## Files

| File | Use |
|---|---|
| `REVIEW_SHEET.md` | The items in reading form, with the full text of the evidence. Read this. |
| `items.jsonl`, `evidence.jsonl` | The same content as data. |
| `answer_annotation_template.csv` | One row per answer: fill every label and your `annotator_id`. |
| `claim_annotation_template.csv` | One row per quoted statement: fill every label and your id. |
| `second_annotator_sample.csv` | The {second} answers a second person annotates independently. |
| `key.json` | Not among the files you are given. It is withheld until you have finished. |
| `audit_status.json` | The state of the audit. |

For each item the review sheet prints the question, the answer as a user sees it, every claim with the
passage it cites, and the other passages that were retrieved for the question.

**You must not see `key.json` before you have returned your annotation files**, nor the evaluation reports
and the answer set of the repository (`HANDOFF.md` lists them): they state what the system expected and
found for each answer. If one of them is among the files you were given, do not open it and tell the person
who coordinates the audit.

## Procedure

1. Copy the two templates to `annotations/<your id>_answers.csv` and `annotations/<your id>_claims.csv`.
2. Work through `REVIEW_SHEET.md` in order. Judge each item only from what is printed for it and from
   sources you look up yourself; note any outside source you used in `notes`.
3. Fill every label with exactly one of the allowed values below. Leave nothing empty: use
   `not_applicable` or `cannot_verify` where they are offered and apply.
4. The second annotator does the same for the answers in `second_annotator_sample.csv` only, without
   seeing the first annotator's files, and saves to their own two files.
5. Run `eye-of-ra answer-audit-score` on the files. It refuses to score incomplete or malformed
   annotations and reports claim support (AC-10), the label counts and the agreement between annotators.

## Labels for an answer

| Column | Allowed values |
|---|---|
{answer_values}

- `answerable_from_evidence`: do the retrieved passages printed for the item contain what the question
  asks? `partly` when they contain some of it.
- `answer_addresses_question`: does what the answer quotes actually answer the question that was asked
  (not merely mention its subject)? `not_applicable` when the answer quotes nothing.
- `answer_correct`: `correct` when everything stated is right and the question is answered;
  `partially_correct` when it is right but incomplete, or mixes a right statement with an irrelevant one;
  `incorrect` when it states something wrong or answers a different question; `not_applicable` when the
  answer quotes nothing.
- `abstention_appropriate`: for an answer that quotes nothing: `appropriate` if the evidence did not
  contain the answer or the question should not be answered, `inappropriate` if it did. `not_applicable`
  when the answer quotes something.
- `qualification_missing`: `yes` if the answer should have carried a caveat it does not carry (old or
  undated visitor information, a disputed value, a wrong premise in the question, a statement about a whole
  site used for one monument).

## Labels for a quoted statement

| Column | Allowed values |
|---|---|
{claim_values}

- `quote_matches_source`: is the quoted text in the cited passage word for word?
- `claim_supported_by_cited_evidence`: is "this source states this, about this landmark" entailed by the
  cited passage, read in its context? `partly_supported` when the passage says something narrower, wider
  or about a different subject than the answer makes it appear. This label is acceptance criterion AC-10.
- `right_entity_and_scope`: is the statement about the identified monument itself, not about another
  monument, a part of it, or a whole site, unless the answer says so?
- `relevant_to_question`: does this statement help answer the question? `not_applicable` for an answer
  given without a question.
- `true_as_far_as_verified`: check the statement against a source of your own choosing. `cannot_verify`
  if you could not check it. A statement can be supported by its source and still be false.

## Acceptance

AC-10 (claim support) is met only if at least {MIN_AUDITED_ANSWERS} answers are audited and at least
{CLAIM_SUPPORT_TARGET:.0%} of the quoted statements are labelled `supported`. Agreement between the two
annotators is reported as raw agreement and Cohen's kappa per label; a low kappa means the labels are not
yet reliable and the disagreements have to be discussed and recorded before any rate is quoted.
"""


def handoff_markdown(package: AuditPackage) -> str:
    """Rules for the person who coordinates the audit: what annotators receive and what they must not."""
    annotator = "\n".join(f"- `{name}`" for name in ANNOTATOR_FILES)
    withheld = "\n".join(f"- `{name}`" for name in WITHHELD_REPOSITORY_FILES)
    return f"""# Answer audit: handing the package over

For the person who coordinates the audit, not for annotators.

## The rule

**`key.json` must never be supplied to an annotator before that annotator has finished and returned both
annotation files.** It maps the blind identifiers to the evaluation cases and holds what each case expected,
how the answer was classified automatically and what the system's own verifier found. An annotator who has
seen it is no longer independent: their labels cannot be used for claim support (AC-10), for correctness or
for agreement, and the audit has to be repeated by someone else.

## What an annotator receives

{annotator}

The second annotator receives the same files and `second_annotator_sample.csv`, and never the first
annotator's files. `eye-of-ra answer-audit-bundle --out <folder>` writes exactly these files to a folder
outside the package (add `--second-annotator` for the second person) after checking that the package is
intact; it never copies `key.json`.

## What no annotator receives before finishing

- `key.json`
{withheld}

These repository files state, case by case, what was expected or found. The package lives inside the
repository, so do **not** hand an annotator the repository, or the whole package folder, while they are
annotating: hand them the bundle. If the project is handed over together with the audit, the bundle goes
first and the rest follows when the annotation files are back.

## Procedure

1. `eye-of-ra answer-audit-package --check` reports CURRENT (this package: {len(package.items)} answers,
   {len(package.claim_ids)} claims, content hash `{package_digest(package)}`). If it reports STALE,
   regenerate the package before anyone starts.
2. Write a bundle for each annotator and give each only their bundle.
3. Collect each annotator's two files into `annotations/` of this package.
4. Only now is `key.json` used: `eye-of-ra answer-audit-score` reads it to compare the labels with the
   verifier's results. Annotators may see it after their files are in.
5. If `key.json` or one of the files above reached an annotator early, record that in `annotations/` and do
   not use that annotator's labels.
"""


def review_sheet_markdown(package: AuditPackage) -> str:
    """Every item in reading form, with the full text of the evidence each claim cites."""
    evidence = {entry["evidence_id"]: entry for entry in package.evidence}
    lines = [
        "# Answer audit: review sheet",
        "",
        "Generated by software. Nothing on this sheet is a human judgement. See `README.md`.",
        "",
    ]
    for number, item in enumerate(package.items, start=1):
        lines += [
            f"## {number}. `{item['audit_id']}`",
            "",
            f"**Photograph identified as:** {item['identified_landmark']}",
            "",
            f"**Question:** {item['question']}",
            "",
            f"**Answer as shown ({item['answer_status']}):** {item['answer']}",
            "",
        ]
        statements = [claim for claim in item["claims"] if claim["kind"] == ClaimKind.SOURCE_STATEMENT.value]
        for claim in statements:
            lines += [f'**Claim `{claim["claim_id"]}`** quotes: "{claim["quote"]}"', ""]
            for evidence_id in claim["cited_evidence_ids"]:
                lines += _evidence_lines(evidence.get(evidence_id), "Cited passage")
        cited = {evidence_id for claim in statements for evidence_id in claim["cited_evidence_ids"]}
        # The other retrieved passages decide whether a question could have been answered: they are printed
        # in full when the answer quotes nothing, and by reference (full text in evidence.jsonl) otherwise.
        for evidence_id in item["retrieved_evidence_ids"]:
            if evidence_id not in cited:
                lines += _evidence_lines(
                    evidence.get(evidence_id), "Retrieved, not cited", full=not statements
                )
        lines += ["---", ""]
    return "\n".join(lines)


def _evidence_lines(entry: Mapping[str, Any] | None, label: str, *, full: bool = True) -> list[str]:
    if entry is None:
        return [f"> {label}: (not available)", ""]
    source = ", ".join(str(part) for part in (entry["publisher"], entry["title"], entry["section"]) if part)
    if not full:
        return [f"> {label} `{entry['evidence_id']}` ({source}); full text in `evidence.jsonl`.", ""]
    return [
        f"> {label} `{entry['evidence_id']}` ({source}; {entry['source_url']}):",
        ">",
        f"> {entry['text']}",
        "",
    ]
