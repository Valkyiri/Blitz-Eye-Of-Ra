# Blitz: Eye of Ra — Architecture

**Status:** Milestone 1 — review corrections applied; every technology choice is provisional until benchmarked · **Updated:** 2026-11-09
Requirements, acceptance criteria, risks, and the milestone plan live in [PROJECT_SPEC.md](PROJECT_SPEC.md); rationale and open decisions in [DECISIONS.md](DECISIONS.md). Nothing described here exists as code yet.

## 1. Architectural style

A modular monolith with one dependency rule, in the spirit of Clean Architecture without ceremony:

```
interfaces ──► application ──► domain ◄── adapters
                   ▲
               evaluation
```

| Layer | Contains | May import |
|---|---|---|
| `domain` | Entities, value objects, typed ports (`Protocol`s), domain errors | Standard library only |
| `application` | Use cases that orchestrate ports; pipeline policy (ordering, abstention, fallback) | `domain` |
| `adapters` | Port implementations: encoders, indexes, corpus loaders, generators, verifiers, storage | `domain`, third-party libraries |
| `interfaces` | HTTP API, CLI, and the composition root (the only place adapters are instantiated) | `application`; `adapters` for wiring only |
| `evaluation` | Metrics, benchmark runners, report writers | `application`, `domain` |

Enforced by an import-boundary linter in CI from Milestone 3. One process, one deployable, explicit seams. Microservices are deferred until a measured need appears (D-001). Ports exist only where a second implementation or a test double is needed; a port with one implementation and no test seam is removed rather than kept for later (D-016).

## 2. Proposed package layout (provisional)

```
eye_of_ra/
  domain/
    landmarks.py       Landmark, LandmarkRegistry, taxonomy
    queries.py         ImageQuery, Question
    recognition.py     Hypothesis, RecognitionDecision
    evidence.py        VisualEvidence, TextEvidence, EvidencePack, Citation
    answers.py         GroundedAnswer
    ports.py           ImageEncoder, VectorIndex, TextRetriever, AbstentionPolicy,
                       Generator, CitationVerifier, ArtifactStore
                       (Reranker, LocalFeatureMatcher only once an ablation justifies an adapter)
  application/
    identify_landmark.py
    retrieve_evidence.py
    answer_question.py   full pipeline
    build_indexes.py
    evaluate.py
  adapters/
    vision/        encoders, local features, preprocessing, EXIF handling
    index/         vector index; sparse index only if an M6 ablation justifies it
    knowledge/     corpus loaders, chunkers, normalizers (Arabic hooks)
    generation/    VLM/LLM clients, prompt templates, structured output, template fallback
    verification/  citation and attribution verifier
    storage/       artifact store, manifests, checksums
  interfaces/
    api/           HTTP app, schemas, auth, rate limiting, composition root
    cli/           indexing, evaluation, manifest validation
    demo/          single-page demonstration UI calling the v1 API (M10, demo only; built as
                   interfaces/static/ and interfaces/web_ui.py, see §7)
  evaluation/
    metrics/       classification, OOD, retrieval, attribution
    runners/       benchmark orchestration, report writer
configs/           runtime and experiment configs (versioned)
data/manifests/    CSV/JSONL manifests only; binaries live outside git (D-008)
reports/           milestone gate artifacts
tests/             unit, integration, architecture-boundary tests
```

## 3. Runtime pipeline

| Step | Stage | Behaviour |
|---|---|---|
| 1 | Ingress | Validate content type by sniffing, size, dimensions, decompression-bomb limit; decode; strip EXIF; read GPS prior only if enabled (D-Q6); normalize. |
| 2 | Encode | Global embedding. Local features only if Milestone 5 error analysis justifies geometric re-ranking. |
| 3 | Recognize | kNN over the gallery index → per-identity aggregated scores; prototype classifier; abstention policy → `identified(landmark, confidence)` or `unknown(reason)`. |
| 4 | Visual evidence | Top-k reference images for the leading hypotheses, with provenance (source, license, view type) and similarity. |
| 5 | Text evidence | Query = user question or "overview", expanded with landmark name and aliases; retrieval filtered by landmark id(s). Baseline is dense retrieval; sparse/hybrid and reranking enter only if Milestone 6 ablations justify them. |
| 6 | Fusion | Typed `EvidencePack`: decision, confidence, visual evidence, text evidence, coverage flags (e.g., `no_passage_for_question`). |
| 7 | Generate | Grounded draft with inline citation markers and structured output; citation presence and validity enforced by schema; an automatic claim-support filter (fallible, §5.6) drops unsupported sentences; abstain if nothing survives; template fallback when the generator is unavailable (NFR-4). |
| 8 | Respond | Request id, component versions, timings. No user-supplied bytes are persisted (NFR-5). |

Recognition-only requests stop after step 4. Retrieval use cases (steps 4–5) take a landmark id as input, so evaluation can run them with gold ids (oracle mode) independently of the recognizer (FR-10, AC-6, AC-7).

Milestone 4 builds this pipeline end to end for 3–5 identities with the simplest adapter per port: frozen encoder plus nearest neighbour, dense text retrieval, one generator or the template. Its report is the baseline every later component must beat (D-016).

## 4. Core types and ports (sketch)

```
Region(id, name_en, name_ar)                                  # grouping and reporting only
Site(id, name_en, name_ar, region_id)                         # physical complex
Landmark(id, name_en, name_ar, aliases: {lang: [str]}, site_id, coordinates?, era, kind)
ImageQuery(request_id, pixels [memory only], width, height, gps_prior?)
Hypothesis(landmark_id, score, confidence)
RecognitionDecision = Identified(hypotheses, top, confidence, level: monument | site) | Unknown(reason, hypotheses)
VisualEvidence(ref_image_id, landmark_id, similarity, view_type, source_url, license, thumbnail_ref)
TextEvidence(chunk_id, doc_id, landmark_id, text, span, source_url, license, lang, score)
EvidencePack(decision, visual: [VisualEvidence], text: [TextEvidence], coverage_flags)
Citation(evidence_id, sentence_index)
GroundedAnswer(text, lang, citations, abstained, abstain_reason?, dropped_claims, versions, timings)

ImageEncoder.embed(images) -> vectors
VectorIndex.add / search(vector, k, filter) / save / load
TextRetriever.search(query, landmark_ids, k) -> hits   # dense baseline; hybrid behind the same port only if justified
AbstentionPolicy.decide(scores) -> RecognitionDecision
# optional, introduced only with a justified adapter (D-016):
#   Reranker.rerank(query, passages) -> ordered passages
#   LocalFeatureMatcher.verify(query, candidate) -> inliers
Generator.generate(image?, evidence_pack, question?, lang) -> draft
CitationVerifier.verify(draft, evidence_pack) -> GroundedAnswer
ArtifactStore.get(uri) / put(uri, bytes)
```

## 5. Approach evaluation (provisional)

Each subsection names the milestone whose evidence confirms or replaces the choice.

### 5.1 Visual recognition

Retrieval-first is the working hypothesis, not a settled choice (D-003). The Milestone 4 slice uses option B in its simplest form; Milestone 5 benchmarks it against option A on the same splits.

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| A. Fine-tuned closed-set classifier (ConvNeXt / ViT) | Simple, fast, strong in-distribution | Closed set; weak on unknowns; retrain to add an identity; needs more labelled data | Comparison baseline |
| B. Frozen foundation encoder + gallery kNN / prototypes | Open-set friendly; add an identity by adding images; shares the index with visual retrieval; strong instance features | Threshold calibration; domain shift (night, interiors, crowds) | **Primary (D-003)** |
| C. Zero-shot image–text prompts | No training data | Weak fine-grained discrimination between similar temples | Diagnostic only |
| D. B + linear/prototype head + local-feature geometric re-ranking | Best fine-grained separation in the landmark-retrieval literature | More moving parts; local-feature licensing (R-9) | Not in the baseline; considered only if Milestone 5 error analysis shows confusable-group errors that global features cannot separate |

Encoder candidates for the M5 benchmark: DINOv2, SigLIP / SigLIP 2, OpenAI CLIP / OpenCLIP. Same source-grouped splits, same metrics, CPU latency measured alongside accuracy. If option A wins on monument-level accuracy without worsening unknown handling, D-003 is superseded. Confirmed in M5.

### 5.2 Unknown detection and abstention

| Option | Notes | Verdict |
|---|---|---|
| Max-softmax / energy score on a classifier | Needs option A; known to be over-confident on near-OOD | Baseline |
| kNN distance to gallery + top-1/top-2 margin | Consistent with B; no extra training; interpretable reason codes | **Primary (D-006)** |
| Mahalanobis / relative Mahalanobis on features | Cheap add-on; assumes Gaussian class clusters | Ablation |
| Threshold selection on a calibration split (plain validation thresholds or conformal risk control) | Produces thresholds for a chosen false-acceptance target; limitations below | Threshold method |

Calibration-based risk control offers no unconditional guarantee. Any bound holds only in expectation, only under exchangeability between the calibration distractors and what the service meets in deployment, and only for the risk definition chosen; it says nothing about distractor types absent from calibration. Thresholds and calibrated confidences are therefore empirical results, validated on held-out distractors, never assumed.

Distractor sets are built and evaluated separately: **near-OOD** (other countries' temples, pyramids, and mosques; Egyptian monuments outside the set) and **far-OOD** (generic outdoor scenes, interiors, people, food, documents). Metrics per set: false-acceptance rate at a fixed in-distribution false-rejection rate, false-rejection rate, AUROC, risk–coverage curve; plus a reliability diagram and expected calibration error for confidence (AC-4, AC-5). Confirmed in M5.

### 5.3 Visual retrieval

Curated gallery per identity with view-type tags (exterior wide, facade, interior, detail, night). Expected size 5–20k vectors: exact search is sufficient; approximate indexes only if the gallery grows. Retrieval quality is measured on all in-distribution test images against ground-truth identity, independent of the recognizer's decision (AC-6). **Milestone 7 (D-029):** supporting evidence is a diverse, de-duplicated, provenance-validated subset of the hits (at most two per photographer, cosine ≥ 0.97 or hash distance ≤ 8 counts as the same photograph); on the `val` + `calib` development images visual Recall@5 is 121/121; on the test split Milestone 9 measured 91/91 (not established at the level of 26 photographers). Geometric verification is not in the baseline; it is added only if Milestone 5 error analysis shows confusable-group errors that global features cannot separate, using permissively licensed local features (DISK, ALIKED, SIFT) and a matcher; non-commercial models are excluded (R-9). Index candidates behind the `VectorIndex` port: FAISS, hnswlib, LanceDB, or plain exact search; chosen in M3 on simplicity, confirmed in M7.

### 5.4 Text retrieval

- Corpus: per-landmark documents from licensed sources (Wikipedia and Wikivoyage under the reciprocal CC BY-SA, with attribution and share-alike review; public-domain Egyptology texts; official descriptions where license permits). Provenance, license class, and obligations per document (D-008). The template fallback renders facts only from this reviewed corpus and the registry.
- Chunking: structure-aware, roughly 200–400 tokens, tagged with landmark id, section, and `lang`.
- Retrieval baseline: dense retrieval with a multilingual embedder (bge-m3 or multilingual-e5 candidates), filtered by landmark id. Sparse BM25 and reciprocal-rank fusion are added only if an ablation on the gold QA set shows a gain; a cross-encoder reranker (bge-reranker-v2-m3 candidate) only if the result still misses AC-7.
- Evaluation: Recall@k with the oracle landmark id and with the predicted id, reported separately, so retrieval quality is not conflated with recognition errors (AC-7).
- Arabic readiness: multilingual embedder from the start; Arabic normalization (alef variants, hamza, taa marbuta, diacritics) implemented behind the normalizer interface and exercised by tests until an Arabic corpus exists.
- **Milestone 6 outcome (D-027, D-028):** the corpus is built from a per-landmark source catalogue (Wikipedia, Wikivoyage, Wikidata) with scopes that keep other monuments out, licenses read from the publishers' declarations, section-aware chunks with stable ids, de-duplication and conflict detection. The production retriever is lexical: reciprocal-rank fusion of normalised BM25 (scoped IDF, fallback alias expansion) and character n-gram TF-IDF, chosen by ablation against the Milestone 4 BM25 (oracle Recall@5 0.861 vs 0.797 on a 90-question development set). The dense baseline planned above was not run: it needs a model download and a new dependency, and the remaining misses that motivate it are recorded in D-Q22. Arabic normalisation exists behind the tokenizer and is exercised by tests and four Arabic questions.

### 5.5 Multimodal fusion

| Option | Verdict |
|---|---|
| (a) Late fusion: recognition constrains text retrieval; evidence pack carries both streams with ids | **Primary (D-004)** |
| (b) Joint image–text embedding retrieval (image query → passages) | Diagnostic only; long passages embed poorly in image–text spaces |
| (c) VLM caption of the query image → query expansion | Supplementary when recognition confidence is low; also yields explainable abstention reasons |

Fusion produces a typed `EvidencePack`, never a free-form concatenation. Fusion must earn its place: AC-14 compares the full multimodal pipeline against recognition plus text-only retrieval on claim support, correctness, and completeness; if fusion is worse on any or better on none, the simpler pipeline ships. **Milestone 7 (D-029):** fusion rules are typed and explainable (decision final; evidence restricted to the identified landmark; passages about other landmarks annotated and withheld; confidence, diversity, duplicate and site-level flags); the AC-14 ablation itself waits for Milestone 8's grounding metrics and Milestone 9.

### 5.6 Grounded generation

| Option | Pros | Cons | Verdict |
|---|---|---|---|
| Hosted vision-language model API (sees query image, reference images, passages) | Highest expected quality; genuine multimodal grounding | Per-query cost; user image leaves the host (D-Q3); vendor dependence | Candidate for the single M8 model adapter |
| Open-weights VLM run locally | Data stays on host; no per-query fee | GPU needed; license per variant; quality gap to be measured | Candidate if D-Q3 rules out hosted use |
| Text-only LLM over the evidence pack | Cheap; image never leaves host | Not multimodal at generation time | Candidate if AC-14 shows the image adds nothing measurable |
| Deterministic template from registry facts and top passages | Always available; no generative step, so it cannot invent claims | Not conversational; only as correct as the validated registry and corpus it renders | Mandatory fallback (D-007) |

The MVP ships one model adapter plus the template (D-007); further adapters enter only on a measured cost, privacy, or quality need. **Milestone 8 (D-030):** no model adapter was added. The production answer is deterministic and extractive: rule-selected verbatim source statements as typed claims with notices, verified claim by claim against the evidence pack (`domain/answer_generation.py`, `domain/grounding.py`); the template stays selectable. The claim-support filter is therefore a rule check, and the human-audited acceptance of AC-10 to AC-12 is still outstanding. **Correction (D-031):** the verifier answers six separate questions per claim and never merges them: citation validity, verbatim integrity, entity and scope (`domain/statement_scope.py`: a figure stated for a site is not evidence for one monument), question relevance, temporal support (a day or period in a visitor question is a condition the evidence has to state) and factual support (`domain/corroboration.py`: corroborated by an independent publisher, single source, or disputed). Only documents of the pinned source catalogue are quotable. None of the six establishes truth: the corpus has no primary or official source, and a false statement that no retrieved source contradicts is not detected.

Prompting: evidence-only instructions; numbered evidence ids; citation required per sentence; JSON-schema output.

Grounding is evaluated as five distinct properties: **citation presence** (every factual sentence cites), **citation validity** (every citation resolves to an evidence id in the pack), **claim support** (the cited evidence entails the claim), **factual correctness** (the claim is true against gold answers), and **answer completeness** (the gold answer elements are covered). Presence and validity are enforced by schema at runtime (AC-8, AC-9). Claim support is filtered at runtime by an automatic verifier (natural-language-inference cross-encoder or LLM judge); that verifier is fallible, its agreement with human judgement is measured, and acceptance of AC-10..12 rests on human-audited samples, never on the verifier alone. Confirmed in M8 and M9.

### 5.7 Research validation (Milestone 9)

The Gate 3 evaluation is one application use case, `application/gate3_eval.py`, not a framework: a frozen
plan (`Gate3Plan`: recognition variants, pipeline variants, suites, seed, replicates, ablations, acceptance
rules) and five stages that reuse the earlier evaluation code (`benchmark`, `retrieval_eval`, `answer_eval`)
on one split: recognition, images, text retrieval, anchored questions, end to end. Stage code lives in
`gate3_recognition.py`, `gate3_answers.py` and `gate3_retrieval.py`; `gate3_taxonomy.py` assigns outcomes to
the fifteen categories of `domain/error_taxonomy.py`; `gate3_report.py` renders the report's tables and
`gate3_plots.py` its figures (SVG text, no plotting dependency) from the result file. Pipeline variants are
built by the existing composition root with overrides (`build_pipeline(..., visual_k=0)` is recognition
plus text-only retrieval); no component was added for an ablation (D-016).

Intervals follow the unit that varies: photographer groups for image metrics, groups and questions together
for image-question pairs (`domain.metrics.crossed_bootstrap_ratio`), questions for question-only metrics.

Access to evaluation data is a domain rule, `domain/split_access.py` (D-033): the holdout is refused by every
scoring path; the test split needs a grant that only `adapters/split_access_ledger.py` issues, once, against
a preregistration whose fingerprints equal the code and data on disk. The commands are in
`interfaces/cli_gate3.py`; the protocol is in reports/milestone_09_test_access_protocol.md.

## 6. Cross-cutting concerns

- **Evaluation and reproducibility** (NFR-8, D-011): source-grouped frozen splits in manifests with checksums; separate near- and far-OOD sets; versioned configs; seeds; each report bundles metrics JSON, markdown summary, config hash, manifest hash, and commit; bootstrap confidence intervals; human-audited grounding samples; experiment records as versioned report files, with a tracking server only if run volume justifies it (D-012).
- **Security and privacy** (NFR-5, NFR-6): pixel-count and byte limits on decode; content-type sniffing; EXIF stripping on ingress; no face processing; API-key auth and rate limiting; strict instruction/evidence separation in prompts; structured-output validation; safetensors-only weights with pinned revisions and checksums; dependency audit in CI; secrets only from the environment.
- **Observability** (NFR-7): structured JSON logs keyed by request id with stage timings, top-k scores, decision and reason, generator tokens and cost; metrics endpoint; optional OpenTelemetry tracing; configurable redaction of question text; image bytes never logged.
- **Configuration**: typed runtime settings plus versioned experiment configs; one composition root; environment overrides; no configuration read inside `domain` or `application`.
- **Internationalization** (NFR-12, D-010): `lang` on every text object; NFC normalization; registry holds Arabic names and aliases; generator receives a target-language parameter.

## 7. API contract (v1) and demonstration page

Built in Milestone 10 (D-036). The contract is the OpenAPI document the application generates (`contracts/openapi-v1.json`, contract version 1.0.0, 1.1.0 since Milestone 11, 1.2.0 since T2, 1.3.0 since T4, 1.4.0 since T5, 1.5.0 since T6 and 1.6.0 since T7, by additions only); `eye-of-ra openapi` writes it, `--check` and a test compare it with the application, and it is never edited by hand. Response schemas are typed models in `interfaces/api.py`, mapped from domain types; requests and responses that the application actually produces are validated against the committed schemas in the tests.

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/identify` | Image → decision (`identified` or `unknown` with a reason), hypotheses, visual evidence, versions, timings |
| POST | `/v1/ask` | Image + optional question → the same decision, text evidence and a grounded answer (sentences, citations, typed claims with six rule checks each, notices) |
| GET | `/v1/landmarks`, `/v1/landmarks/{id}` | The catalogue: identities with reference photographs in the gallery of the running service, described from the registry (`domain/catalogue.py`), with the quotable documents of the corpus and, since 1.3.0 (T4), the location one cited source records, with its provenance (`domain/locations.py`). Not the registry |
| GET | `/v1/evidence/images/{image_id}` | Reduced copy of a gallery photograph whose license and attribution passed validation; nothing else in the image store can be served |
| GET | `/v1/health`, `/v1/version`, `/v1/limits` | Liveness; model, index, dataset, policy and contract versions; upload and question limits |
| GET | `/v1/metrics` | Counters of the running service, for a loopback client only (Milestone 11) |
| GET | `/v1/openapi.json` | The contract |
| GET | `/`, `/static/{name}` | The demonstration page and its two assets (not part of the contract) |
| GET | `/static/locales/{name}` | The translation catalogs and localized landmark names of the page, from a fixed list (tourism product T1; not part of the contract) |
| GET, POST, PUT, PATCH, DELETE | `/v1/portal/...` | The partner portal (tourism product T5, D-044, Proposed): the caller and their organisations, an organisation's profile, members' roles, curated itineraries and branded links (drafts), its audit log, and the platform operator's organisation list, creation, enrolment and status; 20 operations, off (404) unless configured, a development token only |
| GET | `/portal`, `/static/portal.{css,js}`, `/static/locales/portal/{name}` | The partner page and its catalogs (not part of the contract) |
| GET, PUT | `/v1/portal/organisations/{tenant_id}/guides`, `…/links/{link_id}/guide`, `…/links/{link_id}/qr`, `…/analytics` | Guest guides of tourism product T6 (D-045, Proposed): each link's guide state, an administrator's approval for the loopback-only preview or withdrawal, the QR code of a guide in the preview, and the organisation's own figures of ended days, none below 10 |
| GET, POST | `/v1/guest/guides/{code}`, `/v1/guest/guides/{code}/events` | A guide's public view and an opt-in counting event (T6): no account; off (404) with the portal; 410 `guide_unavailable` for a guide not shown now |
| GET | `/guide`, `/static/guide.{css,js}`, `/static/locales/guide/{name}` | The guest guide page and its catalogs (not part of the contract) |
| GET | `/v1/ready` | Readiness for the operator on this machine (T7, contract 1.6.0): `ready`, or 503 `not_ready` naming the unavailable part; like `/v1/metrics`, refused in staging and production to a request addressed to the public host |

**Errors.** One shape for every error (`interfaces/api_errors.py`): `code` (the contract: `invalid_image`, `image_too_large`, `image_too_many_pixels`, `unsupported_image_type`, `invalid_question`, `invalid_request`, `malformed_request`, `request_too_large`, `landmark_not_found`, `evidence_image_not_found`, `not_found`, `method_not_allowed`, `pipeline_unavailable`, `internal_error`; since Milestone 11 also `overloaded`, `processing_timeout`, `request_timeout`, `unsupported_pixel_format`, `invalid_host`, `cross_site_request`), `detail` (one of the fixed sentences of the package: never a path, a trace, the wording of an exception or of the framework, or client input), `request_id` (also the `X-Request-ID` header) and `errors` (field problems of a 422). Status codes: 400, 403, 404, 405, 408, 413, 415, 422, 500, 503.

**Request path.** Plain ASGI middlewares wrap the application (three at Milestone 10, five since Milestone 11: see below). From the outside in, as built at Milestone 10: one gives the request its id and completes the response headers (content security policy, `nosniff`, no framing, no referrer, `no-store` unless a response sets its own caching); one is the last resort for an exception nothing handled: the client gets the fixed 500 with the same headers, the log gets the type, the request id and the innermost code locations, and the exception goes no further, even when sending the 500 fails, so the web server never logs its message; one refuses a body larger than the image limit plus 64 KiB, at once from `Content-Length` or as soon as the bytes received exceed it. A request with a second `image` or `question` part is refused, and no trailing-slash redirect is issued (its target would come from the `Host` header). The multipart parser keeps an upload in memory up to that limit, so no photograph is written to a temporary file. The image bytes go to `PillowDecoder`, which reads type and size from the header before anything is decoded (for WebP from the file's own header, because Pillow allocates the canvas on opening), runs only the decoders of the accepted types, turns any failure of a decoder into a refusal, names the kind of every refusal (too many bytes, too many pixels, unsupported type, undecodable, too much metadata), reads only the orientation tag of an EXIF block and, for uploads, refuses a PNG whose text and colour-profile chunks could expand past 8 MiB or a PNG or JPEG whose header would take Pillow more than 65,536 steps, and reduces an image above 3072 pixels before recognition (D-037), after which the encoder's transform resizes the shorter side to 224 pixels and takes the centre 224 × 224 (input, decoded and model sizes: reports/milestone_10_api_demo.md §14b); the file name and the declared content type are not consulted. Library warnings and multipart-parser messages that quote values from an upload are not printed, and `serve` writes no access log and handles no WebSocket. Decoding and the pipeline run in the worker thread pool behind one bound: a request holds one slot from decoding to the end of recognition (two at a time by default), keeps it until its thread has finished even when it is cancelled, and waits without holding a thread or a decoded image, so the event loop keeps serving the page and thumbnails during inference. Under `serve` every log line, Python warnings included, is one JSON object written by `interfaces/service_logging.py`, which also shortens local paths. **Milestone 11 (D-038).** Uploads are admitted by `interfaces/admission.py` before their body is read: at most two processed and four waiting, one more answered 503 `overloaded` with `Retry-After`; deadlines for the body (408), the wait (503) and each computation (503 `processing_timeout`); a request that ends before its thread keeps its slot until the thread ends, and the thread's exception is collected. The middlewares, from the outside in: request id, headers and one log line per request (`eye_of_ra.requests`: route as declared, status, code, decision, duration); under `serve` the host guard (400 `invalid_host`; 403 `cross_site_request` for an upload not marked same-origin); the last-resort 500; the admission; the body limit. `serve` listens on the loopback interface only, holds at most 256 connections, closes a connection that does not complete its request headers within 10 s (`interfaces/http_protocol.py`) and shuts down gracefully within 30 s; it starts only if the encoder's weights, loaded from the pinned Hugging Face commit (`encoder_revision`), and its model identifier match the gallery build (the checksum is of the local bytes; the upstream file is not verified, D-Q36). The image types come from one registry (`domain.images.SUPPORTED_IMAGE_TYPES`), checked by every command before it runs; the image and load limits are ceilings that settings may only lower. **Closeout.** `interfaces/metrics.py` keeps counters in memory for `GET /v1/metrics`, answered to a loopback client only: requests by declared route and status, errors by code, decode and recognition outcomes, durations of successful computations in fixed buckets, and the admission's current load. The request middleware feeds the route counters, and the upload routes feed the stage counters around decoding and recognition. A request refused before routing (overload, body limit, host guard) counts under the declared route its path names; any other unrouted path counts as `-`. The web server's own answers (503 beyond 256 connections, a 500 to a request still running when the graceful shutdown ends) come from uvicorn, carry none of the contract's headers and are not counted as such. Every key is a value of the service, so the counters are bounded by the code and hold nothing a client sent. None of this is authentication or a per-client limit: the loopback rule and the `Host` check admit every program of this machine, the admission bounds all clients together, and AC-18 is not met. Serving beyond this machine stays disabled until approved protection exists (D-Q34, D-Q7). The log is written synchronously to standard error, with no buffer and no queue, so standard error must be read (README: where the log goes). There is no container (BLOCKED, NOT VERIFIED; D-038).

**Questions in four languages (tourism product T2, D-041).** `POST /v1/ask` takes an optional `locale` (en, fr, es, ar) and returns an optional `question` object (contract 1.2.0, additions only). A French, Spanish or Arabic question is read by `domain/question_language.py` against a closed list of question types (`data/multilingual/question_lexicon.json`, read by `adapters/question_lexicon.py`, fail-closed at start-up); a question of exactly one type with every word understood is answered by the unchanged pipeline with that type's English question (`application/multilingual.py`), so evidence, statements and citations are those of English. Anything else is not answered and no passage is quoted. Without `locale` the service is unchanged. `eye-of-ra evaluate-multilingual` reports per language on development fixtures.

**The page on a phone (tourism product T3, D-042).** The same one-page interface (`index.html`, `app.css`, `app.js`, no framework, no build step) laid out phone first. Display logic stays in the page script; recognition, question reading, retrieval and grounding stay in the service, which T3 does not change (contract 1.2.0). The script adds a camera file input (`capture="environment"`; the page never calls a camera API and the service still denies it by policy), a request lifecycle with Cancel, Try again for transient failures and a 150-second stall timer, an offline note in a live region, focus that follows the request without being taken from where the visitor moved it, and a landmark profile built only from the service's catalogue and the cited answer. `tests/integration/test_page_mobile.py` runs these under Node.js; `tests/js/layout_probe.js` measures layout, touch targets and contrast in a browser.

**Discovery and itinerary (tourism product T4, D-043, Proposed).** No map: no provider is approved (D-Q43) and each location has one unchecked source. `domain/locations.py` (standard library and `domain/licensing.py`) reads a landmark's location from the corpus builder's own Wikidata coordinate sentence about the item of a Wikidata document the source catalogue cites for that landmark (scope `landmark` or `site`, admissible license) and gives none on a conflict, a value out of range, an uncited document or a coordinate sentence about another item; `SlicePipeline` passes it to the catalogue, and `GET /v1/landmarks` returns it as `location` (contract 1.3.0: values, scope, item, the builder's decimal format and the source's precision (unknown), source document and revision, title, publisher, address, license, retrieval date, number of independent sources, validation state). Nothing is geocoded and no data file is added. The page lists the catalogue's landmarks by region from north to south by recorded latitude, with search (names, aliases, site and region names, folded) and filters (region, kind); a shared name lists every match and says so. It fetches a landmark's sources from `GET /v1/landmarks/{id}` only when asked. The page reads the catalogue and a landmark's sources into typed entries, so a malformed field cannot stop it. The itinerary is an ordered list in the page's memory (at most 20 stops, each landmark once, clearing can be undone), labelled as a planned sequence that is not a route; no distance, route, travel time, hours or price is computed or shown. `tests/integration/test_page_discovery.py` runs the development cases under Node.js; `tests/integration/test_discovery_api.py` checks the locations of the committed corpus over HTTP.

**Partner portal (tourism product T5, D-044, Proposed; D-Q42 and D-Q34 OPEN).** Synthetic, offline development only. `domain/tenancy.py` holds the tenancy rules (immutable random identifiers, roles admin, editor and viewer, the permission matrix, input checks that refuse control, direction and invisible characters, the last-active-administrator rule); `domain/dev_tokens.py` the development token (HMAC-SHA256, exactly six claims, a session generation); `domain/portal_ports.py` the store port, apart from `domain/ports.py` so that nothing the answer layer imports reaches the portal (an import contract forbids it). `adapters/portal_store.py` is SQLite through the standard library and enforces tenancy itself: a grant is issued per transaction from the membership it finds and accepted only by identity, every statement is filtered by tenant, a link's itinerary is a composite foreign key, keys are immutable, organisations and users are never deleted, and the audit log is append-only and numbered per tenant (triggers). Before every transaction the store compares the file's schema with its own and closes the portal (503) if anything was dropped, changed or added; an operator account is never granted or listed as a member, whatever the file says (final security review). None of this protects against a process that writes the file's rows directly, since SQLite has no row-level security. The command line's operations live on `SqliteAdminTransaction`, which no route receives. `application/portal.py` runs each operation in one transaction (authorise, check, change, audit). `interfaces/portal_api.py` declares the routes and a gate (`PortalGateMiddleware`, inside the host guard and outside the body limits) that checks, before any body is read, that the portal is on, the token valid, the caller within its per-user limits and its account active; the route checks the token again. Under `serve`, the host guard also refuses a portal change whose `Origin` is another origin. In the page (`static/portal.js`), every request belongs to the sign-in it was made for, and an open organisation is a view: the organisation, this opening of it, and the sign-in. An answer about a view that is no longer the page's is dropped, and a new sign-in starts from an empty page (final security review). Only the platform operator enrols a user in an organisation; an operator account is never a member. `interfaces/cli_portal.py` initialises and seeds the store and mints tokens. Production would need PostgreSQL row-level security or an equivalent and a reviewed identity provider (D-044 item 12).

**Guest guides and figures (tourism product T6, D-045, Proposed; D-Q45 OPEN).** Synthetic, offline development only. `domain/guest_guides.py` holds the rules: a guide's random code (128 bits, lower-case base32), its states (draft, preview, changed, disabled, derived from the approval and the current versions), the loopback-only origin of a guide's address, events and origins, report periods of ended days, the 10-count threshold and the retention (a last kept day per figure). `adapters/portal_store.py` (schema version 2) adds `guides` and `guest_counts`, both keyed by `(tenant_id, link_id)` under the T5 link; tenant methods give an organisation its guides, an administrator's decision and its figures (counts of at least 10 only, after expired figures of every organisation are deleted); `SqliteGuestTransaction` is the only anonymous way in: it has no tenant method, reads a guide's public view by code and adds one to its figures, and returns no identifier. `adapters/qr_codes.py` encodes a guide's address with `segno` (byte mode, level M). `application/portal.py` runs the decisions (audited) and reports; `application/guest.py` checks an event, reads the guide in a read-only transaction, asks the per-minute limit and counts in a write transaction, and remembers event keys in memory so that a replay counts once; the per-minute limit is kept per guide and per organisation (an opaque key of the organisation made with a key of the process, never shared between organisations: final review F2), and the day of an event is read once its write lock is held (final review F4). While the application runs, a task of its lifespan deletes expired figures every hour (final review F3). `interfaces/guest_api.py` declares the two anonymous routes (a 1 KiB body limit and a 10-second body deadline; beyond the limit an event is dropped with the same 204). The guest page (`static/guide.js`) asks before counting and stores nothing; the partner page draws a guide's QR code on a canvas. Business content of a guide reaches neither the corpus nor the answer layer (the import contract names the T6 modules too). Real distribution would need public hosting (D-Q44), a publication policy, the D-Q45 legal review and reviewed notices (D-045 item 10).

**Deployment profiles and operations (tourism product T7, D-046, Proposed; D-Q7, D-Q34, D-Q37, D-Q42, D-Q44 OPEN).** Restricted engineering only: nothing is deployed. `domain/deployment.py` holds the profiles (`development`, `test`, `staging`, `production`) and their rules; `interfaces/composition.check_settings` applies them before every command and in `create_app`, so a strict profile (staging, production) never runs the development identity, its secret, debug logging or online model loading, and production needs one public DNS name. In production the service still listens on the loopback interface behind a TLS reverse proxy on the same host (`deploy/nginx`, a template): `create_app` accepts exactly the loopback names and that name, adds HSTS, and keeps `/v1/metrics` and `/v1/ready` from the proxy's forwarded requests (they come from loopback but carry the public name). `interfaces/cli_deploy.py` (`check-config`) states the profile in effect. `adapters/portal_maintenance.py` backs up the partner store with SQLite's online backup (verified, never overwriting, a manifest with its SHA-256), restores into a new file only after every check, and verifies a store (integrity, foreign keys, exact schema, audit numbering). The templates under `deploy/` (proxy, systemd unit, environment examples) are checked as text; [DEPLOYMENT.md](DEPLOYMENT.md) is the deployment contract and [THREAT_MODEL.md](THREAT_MODEL.md) the threat model (model-reviewed; human review PENDING).

**Page flow.** `interfaces/static/` holds one HTML document, one stylesheet and one script, served by `interfaces/web_ui.py` from a fixed list of names. No framework, no build step, no external resource.

**Languages (tourism product T1, D-040).** The page loads its words from `static/locales/{en,fr,es,ar}.json` before it calls the service: English is the source catalog and the fallback, Arabic is laid out right to left with logical CSS properties, and service or visitor text inside a translated sentence is isolated (`<bdi>`) or marked with its language and direction. The rules are in `domain/locales.py` (standard library), the fail-closed readers in `adapters/locale_files.py`; French and Spanish landmark names are a separate versioned file keyed by registry ids, so the registry and every model input stay unchanged. A change of language redraws from what the service returned and calls no `/v1` endpoint; the API contract is unchanged. Details: LOCALIZATION.md.

| Step | Browser | Service |
|---|---|---|
| Open | `GET /`, `/static/app.css`, `/static/app.js`; then `GET /v1/limits`, `/v1/version`, `/v1/landmarks` | Limits from settings; versions and catalogue from the loaded pipeline (503 `pipeline_unavailable` when there is none, which the page states) |
| Explore and plan (T4) | Search, filters and the itinerary work on the catalogue already loaded; `GET /v1/landmarks/{id}` only when the visitor asks for a landmark's sources | The catalogue entry with its quotable documents and its location |
| Choose | The file is checked on the device (type, size) and previewed from a local object URL | Nothing is sent |
| Identify | `POST /v1/identify` (multipart; the file name is not sent) | decode → encode → recognise → decision → visual evidence with provenance |
| Ask | `POST /v1/ask` with the same photograph and the question | the same, then text retrieval for the identified landmark, fusion, generation from quoted statements, claim verification, citation check |
| Show | Name or **Unknown**, score against the threshold, weak-match and coverage notes; sentences with citation labels, rule checks per statement, notices; evidence cards with attribution, license and source link; `GET /v1/evidence/images/{id}` for reduced copies | Thumbnails only for validated gallery photographs |

The page writes service text into the document as text only, makes links from http(s) addresses only and takes thumbnails from the evidence path of the same origin only; the content security policy allows no inline script or style and no other origin. The research notice and the statuses of D-035 are part of the page. `serve` loads the pipeline before it listens. Milestone 11 added the host policy, structured request logs, metrics and global admission bounds; authentication and per-client rate limits are not built (D-Q34). Indexing and evaluation stay CLI-only.

## 8. Provisional technology stack

Licenses below are from general knowledge and are **unverified**; each is confirmed and recorded with its license class when adopted (NFR-11). No item has been installed. Rows marked *if justified* are outside the baseline and enter only through an ablation (D-016).

| Component | Candidates | Expected license | Decided in |
|---|---|---|---|
| Language | Python 3.12+ (3.13 in use) | PSF | Decided M3 (D-002) |
| Packaging | uv with committed `uv.lock`; setuptools build backend | MIT | Decided M3 (D-021) |
| Typing and validation | pydantic v2 (adapters and config only); mypy strict | MIT | Decided M3 (D-021) |
| HTTP API | FastAPI + uvicorn | MIT / BSD | Decided M4 for the slice (`/v1/health`, `/v1/version`, `/v1/identify`, `/v1/ask`; D-023); hardened in M10 |
| CLI | argparse (standard library) | PSF | Decided M3 (D-021) |
| ML runtime | PyTorch (CPU build) | BSD-3 | Decided M4 (D-023) |
| Vision encoders | DINOv2; SigLIP / SigLIP 2; OpenAI CLIP / OpenCLIP | Apache-2.0; Apache-2.0; MIT | Slice pick M4: DINOv2 ViT-S/14 via timm, frozen, 224 px (D-023). M5 benchmark (D-025): DINOv2 S/14 at 224 and 448 px, S/14 with registers, B/14 and SigLIP B/16 compared on dataset 0.2.0; the 224 px S/14 nearest-neighbour baseline is retained and recalibrated |
| Local features, *if justified* | DISK; ALIKED; SIFT (OpenCV); LightGlue matcher | Apache-2.0; BSD-3; Apache-2.0; Apache-2.0 | M7 |
| Vector index | FAISS; hnswlib; LanceDB; plain NumPy exact search | MIT; Apache-2.0; Apache-2.0; BSD | Decided M4: NumPy exact cosine search (D-023); approximate indexes only if M5/M7 scale requires |
| Text embeddings | bge-m3; multilingual-e5; bge-small-en | MIT | Not adopted in M6 (no model dependency; lexical hybrid retained, D-028); revisited under D-Q22 with the lexical-gap evidence |
| Sparse retrieval | in-repo BM25 (M4 baseline) and the M6 variants: Unicode/Arabic-normalised BM25 with scoped IDF and fallback alias expansion, character n-gram TF-IDF, reciprocal-rank fusion (`adapters/retrievers.py`); bm25s or rank-bm25 *if justified* | — ; MIT | Decided M6: `hybrid` is the production retriever (D-028, Provisional) |
| Reranker, *if justified* | bge-reranker-v2-m3 | Apache-2.0 | Not run in M6; conditional on D-Q22 |
| Generator (one adapter) | Hosted VLM API; open-weights VLM (Qwen2.5-VL, InternVL class); template | Provider terms; per variant | Slice M4: deterministic template with `[V#]`/`[T#]` citations and a citation verifier (D-023); model adapter M8 (D-Q3) |
| Claim-support verifier | NLI cross-encoder (DeBERTa class) or LLM judge | MIT; provider terms | M8 |
| Configuration | pydantic-settings (runtime); YAML experiment configs from M4 | MIT | Decided M3 (D-021) |
| Experiment records | Versioned report files under `reports/`; tracking server (MLflow, local backend) *if justified* | — ; Apache-2.0 | M4; reviewed at M5 |
| Data versioning | Manifests + checksums; DVC *if justified* | — ; Apache-2.0 | M5 |
| Quality tooling | pytest + pytest-cov, ruff (incl. security rules), mypy, import-linter, pip-audit; pre-commit not adopted | MIT / BSD | Decided M3 (D-021) |
| CI | GitHub Actions, single Linux runner | — | Decided M3 (D-021) |
| Container | Docker | — | M11 |

## 9. Portability plan

- One container image; all wiring via environment and config files.
- Ports isolate what changes between environments: storage (local filesystem now, S3-compatible later), index (in-process now, server later), generator (hosted or local).
- No cloud-vendor SDK is imported by `domain` or `application`.
- Data and weights are referenced by manifests with checksums, so a new environment rebuilds every index from manifests.
- Milestone 12 performs a fresh-machine reproduction (AC-16) and ships a handover note mapping each port to the target infrastructure. The repository stays personally owned; company systems are never an implementation dependency.

**At Milestone 12 (D-039).** The fresh-machine reproduction ran from a GitHub clone, installed offline from the lock file, with the images of the development splits copied in and checked against the manifest. The gallery index was rebuilt byte for byte from them; the calibration was rebuilt with the same thresholds. The embedding cache cannot be rebuilt (it would read the test split and the holdout), and the Milestone 9 test-split report was not reproduced (AC-16, D-Q31). Two commands support the handover: `release-manifest` (`adapters/release_manifest.py`, `interfaces/cli_release.py`) records what a new machine needs and how each value is known; `model-provenance` (`adapters/model_provenance.py`) checks the cached weights of the pinned commit offline, and its `--online` option makes the one metadata request that would verify them upstream (D-Q36). The fingerprint checks name a difference of line endings only (CRLF against LF) instead of failing on it. The container is a reproduction environment for the checks and tests (`Dockerfile`: base images by digest only, the lock file unchanged, no port, non-root), authored and statically tested but not built (D-Q37); a serving container waits for D-Q34 and D-Q7. Operating the system: RUNBOOK.md; taking it over: HANDOVER.md. Rebuilding indexes "from manifests" holds for the gallery and the calibration only.
