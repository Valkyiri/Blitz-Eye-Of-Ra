"""Slice commands: collect, review, split, build, calibrate, evaluate, ask, serve.

Each command wires adapters into one use case and prints a short summary; detailed outputs go to files under
the manifest or artifacts directories.
"""

from __future__ import annotations

import argparse
import json
import logging.config
import sys
import time
from pathlib import Path
from typing import Any

from eye_of_ra.adapters.commons_client import CommonsClient
from eye_of_ra.adapters.contact_sheets import write_contact_sheets
from eye_of_ra.adapters.corpus import CatalogueFetcher, CorpusError, load_source_catalogue, write_corpus
from eye_of_ra.adapters.image_store import ImageInputError
from eye_of_ra.adapters.manifest_io import read_manifest_lines, read_manifest_records, write_manifest
from eye_of_ra.adapters.numpy_gallery import NumpyGalleryIndex
from eye_of_ra.adapters.recognizers import make_recognizer
from eye_of_ra.adapters.registry_loader import load_registry
from eye_of_ra.adapters.schema_checker import JsonSchemaChecker
from eye_of_ra.adapters.slice_loader import load_slice_spec
from eye_of_ra.application.assign_splits import (
    DEFAULT_MIN_GROUPS,
    GATE_B_MIN_GROUPS,
    GATE_B_MINIMUM_IMAGES,
    M4_MINIMUM_IMAGES,
    assign_splits,
    frozen_assignment,
)
from eye_of_ra.application.build_corpus import build_corpus, corpus_metadata, sources_for_slice
from eye_of_ra.application.build_gallery import build_gallery
from eye_of_ra.application.calibrate import calibrate_policy
from eye_of_ra.application.collect_slice import collect_slice
from eye_of_ra.application.evaluate_slice import evaluate_policy, evaluate_slice
from eye_of_ra.application.normalize_urls import normalize_manifest_urls
from eye_of_ra.application.review import apply_review, parse_review
from eye_of_ra.application.validate_manifest import validate_manifest
from eye_of_ra.config.settings import Settings
from eye_of_ra.domain.aliases import AliasTable
from eye_of_ra.domain.licensing import LicenseTable
from eye_of_ra.domain.recognition import AbstentionPolicy
from eye_of_ra.domain.records import RecordStage, Split
from eye_of_ra.domain.scoring import RecognitionPolicy, ScoreRule
from eye_of_ra.interfaces.composition import (
    PipelineUnavailableError,
    build_pipeline,
    fitted_recognizer,
    load_policy,
    make_decoder,
    make_store,
    make_upload_decoder,
    slice_paths,
)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
MAX_CONNECTIONS = 256
"""Connections the web server takes at once; beyond them it answers 503 itself (D-038). Each must complete
the headers of its next request within ``http_protocol.HEADER_SECONDS``, so idle connections cannot hold
them."""
GRACEFUL_SHUTDOWN_SECONDS = 30
"""On Ctrl+C or SIGTERM the server stops accepting connections and lets requests in progress finish for at
most this long."""
REMOTE_REFUSED = (
    "The demonstration listens on this machine only (127.0.0.1, localhost or ::1). It has no authentication "
    "and no per-client rate limit, so serving it to a network is not supported (D-038)."
)
SERVE_SETUP_HELP = (
    "The demonstration needs the built slice: the manifest, the image store, the gallery index, the "
    "calibration file, the text corpus and the cached encoder weights. README.md (Demonstration) lists the "
    "steps: build-corpus, build-gallery and calibrate for the slice. Nothing is served in their absence."
)


def register(commands: Any, settings: Settings) -> None:
    def add(name: str, help_text: str, handler: Any) -> argparse.ArgumentParser:
        parser: argparse.ArgumentParser = commands.add_parser(name, help=help_text)
        parser.add_argument(
            "--spec", type=Path, default=settings.slice_spec_path, help="slice specification JSON"
        )
        parser.set_defaults(handler=handler)
        return parser

    collect = add(
        "collect-slice", "list Commons categories, classify licenses, download admissible files", cmd_collect
    )
    collect.add_argument(
        "--append",
        action="store_true",
        help="top up an existing manifest to the spec targets (never re-fetches)",
    )
    add("contact-sheets", "write review contact sheets for unreviewed admitted records", cmd_contact_sheets)
    review = add("apply-review", "apply label review decisions to the manifest", cmd_apply_review)
    review.add_argument(
        "--review", type=Path, default=None, help="review JSON (default: <manifest dir>/review.json)"
    )
    splits = add(
        "assign-splits", "deduplicate and assign source-grouped splits, then validate", cmd_assign_splits
    )
    splits.add_argument(
        "--gate-b", action="store_true", help="use the Gate B minimums (protocol §4 rule 3, §6) instead of M4"
    )
    splits.add_argument(
        "--freeze-from",
        type=Path,
        default=None,
        help="previous dataset version's manifest: its groups keep their splits (protocol §4 rule 7)",
    )
    splits.add_argument(
        "--holdout",
        action="store_true",
        help="route a share of newly placed groups into the reserved holdout",
    )
    add(
        "normalize-urls",
        "rewrite manifest URL fields as RFC 3986 URIs (no other field changes), then validate",
        cmd_normalize_urls,
    )
    add("build-gallery", "embed gallery images and write the index", cmd_build_gallery)
    corpus = add(
        "build-corpus", "fetch and chunk the slice text corpus from its source catalogue", cmd_build_corpus
    )
    corpus.add_argument(
        "--sources", type=Path, default=settings.corpus_sources_path, help="source catalogue JSON"
    )
    calibrate_cmd = add("calibrate", "fit abstention thresholds on the calib split", cmd_calibrate)
    calibrate_cmd.add_argument(
        "--recognizer",
        default="nearest_neighbour",
        help="recognizer name (default: the Milestone 4 baseline)",
    )
    calibrate_cmd.add_argument(
        "--rule",
        default=ScoreRule.SIMILARITY_AND_MARGIN.value,
        choices=[rule.value for rule in ScoreRule],
        help="unknown-detection score rule (default: the Milestone 4 two-threshold rule)",
    )
    calibrate_cmd.add_argument("--frr-target", type=float, default=0.05, help="known false-rejection target")
    evaluate = add("evaluate-slice", "slice numbers on a development split", cmd_evaluate)
    evaluate.add_argument(
        "--split",
        choices=(Split.VAL.value, Split.CALIB.value),
        default=Split.VAL.value,
        help="development split to score; the frozen test split is scored only by gate3-evaluate (D-033)",
    )
    evaluate.add_argument("--out", type=Path, default=None, help="write the evaluation JSON here")
    ask = add("ask", "identify a landmark in an image and answer with citations", cmd_ask)
    ask.add_argument("image", type=Path, help="image file")
    ask.add_argument("--question", default=None, help="optional question about the landmark")
    ask.add_argument("--json", action="store_true", help="print the full result as JSON")
    serve = add("serve", "run the v1 HTTP API and the demonstration page", cmd_serve)
    serve.add_argument("--host", default="127.0.0.1", help="a loopback address (the default 127.0.0.1)")
    serve.add_argument("--port", type=int, default=8000)


def _context(args: argparse.Namespace, settings: Settings) -> tuple[Any, Any, Any]:
    spec = load_slice_spec(args.spec)
    return spec, slice_paths(settings, spec), load_registry(settings.registry_path)


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def cmd_collect(args: argparse.Namespace, settings: Settings) -> int:
    spec, paths, registry = _context(args, settings)
    existing: list[dict[str, Any]] = []
    if paths.manifest.exists():
        if not args.append:
            print(
                f"error: {paths.manifest} exists; use --append to top up to the spec targets", file=sys.stderr
            )
            return EXIT_USAGE
        existing = read_manifest_records(paths.manifest)
    records, stats = collect_slice(
        spec,
        registry,
        CommonsClient(settings.commons_user_agent),
        make_decoder(settings),
        make_store(settings),
        LicenseTable(),
        allowed_mimes=settings.allowed_mime_types,
        labeler="collector:auto",
        today=_today(),
        existing=existing,
        log=print,
    )
    digest = write_manifest(paths.manifest, [*existing, *records])
    print(
        f"listed {stats.listed}; admitted {sum(stats.admitted.values())}; excluded {dict(stats.excluded)}; "
        f"download failures {stats.download_failures}; manifest sha256 {digest[:16]}"
    )
    return EXIT_OK


def cmd_contact_sheets(args: argparse.Namespace, settings: Settings) -> int:
    _spec, paths, _registry = _context(args, settings)
    records = read_manifest_records(paths.manifest)
    pending = [
        record
        for record in records
        if record.get("record_stage") == RecordStage.ADMITTED.value
        and record.get("review_status") != "reviewed"
    ]
    out_dir = paths.artifacts_dir / "contact_sheets"
    sheets = write_contact_sheets(pending, make_store(settings), out_dir)
    print(f"{len(pending)} unreviewed records on {len(sheets)} sheets in {out_dir}")
    return EXIT_OK


def cmd_apply_review(args: argparse.Namespace, settings: Settings) -> int:
    _spec, paths, _registry = _context(args, settings)
    review_path = args.review or paths.review
    labeler, decisions = parse_review(json.loads(review_path.read_text(encoding="utf-8")))
    records, stats = apply_review(read_manifest_records(paths.manifest), decisions, labeler, _today())
    write_manifest(paths.manifest, records)
    print(
        f"kept {stats.kept}; excluded {dict(stats.excluded)}; already excluded {stats.already_excluded}; "
        f"unknown ids {len(stats.unknown_image_ids)}; still unreviewed {stats.still_unreviewed}"
    )
    return EXIT_OK if not stats.unknown_image_ids else EXIT_FAILED


def cmd_normalize_urls(args: argparse.Namespace, settings: Settings) -> int:
    _spec, paths, registry = _context(args, settings)
    records, report = normalize_manifest_urls(read_manifest_records(paths.manifest))
    digest = write_manifest(paths.manifest, records)
    print(json.dumps({**report.to_dict(), "manifest_sha256": digest}, indent=1))
    validation = validate_manifest(
        read_manifest_lines(paths.manifest), registry, JsonSchemaChecker(settings.manifest_schema_path)
    )
    for issue in validation.issues:
        print(issue.render())
    print(
        f"manifest validation: {'OK' if validation.ok else 'FAILED'} ({validation.records_checked} records)"
    )
    return EXIT_OK if validation.ok else EXIT_FAILED


def cmd_assign_splits(args: argparse.Namespace, settings: Settings) -> int:
    spec, paths, registry = _context(args, settings)
    frozen, frozen_images = (
        frozen_assignment(read_manifest_records(args.freeze_from)) if args.freeze_from else ({}, set())
    )
    records, report = assign_splits(
        read_manifest_records(paths.manifest),
        spec,
        min_groups=GATE_B_MIN_GROUPS if args.gate_b else DEFAULT_MIN_GROUPS,
        minimum_images=GATE_B_MINIMUM_IMAGES if args.gate_b else M4_MINIMUM_IMAGES,
        frozen=frozen,
        frozen_images=frozen_images,
        holdout=args.holdout,
    )
    write_manifest(paths.manifest, records)
    (paths.manifest_dir / "split_report.json").write_text(
        json.dumps(report.to_dict(), indent=1), encoding="utf-8"
    )
    print(json.dumps(report.to_dict(), indent=1))
    validation = validate_manifest(
        read_manifest_lines(paths.manifest), registry, JsonSchemaChecker(settings.manifest_schema_path)
    )
    for issue in validation.issues:
        print(issue.render())
    print(
        f"manifest validation: {'OK' if validation.ok else 'FAILED'} ({validation.records_checked} records)"
    )
    return EXIT_OK if validation.ok else EXIT_FAILED


def cmd_build_gallery(args: argparse.Namespace, settings: Settings) -> int:
    from eye_of_ra.adapters.timm_encoder import TimmEncoder  # noqa: PLC0415 - torch import deferred to use

    _spec, paths, _registry = _context(args, settings)
    encoder = TimmEncoder(
        settings.encoder_model, settings.encoder_image_size, revision=settings.encoder_revision
    )
    build = build_gallery(read_manifest_records(paths.manifest), make_store(settings), encoder)
    if not build.vectors:
        print("error: no gallery images found (run assign-splits after review)", file=sys.stderr)
        return EXIT_FAILED
    import numpy as np  # noqa: PLC0415 - keep numpy out of module import for CLI startup time

    index = NumpyGalleryIndex(
        np.asarray(build.vectors, dtype=np.float32), build.image_ids, build.landmark_ids, build.model_id
    )
    index.save(paths.gallery_dir)
    asset = encoder.asset()
    meta = {
        "model_id": build.model_id,
        "weights": {"repo_id": asset.repo_id, "filename": asset.filename, "sha256": asset.sha256},
        "per_landmark": dict(build.per_landmark),
        "missing_files": build.missing_files,
        "count": index.size,
        "dimension": index.dimension,
    }
    (paths.gallery_dir / "gallery_build.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print(json.dumps(meta, indent=1))
    return EXIT_OK


def cmd_build_corpus(args: argparse.Namespace, settings: Settings) -> int:
    spec, paths, registry = _context(args, settings)
    try:
        catalogue = load_source_catalogue(args.sources)
    except CorpusError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    sources = sources_for_slice(spec, catalogue)
    build = build_corpus(
        spec.slice_id,
        sources,
        CatalogueFetcher(settings.commons_user_agent),
        AliasTable.from_registry(registry),
    )
    write_corpus(paths.corpus_dir, build.chunks, corpus_metadata(build), build.aliases)
    for status in build.statuses:
        detail = (
            f"rev {status.revision_id}: {status.chunks} chunks" if status.status == "ok" else status.error
        )
        print(f"[{status.status}] {status.source.key} ({status.source.scope.value}) {detail}")
    print(
        f"{len(build.chunks)} chunks ({len(build.duplicates)} duplicates removed, {len(build.conflicts)} "
        f"conflicts recorded, {len(build.aliases.aliases)} aliases) written to {paths.corpus_dir}"
    )
    return EXIT_OK if not build.unavailable else EXIT_FAILED


def cmd_calibrate(args: argparse.Namespace, settings: Settings) -> int:
    from eye_of_ra.adapters.timm_encoder import TimmEncoder  # noqa: PLC0415 - torch import deferred to use

    spec, paths, registry = _context(args, settings)
    sites = {landmark.id: landmark.site_id for landmark in registry.landmarks}
    index = NumpyGalleryIndex.load(paths.gallery_dir)
    digest_file = paths.manifest_dir / "MANIFEST_SHA256"
    policy, report = calibrate_policy(
        read_manifest_records(paths.manifest),
        make_store(settings),
        TimmEncoder(settings.encoder_model, settings.encoder_image_size, revision=settings.encoder_revision),
        dict(zip(index.image_ids, index.vectors, strict=True)),
        make_recognizer(args.recognizer),
        ScoreRule(args.rule),
        spec.landmark_ids,
        sites,
        frr_target=args.frr_target,
        dataset={
            "slice_id": spec.slice_id,
            "dataset_version": spec.dataset_version,
            "split_version": spec.split_version,
            "manifest_sha256": digest_file.read_text(encoding="utf-8").split()[0]
            if digest_file.exists()
            else None,
        },
    )
    paths.calibration.write_text(json.dumps(report, indent=1), encoding="utf-8")
    calib = report["calib"]
    print(
        f"recognizer {report['recognizer']} rule {report['rule']} threshold {policy.threshold:.4f} "
        f"min_margin {policy.min_margin:.4f}; calib known FRR {calib['false_rejection_rate']}; "
        f"near FAR {calib['near_ood']['false_acceptance_rate']}; "
        f"far FAR {calib['far_ood']['false_acceptance_rate']}"
    )
    print(f"written {paths.calibration}")
    return EXIT_OK


def cmd_evaluate(args: argparse.Namespace, settings: Settings) -> int:
    from eye_of_ra.adapters.timm_encoder import TimmEncoder  # noqa: PLC0415 - torch import deferred to use

    spec, paths, registry = _context(args, settings)
    loaded = load_policy(paths.calibration)
    index = NumpyGalleryIndex.load(paths.gallery_dir)
    encoder = TimmEncoder(
        settings.encoder_model, settings.encoder_image_size, revision=settings.encoder_revision
    )
    records = read_manifest_records(paths.manifest)
    if loaded.recognizer_name is None:
        assert isinstance(loaded.policy, AbstentionPolicy)  # noqa: S101 - legacy format guarantees this
        report = evaluate_slice(
            records, make_store(settings), encoder, index, loaded.policy, registry, Split(args.split)
        )
    else:
        assert isinstance(loaded.policy, RecognitionPolicy)  # noqa: S101 - format version 2 guarantees this
        report = evaluate_policy(
            records,
            make_store(settings),
            encoder,
            dict(zip(index.image_ids, index.vectors, strict=True)),
            fitted_recognizer(loaded.recognizer_name, index),
            loaded.policy,
            registry,
            spec.landmark_ids,
            Split(args.split),
            calibration=loaded.metadata,
        )
    out = args.out or (paths.artifacts_dir / f"slice_eval_{args.split}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))
    return EXIT_OK


def cmd_ask(args: argparse.Namespace, settings: Settings) -> int:
    try:
        pipeline = build_pipeline(settings)
    except PipelineUnavailableError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    try:
        decoded, _mime = make_upload_decoder(settings).decode(args.image.read_bytes())
    except (OSError, ImageInputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    result = pipeline.answer(decoded, args.question)
    if args.json:
        print(json.dumps(_result_dict(result), indent=1, ensure_ascii=False))
        return EXIT_OK
    decision = result.decision
    if hasattr(decision, "reason"):
        print(f"decision: unknown ({decision.reason.value})")
    else:
        print(f"decision: identified {decision.top.landmark_id} (confidence {decision.confidence:.2f})")
    for hypothesis in decision.hypotheses[:3]:
        print(f"  {hypothesis.landmark_id}: score {hypothesis.score:.3f}")
    print(f"visual evidence: {[item.image_id for item in result.pack.visual]}")
    print(f"text evidence: {[item.chunk_id for item in result.pack.text]}")
    print(f"coverage flags: {sorted(result.pack.coverage_flags)}")
    if result.pack.site_hint is not None:
        print(
            f"site hint: {result.pack.site_hint.site_id} "
            f"{[c.landmark_id for c in result.pack.site_hint.candidates]}"
        )
    print(f"answer status: {result.answer.status.value}")
    print("answer:" if not result.answer.abstained else f"abstained: {result.answer.abstain_reason}")
    if not result.answer.abstained:
        print(result.answer.text)
        for citation in result.answer.citations:
            print(f"  [{citation.label}] -> {citation.evidence_id}")
        for notice in result.answer.notices:
            print(f"  notice {notice.code}: {notice.text}")
        for verdict in result.claim_verdicts:
            print(f"  claim {verdict.index} {verdict.outcome.value}: {verdict.reason}")
    for issue in result.verification:
        print(f"  withheld: {issue.render()}")
    return EXIT_OK


def cmd_serve(args: argparse.Namespace, settings: Settings) -> int:
    import uvicorn  # noqa: PLC0415 - server import deferred to use

    from eye_of_ra.application.multilingual import interpreter_for  # noqa: PLC0415
    from eye_of_ra.interfaces.api import (  # noqa: PLC0415
        UnsupportedConfigurationError,
        check_settings,
        create_app,
    )
    from eye_of_ra.interfaces.composition import cached_pipeline, load_question_lexicon  # noqa: PLC0415
    from eye_of_ra.interfaces.http_protocol import HeaderDeadlineH11Protocol  # noqa: PLC0415
    from eye_of_ra.interfaces.service_logging import (  # noqa: PLC0415
        capture_warnings,
        redact_paths,
        service_log_config,
    )

    if args.host not in LOOPBACK_HOSTS:
        print(REMOTE_REFUSED, file=sys.stderr)
        return EXIT_USAGE
    try:
        check_settings(settings)
    except UnsupportedConfigurationError as exc:
        print(f"The settings cannot be served: {exc}", file=sys.stderr)
        return EXIT_USAGE
    # The same configuration the web server applies, already while the pipeline loads.
    log_config = service_log_config(settings.log_level)
    logging.config.dictConfig(log_config)
    capture_warnings()

    # Load the model, the gallery and the corpus before listening: a server that cannot recognise anything
    # must not start as if it could, and the first request must not wait for the model.
    try:
        pipeline = cached_pipeline(settings)
        lexicon = load_question_lexicon(settings)
        interpreter_for(pipeline, lexicon)  # fails closed on names the registry does not hold
        shown_host = f"[{args.host}]" if ":" in args.host else args.host
        # production answers the one public host name its TLS proxy forwards, besides the loopback names; the
        # service itself still listens on the loopback interface only (tourism product T7, D-038)
        public = (
            {settings.public_host} if settings.environment == "production" and settings.public_host else set()
        )
        app = create_app(
            lambda: pipeline,
            settings,
            allowed_hosts=LOOPBACK_HOSTS | public,
            lexicon=lexicon,
            guest_origin=f"http://{shown_host}:{args.port}",
        )
    except Exception as exc:
        # Nothing can be served: reported in a sentence, not a traceback. No client exists yet, so the message
        # is the operator's (a missing file, a malformed policy), with local paths shortened.
        reason = redact_paths(str(exc))
        print(f"The recognition pipeline cannot be started ({type(exc).__name__}): {reason}", file=sys.stderr)
        print(SERVE_SETUP_HELP, file=sys.stderr)
        return EXIT_FAILED
    shown = f"[{args.host}]" if ":" in args.host else args.host
    # the profile, without a value that could be a secret or a path (tourism product T7)
    logging.getLogger("eye_of_ra.service").info(
        "service starting: environment %s, portal %s, guest guides %s, public host %s",
        settings.environment,
        settings.portal_identity,
        "on" if settings.portal_identity != "off" else "off",
        "set" if settings.public_host else "none",
    )
    print(
        f"Eye of Ra demonstration: http://{shown}:{args.port}/ "
        f"({len(pipeline.catalogue)} landmarks; API under /v1, contract at /v1/openapi.json)",
        flush=True,
    )
    # No access log: it would record client addresses. The application logs what an operator needs (why
    # a pipeline is unavailable, where an unhandled error happened) and nothing a client sent.
    # ws='none': no WebSocket handling, so a WebSocket library installed later cannot log handshakes.
    # limit_concurrency bounds the connections (and their tasks) the server holds; the admission of uploads
    # bounds what they may cost inside the application.
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level=settings.log_level.lower(),
        access_log=False,
        log_config=log_config,
        ws="none",
        http=HeaderDeadlineH11Protocol,
        limit_concurrency=MAX_CONNECTIONS,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
    )
    return EXIT_OK


def _result_dict(result: Any) -> dict[str, Any]:
    decision = result.decision
    verdicts = result.claim_verdicts
    return {
        "decision": {
            "status": "unknown" if hasattr(decision, "reason") else "identified",
            "reason": decision.reason.value if hasattr(decision, "reason") else None,
            "hypotheses": [
                {
                    "landmark_id": h.landmark_id,
                    "site_id": h.site_id,
                    "score": h.score,
                    "confidence": h.confidence,
                }
                for h in decision.hypotheses
            ],
        },
        "visual_evidence": [
            {
                "image_id": i.image_id,
                "similarity": i.similarity,
                "source_url": i.source_url,
                "license": i.license,
                "source_group_id": i.source_group_id or None,
                "rank": i.rank,
            }
            for i in result.pack.visual
        ],
        "text_evidence": [
            {
                "chunk_id": t.chunk_id,
                "source_url": t.source_url,
                "license": t.license,
                "score": t.score,
                "support": t.support,
                "related_landmark_ids": list(t.related_landmark_ids),
            }
            for t in result.pack.text
        ],
        "coverage_flags": sorted(result.pack.coverage_flags),
        "site_hint": (
            {
                "site_id": result.pack.site_hint.site_id,
                "candidate_landmark_ids": [c.landmark_id for c in result.pack.site_hint.candidates],
            }
            if result.pack.site_hint is not None
            else None
        ),
        "answer": {
            "text": result.answer.text,
            "text_with_notices": result.answer.full_text,
            "citations": [{"label": c.label, "evidence_id": c.evidence_id} for c in result.answer.citations],
            "abstained": result.answer.abstained,
            "abstain_reason": result.answer.abstain_reason,
            "status": result.answer.status.value,
            "question_intent": result.answer.question_intent,
            "notices": [{"code": n.code, "text": n.text} for n in result.answer.notices],
            "claims": [
                {
                    "kind": claim.kind.value,
                    "labels": list(claim.labels),
                    "quote": claim.quote,
                    "time_sensitive": claim.time_sensitive,
                    "as_of": claim.as_of,
                    "disputed": claim.disputed,
                    "scope": claim.scope,
                    "source_doc_ids": list(claim.source_doc_ids),
                    "source_class": claim.source_class,
                    "corroborated_by": list(claim.corroborated_by),
                    "contradicted_by": list(claim.contradicted_by),
                    "verification": verdicts[index].as_dict() if index < len(verdicts) else None,
                }
                for index, claim in enumerate(result.answer.claims)
            ],
            "verification_issues": [issue.code for issue in result.verification],
        },
    }
