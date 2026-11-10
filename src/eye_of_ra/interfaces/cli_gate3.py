"""Gate 3 commands (Milestone 9): ``gate3-preregister``, ``gate3-evaluate`` and ``gate3-report``.

The test-access protocol, in the order it is followed:

1. ``gate3-evaluate --split val`` and ``--split calib`` rehearse the batch on development data. Their output
   goes to the git-ignored artifacts folder and is never a result.
2. ``gate3-preregister`` writes the preregistration: the plan, the production configuration, and the
   fingerprints of the code (source snapshot) and of the data (evaluation inputs) as they are then.
3. ``gate3-evaluate --final`` asks the ledger for a grant. It is refused unless the preregistration matches
   the code and data on disk and the ledger holds no earlier access. The start of the run is written to the
   ledger before any test record is read; each stage's result is saved as soon as it exists; the outcome is
   written to the ledger. A failed run stays failed: there is no second run.
4. ``gate3-report`` renders the tables, plots and error taxonomy from the result file.

The reserved holdout split is never loaded: the manifest rows and the cached vectors of every split the
batch does not evaluate are dropped before anything is computed.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.metadata
import json
import platform
import sys
import time
import traceback
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

from eye_of_ra import __version__
from eye_of_ra.adapters.answer_set import AnswerSetError, answer_set_digest, load_answer_set
from eye_of_ra.adapters.embeddings_io import cached_image_ids, load_embedding_subset
from eye_of_ra.adapters.evaluation_inputs import file_sha256, summary
from eye_of_ra.adapters.manifest_io import read_manifest_records
from eye_of_ra.adapters.numpy_gallery import NumpyGalleryIndex
from eye_of_ra.adapters.question_set import QuestionSetError, load_question_set, question_set_digest
from eye_of_ra.adapters.recognizers import make_recognizer
from eye_of_ra.adapters.registry_loader import load_registry
from eye_of_ra.adapters.retrievers import make_text_retriever
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.adapters.source_snapshot import run_provenance
from eye_of_ra.adapters.split_access_ledger import (
    close_test_access,
    open_test_access,
    read_ledger,
    read_preregistration,
)
from eye_of_ra.application.gate3_eval import (
    DEFAULT_PLAN,
    STAGES,
    Gate3Inputs,
    Gate3Plan,
    PipelineVariant,
    derive_sections,
    run_gate3,
)
from eye_of_ra.application.gate3_plots import render_plots
from eye_of_ra.application.gate3_report import apply_blocks, check_blocks, render_blocks
from eye_of_ra.application.pipeline import SlicePipeline
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.answers import AnswerPolicy
from eye_of_ra.domain.records import RecordStage, Split
from eye_of_ra.domain.scoring import RecognitionPolicy
from eye_of_ra.domain.slice import SliceSpec
from eye_of_ra.domain.split_access import (
    PURPOSE_GATE3,
    STATUS_COMPLETED,
    STATUS_FAILED,
    FrozenSplitGrant,
    SplitAccessError,
    require_access,
)
from eye_of_ra.domain.visual_evidence import FusionPolicy
from eye_of_ra.interfaces.cli_provenance import (
    DEFAULT_ANSWER_SET,
    DEFAULT_QUESTION_SET,
    collect_evaluation_inputs,
)
from eye_of_ra.interfaces.composition import (
    PipelineUnavailableError,
    build_pipeline,
    load_policy,
    load_provenance,
    slice_paths,
    usable_text_evidence,
)

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
EXIT_USAGE: Final = 2
PREREGISTRATION: Final = Path("reports/milestone_09_preregistration.json")
LEDGER: Final = Path("reports/milestone_09_test_access_ledger.json")
RESULTS: Final = Path("reports/milestone_09_gate3_eval.json")
REPORT: Final = Path("reports/milestone_09_research_validation.md")
PLOTS: Final = Path("reports/milestone_09_plots")
PROTOCOL_DOCUMENT: Final = Path("reports/milestone_09_test_access_protocol.md")
MANIFEST: Final = Path("reports/milestone_09_reproducibility.json")
FINAL_COMMAND: Final = "uv run eye-of-ra gate3-evaluate --final"
HOLDOUT_STATEMENT: Final = (
    "not evaluated: the rows of splits other than the gallery, the calibration split and the evaluated "
    "split are discarded when the manifest is read, and their cached vectors are never copied out of the "
    "embedding cache"
)
REHEARSAL_SPLITS: Final = (Split.VAL.value, Split.CALIB.value)
AUTHORIZATION: Final = (
    "Milestone 9 brief (owner instruction of 2026-11-10): the frozen test split of dataset 0.2.0 may be "
    "accessed once, for the final Gate 3 evaluation, in one controlled batch."
)
PRIOR_EXPOSURE: Final = (
    "The test split of dataset 0.2.0 was scored once before, in Milestone 5 (D-025, "
    "reports/milestone_05_slice_eval.json): four recognition candidates, among them the production policy "
    "evaluated here, and the production policy was retained with those numbers known. The recognition "
    "results of this batch are therefore a reproduction on an already seen split, not a first look. Visual "
    "evidence, predicted-landmark retrieval, answers and every ablation other than the recognition rules "
    "have not been run on the test split before. Separately, a gated regression test "
    "(tests/integration/test_pipeline_real.py) pinned the decisions of nine test-split images published in "
    "Milestone 5 and was part of the gated quality runs of Milestones 5 to 8; it was also run once during "
    "Milestone 9, on 2026-11-10 at about 13:08 UTC, before its pins were moved to calibration-split images. "
    "That run printed pass or fail only, produced no number and changed nothing. It is recorded here as a "
    "deviation from the rule that no command reads the test split before the final batch."
)
PROTOCOL: Final = (
    "Development, selection, tuning and debugging use val and calib only; rehearsals of this batch run on "
    "them and are never results.",
    "The plan, the production configuration, the thresholds, the seed and the number of bootstrap "
    "replicates are frozen by this document before any test record is read.",
    "The final command is refused unless the source snapshot, the evaluation-input fingerprint, the "
    "manifest and the calibration file equal the fingerprints recorded here.",
    "The start of the run is written to the test-access ledger before any test image is loaded or scored; "
    "an entry of any status closes the test split. Before that, the manifest (one file for all splits) is "
    "parsed and the image ids of its test rows are compared with the id list of the embedding cache; no "
    "vector, score, decision or label of a test image is used.",
    "The preregistration, the ledger and the result have one fixed location each; the ledger is created "
    "exclusively.",
    "All preregistered evaluations run in one batch. Nothing is inspected between stages and nothing is "
    "run a second time. A technical failure is recorded in the ledger and the work stops.",
    "The reserved holdout split is never read, sampled, scored, visualised or inspected: its manifest "
    "rows and cached vectors are dropped before anything is computed, and every scoring path refuses it.",
    "No configuration is selected or changed from the test results. The production configuration stays "
    "as frozen here whatever the batch shows.",
)


def register(commands: Any, settings: Settings) -> None:
    prepare = commands.add_parser(
        "gate3-preregister", help="freeze the Gate 3 plan, configuration and fingerprints before test access"
    )
    prepare.add_argument("--spec", type=Path, default=settings.slice_spec_path, help="slice specification")
    prepare.add_argument(
        "--rehearsal",
        type=Path,
        action="append",
        default=[],
        help="a rehearsal result made with the code being frozen (repeatable)",
    )
    prepare.add_argument(
        "--replace", action="store_true", help="replace a preregistration that has not been used yet"
    )
    prepare.set_defaults(handler=cmd_preregister)

    evaluate = commands.add_parser(
        "gate3-evaluate", help="run the Gate 3 batch: a rehearsal on val or calib, or the one final test run"
    )
    evaluate.add_argument("--spec", type=Path, default=settings.slice_spec_path, help="slice specification")
    mode = evaluate.add_mutually_exclusive_group(required=True)
    mode.add_argument("--split", choices=REHEARSAL_SPLITS, help="rehearse on a development split")
    mode.add_argument(
        "--final", action="store_true", help="the one preregistered run on the frozen test split"
    )
    evaluate.add_argument("--out", type=Path, default=None, help="rehearsal only: result file")
    evaluate.add_argument(
        "--smoke",
        type=int,
        default=None,
        help="rehearsal only: keep this many images per label and landmark (a quick check of the code)",
    )
    evaluate.set_defaults(handler=cmd_evaluate)

    report = commands.add_parser(
        "gate3-report", help="render or check the tables and plots of the research report from a result"
    )
    report.add_argument("--results", type=Path, default=RESULTS, help="Gate 3 result file")
    report.add_argument("--report", type=Path, default=REPORT, help="the research report (Markdown)")
    report.add_argument("--plots", type=Path, default=PLOTS, help="folder of the generated figures")
    action = report.add_mutually_exclusive_group(required=True)
    action.add_argument("--update", action="store_true", help="refresh the blocks and write the plots")
    action.add_argument("--check", action="store_true", help="fail when a block or a plot is stale")
    action.add_argument("--blocks", type=Path, default=None, help="write every block to this file")
    action.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="write the reproducibility manifest (hashes of every Gate 3 artifact) to this file",
    )
    action.add_argument(
        "--check-manifest", type=Path, default=None, help="fail when a recorded artifact hash is stale"
    )
    report.set_defaults(handler=cmd_report)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _say(text: str) -> None:
    """A progress line. A closed or broken output stream must never end a run that cannot be repeated."""
    with contextlib.suppress(OSError, ValueError):
        print(text, flush=True)


def _write_json(path: Path, document: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def environment() -> dict[str, Any]:
    """Interpreter, platform and the versions of the packages the numbers depend on."""
    versions: dict[str, str | None] = {}
    for package in ("numpy", "torch", "timm", "pillow", "pydantic"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "packages": versions,
        "eye_of_ra": __version__,
    }


def current_fingerprints(settings: Settings, spec: SliceSpec) -> tuple[dict[str, str], dict[str, Any]]:
    """The four fingerprints a preregistration freezes, as they are on disk now, and the provenance record
    they come from (base commit, source snapshot, evaluation inputs)."""
    paths = slice_paths(settings, spec)
    provenance = run_provenance(Path())
    inputs = collect_evaluation_inputs(settings, spec, DEFAULT_ANSWER_SET)
    frozen = {
        "source_snapshot_sha256": str(provenance["source_snapshot"]["sha256"]),
        "evaluation_inputs_sha256": str(inputs["sha256"]),
        "manifest_sha256": file_sha256(paths.manifest),
        "calibration_sha256": file_sha256(paths.calibration),
    }
    return frozen, {**provenance, "evaluation_inputs": summary(inputs)}


def production_configuration(settings: Settings, spec: SliceSpec) -> dict[str, Any]:
    """The configuration under evaluation: the calibrated recognition policy and the pipeline settings."""
    loaded = load_policy(slice_paths(settings, spec).calibration)
    policy = loaded.policy
    if not isinstance(policy, RecognitionPolicy):
        raise PipelineUnavailableError("the calibration file is in the Milestone 4 format; run calibrate")
    configuration = {
        "recognition": {
            "recognizer": loaded.recognizer_name,
            "rule": policy.rule.value,
            "threshold": policy.threshold,
            "min_margin": policy.min_margin,
            "calibration": dict(loaded.metadata),
        },
        "pipeline": {
            "encoder": f"timm:{settings.encoder_model}@{settings.encoder_image_size}",
            "text_retriever": settings.text_retriever,
            "fusion_policy": settings.fusion_policy,
            "answer_policy": settings.answer_policy,
            "text_evidence_k": settings.text_evidence_k,
            "max_answer_claims": settings.max_answer_claims,
            "visitor_info_max_age_days": settings.visitor_info_max_age_days,
            "answer_intent_evidence": settings.answer_intent_evidence,
            "visual_max_per_group": settings.visual_max_per_group,
        },
    }
    plain: dict[str, Any] = json.loads(json.dumps(configuration))  # as a JSON file gives it back
    return plain


def split_sizes(records: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """Admitted images per split and label status. The holdout is not counted: nothing reads it."""
    sizes: dict[str, Counter[str]] = {}
    for record in records:
        split = record.get("split")
        if record.get("record_stage") != RecordStage.ADMITTED.value or split in (
            None,
            Split.HOLDOUT.value,
            Split.UNASSIGNED.value,
        ):
            continue
        sizes.setdefault(str(split), Counter())[str(record.get("label_status"))] += 1
    return {split: dict(sorted(counts.items())) for split, counts in sorted(sizes.items())}


def cmd_preregister(args: argparse.Namespace, settings: Settings) -> int:
    spec = load_slice_spec(args.spec)
    paths = slice_paths(settings, spec)
    try:
        entries = read_ledger(LEDGER)
    except SplitAccessError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if entries:
        print("error: the test split has been accessed; the preregistration is closed", file=sys.stderr)
        return EXIT_USAGE
    if PREREGISTRATION.exists() and not args.replace:
        print(f"error: {PREREGISTRATION} exists; --replace it only before test access", file=sys.stderr)
        return EXIT_USAGE
    problems = DEFAULT_PLAN.problems()
    if problems:
        print("error: " + "; ".join(problems), file=sys.stderr)
        return EXIT_USAGE
    try:
        frozen, provenance = current_fingerprints(settings, spec)
        production = production_configuration(settings, spec)
    except (PipelineUnavailableError, OSError) as exc:
        print(f"error: the slice artifacts are not built: {exc}", file=sys.stderr)
        return EXIT_USAGE
    rehearsals = []
    for path in args.rehearsal:
        document = json.loads(path.read_text(encoding="utf-8"))
        rehearsals.append(
            {
                "path": path.as_posix(),
                "sha256": file_sha256(path),
                "split": document.get("split"),
                "source_snapshot_sha256": document.get("provenance", {})
                .get("source_snapshot", {})
                .get("sha256"),
                "made_with_the_frozen_source": document.get("provenance", {})
                .get("source_snapshot", {})
                .get("sha256")
                == frozen["source_snapshot_sha256"],
                "completed_stages": document.get("stages_completed"),
            }
        )
    document = {
        "format_version": 1,
        "registered_at": _now(),
        "purpose": PURPOSE_GATE3,
        "authorization": AUTHORIZATION,
        "slice_id": spec.slice_id,
        "dataset_version": spec.dataset_version,
        "split_version": spec.split_version,
        "evaluation_split": Split.TEST.value,
        "command": FINAL_COMMAND,
        "frozen": frozen,
        "provenance": provenance,
        "production": production,
        "plan": DEFAULT_PLAN.as_dict(),
        "evaluation_sets": {
            "retrieval_questions": {
                "path": DEFAULT_QUESTION_SET.as_posix(),
                "sha256": question_set_digest(DEFAULT_QUESTION_SET),
            },
            "answer_cases": {
                "path": DEFAULT_ANSWER_SET.as_posix(),
                "sha256": answer_set_digest(DEFAULT_ANSWER_SET),
            },
            "note": (
                "Both sets are agent-authored and were used during development (D-Q23, D-Q25). The frozen "
                "part of this evaluation is the image split; every text and answer score is a string "
                "match or a rule check against that gold."
            ),
        },
        "split_sizes": split_sizes(read_manifest_records(paths.manifest)),
        "prior_exposure": PRIOR_EXPOSURE,
        "protocol": list(PROTOCOL),
        "rehearsals": rehearsals,
    }
    _write_json(PREREGISTRATION, document)
    print(f"preregistration written: {PREREGISTRATION}")
    print(f"  source snapshot   {frozen['source_snapshot_sha256']}")
    print(f"  evaluation inputs {frozen['evaluation_inputs_sha256']}")
    print(f"  sha256 of the file {file_sha256(PREREGISTRATION)}")
    return EXIT_OK


def build_variant(settings: Settings, variant: PipelineVariant) -> SlicePipeline:
    own = (
        settings
        if variant.text_retriever == settings.text_retriever
        else settings.model_copy(update={"text_retriever": variant.text_retriever})
    )
    return build_pipeline(
        own,
        fusion_policy=FusionPolicy(variant.fusion_policy),
        answer_policy=AnswerPolicy(variant.answer_policy),
        text_k=variant.text_k,
        widen_evidence=variant.widen_evidence,
        visual_k=variant.visual_k,
    )


def load_inputs(
    settings: Settings,
    spec: SliceSpec,
    plan: Gate3Plan,
    split: Split,
    authorize: Callable[[], FrozenSplitGrant | None],
) -> tuple[Gate3Inputs, FrozenSplitGrant | None]:
    """Load what the batch may read and nothing else: admitted records and cached vectors of the gallery,
    the calibration split and the evaluated split. Everything that does not depend on the evaluated split
    (pipelines, corpus, question sets, gallery index) is built first, so that a missing artifact is found
    before the test split is touched; ``authorize`` is called only then, immediately before the records of
    the evaluated split are selected."""
    paths = slice_paths(settings, spec)
    registry = load_registry(settings.registry_path)
    reference = next(v for v in plan.pipeline_variants if v.name == plan.reference_pipeline)
    configured = (settings.answer_policy, settings.fusion_policy, settings.text_retriever)
    if configured != (reference.answer_policy, reference.fusion_policy, reference.text_retriever):
        raise PipelineUnavailableError(
            f"the settings {configured} are not the preregistered production configuration"
        )
    loaded = load_policy(paths.calibration)
    production = next(v for v in plan.recognition_variants if v.name == plan.reference_recognition)
    if not isinstance(loaded.policy, RecognitionPolicy) or loaded.recognizer_name != production.recognizer:
        raise PipelineUnavailableError("the calibration file does not hold the preregistered recognizer")
    pipelines = {variant.name: build_variant(settings, variant) for variant in plan.pipeline_variants}
    model_id = pipelines[plan.reference_pipeline].model_id
    text = usable_text_evidence(settings, paths.corpus_dir, registry)
    _header, questions = load_question_set(DEFAULT_QUESTION_SET)
    answer_set = load_answer_set(DEFAULT_ANSWER_SET)
    index = NumpyGalleryIndex.load(paths.gallery_dir)
    names = {variant.recognizer for variant in plan.recognition_variants}
    recognizers = {name: make_recognizer(name) for name in sorted(names)}
    retrievers = {name: make_text_retriever(name, text.chunks, text.aliases) for name in plan.retrievers}
    cache = paths.artifacts_dir / "embeddings"
    all_records = read_manifest_records(paths.manifest)
    gallery_phash = {image_id: item.phash for image_id, item in load_provenance(all_records).valid.items()}

    def admitted(names: set[str]) -> list[dict[str, Any]]:
        return [
            record
            for record in all_records
            if record.get("record_stage") == RecordStage.ADMITTED.value and record.get("split") in names
        ]

    # The gallery and the calibration split first: a cache that is missing, unreadable or incomplete for
    # them is found here, before the evaluated split is asked for.
    base = admitted({Split.GALLERY.value, Split.CALIB.value})
    try:
        base_vectors = load_embedding_subset(cache, model_id, {str(record["image_id"]) for record in base})
        cached = set(cached_image_ids(cache, model_id))
    except (OSError, ValueError, KeyError) as exc:
        raise PipelineUnavailableError(f"no usable embedding cache for {model_id}: {exc}") from exc
    if len(base_vectors.image_ids) != len(base):
        raise PipelineUnavailableError(
            f"the embedding cache lacks {len(base) - len(base_vectors.image_ids)} gallery or calib images"
        )
    # The evaluated split is checked by image id only, against the cache's list of ids: an incomplete
    # cache must be found before the split is opened, not after. No vector of it is loaded here.
    evaluated_ids = [str(record["image_id"]) for record in admitted({split.value})]
    absent = sum(1 for image_id in evaluated_ids if image_id not in cached)
    if absent or not evaluated_ids:
        raise PipelineUnavailableError(
            f"the embedding cache lacks {absent} of the {len(evaluated_ids)} images of the "
            f"{split.value} split; run embed-splits"
        )
    access = authorize()
    require_access([split], access)
    records = admitted({Split.GALLERY.value, Split.CALIB.value, split.value})
    embeddings = load_embedding_subset(cache, model_id, {str(record["image_id"]) for record in records})
    available = set(embeddings.image_ids)
    without_vector = [record["image_id"] for record in records if record["image_id"] not in available]
    records = [record for record in records if record["image_id"] in available]
    inputs = Gate3Inputs(
        records=records,
        embeddings=embeddings,
        recognizers=recognizers,
        production_policy=loaded.policy,
        pipelines=pipelines,
        retrievers=retrievers,
        questions=questions,
        cases=answer_set.cases,
        injections=answer_set.injections,
        control=answer_set.control,
        injection_question=answer_set.injection_question or plan.image_question,
        aliases=text.aliases,
        landmark_ids=spec.landmark_ids,
        landmark_names={landmark.id: landmark.name_en for landmark in registry.landmarks},
        sites={landmark.id: landmark.site_id for landmark in registry.landmarks},
        gallery_vectors=dict(zip(index.image_ids, index.vectors, strict=True)),
        gallery_phash=gallery_phash,
        extra={
            "records_by_split": dict(sorted(Counter(str(record["split"]) for record in records).items())),
            "records_without_cached_vector": len(without_vector),
            "encoder": model_id,
            "gallery_index_size": index.size,
            "policy_metadata": dict(pipelines[plan.reference_pipeline].policy_metadata),
        },
    )
    return inputs, access


def cmd_evaluate(args: argparse.Namespace, settings: Settings) -> int:
    spec = load_slice_spec(args.spec)
    paths = slice_paths(settings, spec)
    plan = DEFAULT_PLAN
    final = bool(args.final)
    if final and args.smoke is not None:
        print(
            "error: the final run evaluates the whole test split; --smoke is for rehearsals", file=sys.stderr
        )
        return EXIT_USAGE
    split = Split.TEST if final else Split(args.split)
    kind = "final" if final else f"rehearsal-{split.value}"
    run_id = f"gate3-{kind}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
    if final and args.out is not None:
        print("error: the final run writes its result to the one fixed location", file=sys.stderr)
        return EXIT_USAGE
    # The protocol files of the final run have fixed locations: a ledger or a result that could be
    # pointed elsewhere would let a second run pass every check.
    out = RESULTS if final else args.out or paths.artifacts_dir / "gate3" / f"rehearsal_{split.value}.json"
    stage_dir = paths.artifacts_dir / "gate3" / run_id
    preregistration: dict[str, Any] | None = None
    try:
        if final:
            if out.exists():
                raise SplitAccessError(f"{out} exists; a Gate 3 result is never overwritten")
            document, digest = read_preregistration(PREREGISTRATION)
            if document.get("plan") != plan.as_dict():
                raise SplitAccessError("the plan in the code is not the preregistered plan")
            if document.get("production") != production_configuration(settings, spec):
                raise SplitAccessError("the production configuration is not the preregistered one")
            preregistration = {"path": PREREGISTRATION.as_posix(), "sha256": digest}
        frozen, provenance = current_fingerprints(settings, spec)
    except (SplitAccessError, PipelineUnavailableError, OSError) as exc:
        # Nothing of the evaluated split has been read at this point, so this is not an access.
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    granted: list[FrozenSplitGrant] = []

    def authorize() -> FrozenSplitGrant | None:
        """Open test access for the final run: checked against the ledger and recorded before it returns."""
        if not final:
            return None
        grant = open_test_access(
            LEDGER,
            PREREGISTRATION,
            run_id=run_id,
            command=FINAL_COMMAND,
            current=frozen,
            started_at=_now(),
            details={
                "dataset_version": spec.dataset_version,
                "slice_id": spec.slice_id,
                "evaluation_split": split.value,
                "frozen": frozen,
                "base_commit": provenance.get("base_commit"),
                "result_file": out.as_posix(),
                "stage_directory": stage_dir.as_posix(),
            },
        )
        granted.append(grant)
        _say(f"test access granted: run {run_id}; ledger {LEDGER}")
        return grant

    completed: list[str] = []

    def on_stage(stage: str, result: dict[str, Any]) -> None:
        _write_json(stage_dir / f"{len(completed) + 1}_{stage}.json", result)
        completed.append(stage)

    started = time.perf_counter()
    started_at = _now()

    def failed(error: str) -> None:
        """Record a failure after test access. The batch is not run again."""
        detail = {"error": error, "stages_completed": list(completed)}
        close_test_access(LEDGER, granted[0], STATUS_FAILED, finished_at=_now(), details=detail)
        _write_json(stage_dir / "FAILED.json", {**detail, "traceback": traceback.format_exc()})
        _say(
            f"error: the Gate 3 run failed after test access ({error}). The failure is in the ledger; "
            f"the batch is NOT run again. Stages saved: {completed}"
        )

    try:
        inputs, access = load_inputs(settings, spec, plan, split, authorize)
        results = run_gate3(
            inputs,
            plan,
            split,
            access=access,
            on_stage=on_stage,
            progress=_say,
            smoke_limit=args.smoke,
            derive=False,
        )
        if list(completed) != list(STAGES):
            raise RuntimeError(f"stages completed {completed}, expected {list(STAGES)}")
        report: dict[str, Any] = {
            "kind": "gate3_final" if final else "gate3_rehearsal",
            "run_id": run_id,
            "split": split.value,
            "is_result": final,
            "smoke_limit": args.smoke,
            "note": (
                "Gate 3 evaluation on the frozen test split, run once under the test-access protocol."
                if final
                else "REHEARSAL on development data: checks that the batch runs. These numbers are not "
                "results."
            ),
            "started_at": started_at,
            "finished_at": _now(),
            "evaluation_seconds": round(time.perf_counter() - started, 1),
            "package_version": __version__,
            "slice_id": spec.slice_id,
            "dataset_version": spec.dataset_version,
            "split_version": spec.split_version,
            "command": FINAL_COMMAND if final else f"uv run eye-of-ra gate3-evaluate --split {split.value}",
            "preregistration": preregistration,
            "frozen": frozen,
            "provenance": provenance,
            "production": production_configuration(settings, spec),
            "plan": plan.as_dict(),
            "environment": environment(),
            "inputs": dict(inputs.extra),
            "evaluation_sets": {
                "retrieval_questions": {
                    "path": DEFAULT_QUESTION_SET.as_posix(),
                    "sha256": question_set_digest(DEFAULT_QUESTION_SET),
                    "questions": len(inputs.questions),
                },
                "answer_cases": {
                    "path": DEFAULT_ANSWER_SET.as_posix(),
                    "sha256": answer_set_digest(DEFAULT_ANSWER_SET),
                    "cases": len(inputs.cases),
                },
            },
            "stages_completed": list(completed),
            "holdout": HOLDOUT_STATEMENT,
            **results,
        }
        # Everything measured on the evaluated split is now on disk, before anything is derived from it.
        _write_json(stage_dir / "stages_complete.json", report)
        derivation_error: str | None = None
        try:
            report.update(derive_sections(results, plan))
        except Exception:
            # The derived sections are pure functions of the stage results. A defect in them is not a
            # failure of the evaluation: the stage results stand and nothing has to be read again.
            derivation_error = traceback.format_exc()
            report["derivation_error"] = derivation_error
        _write_json(out, report)
    except KeyboardInterrupt:
        if granted:
            failed("interrupted")
        raise
    except Exception as exc:
        if granted:
            failed(f"{type(exc).__name__}: {exc}")
            return EXIT_FAILED
        known = (PipelineUnavailableError, SplitAccessError, QuestionSetError, AnswerSetError, OSError)
        if isinstance(exc, known):
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
        raise
    if access is not None:
        close_test_access(
            LEDGER,
            access,
            STATUS_COMPLETED,
            finished_at=_now(),
            details={
                "stages_completed": list(completed),
                "result_sha256": file_sha256(out),
                "evaluation_seconds": report["evaluation_seconds"],
                "derived_sections": "failed" if derivation_error else "complete",
            },
        )
    _say(f"{report['kind']} on {split.value}: {len(completed)} stages in {report['evaluation_seconds']} s")
    if derivation_error:
        _say(
            "error: the five stages completed and are saved, but the derived sections (consistency, error "
            f"taxonomy, acceptance table) could not be computed:\n{derivation_error}"
        )
        return EXIT_FAILED
    for row in report["acceptance"]:
        _say(f"  {row['id']:6} {row['status']}")
    _say(f"result: {out}")
    return EXIT_OK


def cmd_report(args: argparse.Namespace, _settings: Settings) -> int:
    """Tables and plots are functions of the result file: ``--update`` writes them, ``--check`` compares."""
    try:
        results = json.loads(args.results.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    blocks = render_blocks(results)
    plots = render_plots(results)
    if args.manifest is not None:
        manifest = reproducibility_manifest(results, args)
        _write_json(args.manifest, manifest)
        print(f"reproducibility manifest written: {args.manifest} ({len(manifest['files'])} files)")
        return EXIT_OK
    if args.check_manifest is not None:
        try:
            recorded = json.loads(args.check_manifest.read_text(encoding="utf-8"))["files"]
        except (OSError, ValueError, KeyError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
        current = artifact_hashes(args)
        stale = sorted(
            name for name in recorded.keys() | current.keys() if recorded.get(name) != current.get(name)
        )
        for name in stale:
            print(f"differs from the manifest: {name}")
        print("RESULT: " + ("STALE" if stale else f"CURRENT ({len(recorded)} files)"))
        return EXIT_FAILED if stale else EXIT_OK
    if args.blocks is not None:
        document = "".join(
            f"<!-- gate3:{name} -->\n{content}<!-- /gate3:{name} -->\n\n" for name, content in blocks.items()
        )
        args.blocks.parent.mkdir(parents=True, exist_ok=True)
        args.blocks.write_text(document, encoding="utf-8", newline="\n")
        print(f"{len(blocks)} blocks written: {args.blocks}")
        return EXIT_OK
    try:
        text = args.report.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if args.update:
        try:
            updated = apply_blocks(text, blocks)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE
        args.report.write_text(updated, encoding="utf-8", newline="\n")
        args.plots.mkdir(parents=True, exist_ok=True)
        for name, content in plots.items():
            (args.plots / name).write_text(content, encoding="utf-8", newline="\n")
        print(f"report updated: {args.report}; {len(plots)} plots in {args.plots}")
        return EXIT_OK
    problems = check_blocks(text, blocks)
    for name, content in plots.items():
        target = args.plots / name
        if not target.is_file():
            problems.append(f"missing plot: {name}")
        elif target.read_text(encoding="utf-8") != content:
            problems.append(f"stale plot: {name}")
    for problem in problems:
        print(problem)
    print(
        "RESULT: "
        + ("STALE" if problems else f"CURRENT ({args.results} sha256 {file_sha256(args.results)[:12]})")
    )
    return EXIT_FAILED if problems else EXIT_OK


def artifact_hashes(args: argparse.Namespace) -> dict[str, str]:
    """SHA-256 of every Gate 3 artifact that exists: preregistration, ledger, result, protocol, report and
    figures. The manifest itself is not among them."""
    files = [PREREGISTRATION, LEDGER, args.results, PROTOCOL_DOCUMENT, args.report]
    files += sorted(args.plots.glob("*.svg")) if args.plots.is_dir() else []
    return {item.as_posix(): file_sha256(item) for item in files if item.is_file()}


def reproducibility_manifest(results: Mapping[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    """What is needed to check or repeat the evaluation: the run, its fingerprints and environment, how the
    intervals were made, the commands, and the hash of every artifact."""
    plan = results["plan"]
    return {
        "kind": "gate3_reproducibility_manifest",
        "generated_at": _now(),
        "run": {
            key: results.get(key)
            for key in (
                "run_id",
                "kind",
                "split",
                "command",
                "started_at",
                "finished_at",
                "evaluation_seconds",
            )
        },
        "dataset": {key: results.get(key) for key in ("slice_id", "dataset_version", "split_version")},
        "preregistration": results.get("preregistration"),
        "frozen": results.get("frozen"),
        "provenance": results.get("provenance"),
        "environment": results.get("environment"),
        "resampling": {
            "seed": plan["bootstrap_seed"],
            "replicates": plan["bootstrap_samples"],
            "confidence": 0.95,
            "methods": {
                "image metrics": (
                    "percentile bootstrap over photographer groups (source_group_id), the unit of split "
                    "assignment: domain.metrics.group_bootstrap_interval"
                ),
                "image-question metrics": (
                    "percentile bootstrap resampling photographer groups and questions together: "
                    "domain.metrics.crossed_bootstrap_ratio"
                ),
                "question metrics": (
                    "percentile bootstrap of the mean over questions, 1000 replicates, seed 20261109: "
                    "domain.retrieval_metrics.bootstrap_mean_ci"
                ),
            },
        },
        "commands": {
            "rehearsals (development data, repeatable)": [
                "uv run eye-of-ra gate3-evaluate --split val",
                "uv run eye-of-ra gate3-evaluate --split calib",
            ],
            "preregistration": (
                "uv run eye-of-ra gate3-preregister --rehearsal <val.json> --rehearsal <calib.json>"
            ),
            "final run (once; the ledger refuses a second)": FINAL_COMMAND,
            "report": [
                "uv run eye-of-ra gate3-report --update",
                "uv run eye-of-ra gate3-report --check",
                f"uv run eye-of-ra gate3-report --check-manifest {MANIFEST.as_posix()}",
            ],
            "provenance": [
                "uv run eye-of-ra source-snapshot",
                "uv run eye-of-ra evaluation-inputs",
            ],
        },
        "reproduction": (
            "Every table and figure of the report is regenerated from the result file by gate3-report. The "
            "rehearsals repeat on development data. The final run cannot be repeated under this protocol: "
            "a reproduction on the test split (AC-16, Milestone 12) needs an explicit owner go-ahead and its "
            "own ledger entry (reports/milestone_09_test_access_protocol.md, section 5). Image binaries, "
            "model weights and build artifacts are machine-local (D-008); they are identified by the "
            "evaluation-input fingerprint and the recorded weights checksum, not stored in git."
        ),
        "files": artifact_hashes(args),
    }
