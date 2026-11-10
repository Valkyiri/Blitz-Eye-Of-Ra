# Milestone 10: versioned HTTP API, OpenAPI contract and demonstration page

**Date:** 2026-11-10 · **State:** implemented, tested, independently reviewed and rechecked; closed out and committed on the owner's authorisation of 2026-11-10 (a commit cannot name its own hash: the hash and the CI result are recorded in IMPLEMENTATION_STATUS.md by the documentation commit that follows it). **Base commit:** `56456dc000d81c8191227db2a7c68db0fd988848` (`main` = `origin/main`). Everything below was produced from an uncommitted tree on top of it, identified by the source snapshot in §12.

> This is a research demonstration. Recognition is limited to supported landmarks, and unknown-landmark detection remains under validation.

**Research statuses, unchanged by this milestone:** Gate 3 NOT PASSED · AC-1 partly met · AC-4 not met · AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING · Gate B OPEN · Gate 2's independent evaluation OPEN. The milestone changes no threshold, no criterion and no evaluation file, and read neither the frozen test split nor the holdout (§11). It is engineering work under D-035 and claims no research or release acceptance.

## 1. What was built

A person can open one page in a browser, choose a photograph and get, from the real pipeline: the name of a supported landmark or **Unknown** with the reason; the score against the acceptance threshold with a weak-match and a coverage note; an answer to a question whose sentences carry their citations, with the rule checks made on each statement; the reference photographs and source passages behind it with attribution, license and source link; and a statement of what has not been validated. Nothing is simulated: the page calls the v1 API of the same origin, and the API runs the pipeline of Milestones 4 to 9 unchanged.

| Piece | Where |
|---|---|
| v1 API: four existing endpoints kept, four added, one error shape, three request guards | `src/eye_of_ra/interfaces/api.py`, `api_errors.py` |
| Landmark catalogue (gallery identities only) | `src/eye_of_ra/domain/catalogue.py`, `application/pipeline.py`, `interfaces/composition.py`, `domain/ports.py` |
| Decoder: refusal kinds, accepted decoders only, any decoder failure is a refusal, thumbnails | `src/eye_of_ra/adapters/image_store.py` |
| Committed contract and its command | `contracts/openapi-v1.json`, `src/eye_of_ra/interfaces/cli_api.py` (`eye-of-ra openapi`) |
| Demonstration page | `src/eye_of_ra/interfaces/static/` (`index.html`, `app.css`, `app.js`), `interfaces/web_ui.py` |
| `serve` loads the pipeline before listening | `src/eye_of_ra/interfaces/cli_slice.py` |
| Tests (153 new) | §8 |
| Decisions and documents | D-036, D-Q33 (DECISIONS.md); README.md (Demonstration); ARCHITECTURE.md §7; CLAUDE.md; IMPLEMENTATION_STATUS.md; `.github/workflows/ci.yml` (one step) |

## 2. Preflight

`git rev-parse --show-toplevel` → `E:/Blitz Eye Of Ra`; remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git`; branch `main`; `HEAD` = `origin/main` = `56456dc0…` after `git fetch`; working tree clean except the stray root file, which was not touched.

Reused as they were: `create_app` and its response models, `composition.cached_pipeline` and `build_pipeline`, `make_decoder` and `PillowDecoder`, the `serve` command, the upload limits in `Settings`, and the fifteen API tests of `tests/integration/test_api.py` and `test_api_contract.py`, which pass unmodified.

Found in the existing service and corrected, because the brief rules each of them out:

1. **Uploads above 1 MB were written to a temporary file** by the framework's multipart parser, although README.md had said “never written to disk” since Milestone 4. The parser's spool threshold is now raised to the request limit, and a test fails if an upload is spooled.
2. **The 503 response named local paths** (`missing slice artifacts: E:\…`). It is now a fixed sentence; the reason goes to the server log, once.
3. **Decoder messages carried library text** (an object address), **every installed Pillow decoder was tried** on untrusted bytes, and the decoder lowered Pillow's process-wide pixel limit. Messages are fixed, each refusal names its kind, only the JPEG, PNG and WebP decoders run, and the limit is enforced from the header without touching the library's.
4. **A JPEG with a Multi-Picture index was refused** as an unsupported type (since Milestone 4; found by the review). Many cameras and phones write such files; it is now a JPEG.

## 3. Decisions (DECISIONS.md)

| Item | Outcome |
|---|---|
| **D-036** (Provisional) | The contract is the generated OpenAPI document, version 1.0.0; catalogue, limits and evidence-thumbnail endpoints; one error shape with fixed sentences; uploads decided from bytes and kept in memory; the page is static and self-contained; `serve` preloads; the corrections of the independent review |
| D-Q13 HEIC | **Deferred.** Not accepted: a decoder is a new dependency whose codec licenses were not reviewed, and no download was authorised. HEIC and AVIF are recognised by signature and refused with 415 and a readable sentence; the page refuses them before upload |
| D-Q27 visitor information | **Unchanged and still unconfirmed.** The policy of Milestone 8 is served as it is; the page shows the source date and the answer's notice. The owner's confirmation of the three-year limit stays open |
| D-Q32 report figures | **Settled for the tests, open on the exception.** Figures stay out of git; the two artifact tests write a missing figure themselves and never overwrite one. Verified in this session: with the folder removed the tests pass and the five regenerated files are byte-identical to the previous ones (`sha256sum` compared); with one figure altered both tests fail |
| Evidence photographs | Reduced copies (360 pixels at most, re-encoded without metadata) of gallery photographs whose license and attribution passed validation, shown with attribution, license, “shown reduced in size” and the source link; `EYE_OF_RA_EVIDENCE_THUMBNAILS=false` leaves links only |
| **D-Q33** (new, open) | **Investigated at the closeout, cause established, kept open** (§13 item 1): calibration encodes in batches of 16, the service one photograph at a time; the embeddings differ by at most 3.6e-7 per component, which moves the two calibration images whose scores *are* the thresholds just below them. Decision code, comparisons, serialisation, scoring path and model are identical. Nothing was changed |
| Match-score sentence | **Reworded at the closeout.** “The calibrated recognition confidence is …” became “The match score is … on a scale from 0 at the acceptance threshold to 1 at the top (a rescaled score of the recognizer, not a probability that the identification is right)”. Number, decision, claim kind and API fields unchanged; the answer audit package regenerated (§11) |
| D-Q26 | Unchanged |

Not answered, as instructed: D-Q4, D-Q14, D-Q20, D-Q30, D-Q31.

## 4. Endpoints and errors

| Method and path | Status | Response |
|---|---|---|
| `GET /v1/health` | kept | `{"status": "ok"}` |
| `GET /v1/version` | kept; `contract` added (optional) | model, recognizer, rule, thresholds, dataset, policies, contract version |
| `POST /v1/identify` | kept; `thumbnail_url` added on visual evidence (optional) | decision, hypotheses, visual evidence, versions, timings, coverage flags |
| `POST /v1/ask` | kept | the same plus text evidence and the grounded answer (sentences, citations, claims with six rule checks, notices) |
| `GET /v1/landmarks` | **new** | the identities with reference photographs in the gallery, with names (English, Arabic), site, region, counts and the registry's validation status |
| `GET /v1/landmarks/{id}` | **new** | one of them with its quotable text sources (title, publisher, license, pinned address, scope) |
| `GET /v1/limits` | **new** | upload and question limits, accepted types, `images_persisted` (always false) |
| `GET /v1/evidence/images/{image_id}` | **new** | reduced JPEG of a validated gallery photograph |
| `GET /v1/openapi.json` | moved from `/openapi.json` | the contract |
| `GET /`, `GET /static/{name}` | **new**, outside the contract | the page, its stylesheet and its script |

Every error is `{"code", "detail", "request_id", "errors"}` with the id repeated in `X-Request-ID`. A detail is one of the fixed sentences of the package.

| Status | Code | When |
|---|---|---|
| 400 | `invalid_image` | not an image, damaged, truncated, empty, or metadata that breaks the decoder |
| 400 | `malformed_request` | the body is not readable multipart form data, or a text part is too large for the parser |
| 413 | `image_too_large`, `image_too_many_pixels` | the image is above the byte or the pixel limit |
| 413 | `request_too_large` | the whole body is above the image limit plus 64 KiB; refused before it is parsed, on any address |
| 415 | `unsupported_image_type` | a recognisable image of another type (GIF, BMP, TIFF, HEIC, AVIF) |
| 422 | `invalid_request` | a missing or malformed field or id (listed in `errors`); an `image` or `question` part sent twice |
| 422 | `invalid_question` | a question above the limit after normalisation |
| 404 | `landmark_not_found`, `evidence_image_not_found`, `not_found` | an id outside the supported set; an image that is not gallery evidence; an unknown address (a trailing slash is not redirected) |
| 405 | `method_not_allowed` | with the `Allow` header |
| 503 | `pipeline_unavailable` | slice artifacts missing or unusable, or a gallery the registry cannot describe (reason logged, not sent) |
| 500 | `internal_error` | any fault of the service, on every route; fixed sentence |

**Compatibility.** No field of the Milestone 7 contract was removed or retyped and every added field is optional (`test_api_contract.py`, unmodified, and `test_every_milestone_7_field_is_still_in_the_document`). Changes a client can notice, documented in README.md: a 422 from request validation is an `ErrorResponse` instead of the framework's list in `detail`; error bodies gain `code`, `request_id` and `errors`; no detail repeats the framework's wording and the 503 detail is a fixed sentence; `/docs`, `/redoc` and `/openapi.json` are not served; a trailing slash is 404 instead of a redirect; a fault of the service during `/v1/ask` is 500 where a domain error used to be reported as 422; a second `image` or `question` part is refused where the last one used to win; bytes of an image type without a known signature (PPM, TGA and the like) are 400 where they were 415; a JPEG with a Multi-Picture index is accepted where it was 415; `info.version` is the contract version `1.0.0` instead of the package version. No external client exists.

## 5. OpenAPI contract

`contracts/openapi-v1.json` (OpenAPI 3.1.0, 8 paths, 25 schemas, sha256 `1a028d52fdd0ca806d7b28b3fd1144cad63b61ce0a52f83201a537adab79423d`) is written by `eye-of-ra openapi` from `create_app(...).openapi()` with sorted keys; no part of it is written by hand.

Drift detection (`tests/integration/test_openapi_contract.py`, 14 tests; one CI step, `eye-of-ra openapi --check`):

- the committed file equals what the application generates, as parsed JSON and byte for byte;
- `/v1/openapi.json` of a running application equals the committed file, and the document does not depend on local settings;
- exactly the eight v1 operations are documented; every error response refers to `ErrorResponse` and names its codes; each operation documents the 500 and only the codes it can send (identify does not list `invalid_question`); what any address can answer (404, 405, 413 `request_too_large`) is stated in the description; the multipart bodies and the id patterns are described; scores are documented as scores and not probabilities;
- responses the application actually sends validate against the **committed** schemas (JSON Schema 2020-12): health, version, limits, catalogue, landmark, identify and ask for a known and an unknown photograph with three kinds of question; nine documented error cases; and the answers no operation lists (unknown address, method not allowed, body above the limit, body that is not multipart, a fault of the service). A response with a field removed or retyped is shown to be rejected, so the validation is not vacuous;
- `eye-of-ra openapi --check` exits 0 on the committed file, 1 with the differing paths and schemas named on a modified copy (including a difference outside paths and schemas, such as a security scheme), 2 on a missing file.

The gated real-service test validates the real responses against the same committed schemas.

## 6. The page

One HTML document, one stylesheet, one script (`interfaces/static/`); no framework, no build step, no font, script, style or image from another origin; no image file in the repository (the mark and the icons are markup inside the document, D-008).

| Brief | Built |
|---|---|
| A. Upload | Drop zone and file chooser (one labelled control, keyboard operable), preview from a local object URL, the type and size checked on the device against `GET /v1/limits` with a sentence for each refusal (HEIC named explicitly), an Identify button, a processing state with `aria-busy` and a status region |
| B. Recognition result | The landmark's English and Arabic name, site and region, or **Unknown** with the reason in words. The similarity to the closest reference photograph on a 0 to 1 bar with the acceptance threshold marked and the required lead stated; the legend says it is not a probability, and a score is never printed as the same number as a threshold it differs from. “Weak match” when the service flags `low_confidence_identification`. “Limited coverage” on every identification. For Unknown, the closest candidates are in a collapsed block labelled “diagnostic, not an identification” |
| C. Ask Eye of Ra | Question field and five example questions (each calls the API); status of the answer (answered, answered with a caveat, the sources do not answer this, not answered); one block per sentence with citation buttons beside the claim, the kind of claim, the source date on time-sensitive statements, “sources disagree”, wider-scope markers, and the six rule checks with the verifier's reason; the answer's notices as callouts; a count of statements withheld by verification. A refused question leaves the recognition result in place |
| D. Supporting evidence | Reference photographs with similarity, view, attribution, license, “shown reduced in size” and a link to the Commons file page; passages with section, attribution, license and a link to the pinned revision; cited evidence first under its citation label, the rest marked “not cited” or “retrieved, not quoted”; no local path anywhere; a photograph without a served copy is a link only |
| E. Research disclosure | The notice word for word (under the masthead and in the section), the supported landmarks from the API, the six recorded statuses, three numbers of the Gate 3 result, how to read a result, the versions of the running service, the privacy statement |

Measures against overstatement, each enforced by a test (`tests/integration/test_demo_ui.py`, `test_demo_page_script.py`): the notice is compared word for word; the six statuses are compared with the working agreement (CLAUDE.md, letter case aside); the numbers on the page (16 of 91, 31 of 124, 0 of 143) are compared with `reports/milestone_09_gate3_eval.json`; the words “human-verified”, “guaranteed”, “always correct”, “100%” and “passed” (outside “NOT PASSED”) must not occur; an Unknown result must not show the name of any landmark outside the collapsed diagnostic block; the script must not use `innerHTML` and its relatives, `document.write`, `eval`, `new Function`, storage or cookies, must build links from http(s) addresses only, must take thumbnails from this service's evidence path only, and must not send the photograph's file name.

Colour contrast, computed from the stylesheet's values: every text pair is at least 6.1:1 (the reviewer's calculation); the outlines of the controls are 4.9:1 to 5.5:1 against their surroundings, the below-threshold fill of the score bar 8.5:1 and the edges of the threshold marker at least 5.5:1 (after the review; they were below 3:1).

## 7. End-to-end evidence

Every photograph used below is a **calibration-split** image, checked against the manifest before any image file is opened (the pins of `tests/integration/test_pipeline_real.py` plus one weak match found on the calibration split in this session). No test-split and no holdout image was read.

### 7.1 The real service over HTTP

`eye-of-ra serve --port 8000` was started on the final tree (the tree of the source snapshot, §12) and a script uploaded the stored JPEG bytes with `httpx`, as a browser does. Record: `artifacts/slice-0.2.0/milestone_10_demo_e2e.json` (git-ignored; sha256 `ccd28be09233642cd37cc921f0fc4cbd3c49758b232729b904b5e05275c94a15`). The console showed the address line of `serve` and the web server's four start-up lines, and nothing else during the run: no access log and no request data.

Service as started: encoder `timm:vit_small_patch14_dinov2.lvd142m@224`, recognizer `nearest_neighbour` with rule `similarity_and_margin` (threshold 0.6860, minimum lead 0.1112), gallery of 232, dataset 0.2.0, retriever `hybrid`, fusion `diverse`, answers `grounded`, contract 1.0.0. `GET /` → 200 (10897 bytes); `/v1/openapi.json` equals the committed contract: **True**. Limits served: 20 MB, 50 megapixels, question of 500 characters, `images_persisted` false.

Catalogue (`GET /v1/landmarks`):

| Landmark | Reference photographs | Text sources | Registry status |
|---|---|---|---|
| Great Sphinx of Giza (`lm_great_sphinx`) | 55 | 5 | unvalidated |
| Mortuary Temple of Hatshepsut (`lm_hatshepsut_temple`) | 57 | 5 | unvalidated |
| Great Temple of Abu Simbel (`lm_abu_simbel_great_temple`) | 58 | 5 | unvalidated |
| Citadel of Qaitbay (`lm_qaitbay_citadel`) | 62 | 5 | unvalidated |

Photographs of supported landmarks (`POST /v1/identify`):

| Image | Decision | Similarity | Rescaled score | Flags | Evidence | Seconds |
|---|---|---|---|---|---|---|
| `img_a6513b56e4ad8f18` | identified: Great Sphinx of Giza (as expected) | 0.979 | 0.93 | `near_duplicates_suppressed` | 5 photographs, 5 thumbnails served; licenses CC-BY-3.0, CC-BY-SA-3.0, CC-BY-SA-4.0; all on commons.wikimedia.org | 0.51 |
| `img_0fcb51336ca985ad` | identified: Mortuary Temple of Hatshepsut (as expected) | 0.940 | 0.81 | none | 5 photographs, 5 thumbnails served; licenses CC-BY-3.0, CC-BY-SA-4.0, CC0-1.0; all on commons.wikimedia.org | 0.39 |
| `img_5673544b6592b003` | identified: Great Temple of Abu Simbel (as expected) | 0.955 | 0.86 | `near_duplicates_suppressed`, `passage_names_other_landmark`, `visual_evidence_group_cap_relaxed`, `wider_scope_evidence` | 5 photographs, 5 thumbnails served; licenses CC-BY-SA-4.0, CC0-1.0; all on commons.wikimedia.org | 0.31 |
| `img_988da27bab18868d` | identified: Citadel of Qaitbay (as expected) | 0.899 | 0.68 | none | 5 photographs, 5 thumbnails served; licenses CC-BY-SA-4.0; all on commons.wikimedia.org | 0.32 |
| `img_d3af56e5ed1a536e` | identified: Mortuary Temple of Hatshepsut (as expected) | 0.790 | 0.33 | `low_confidence_identification` | 5 photographs, 5 thumbnails served; licenses CC-BY-2.0, CC-BY-4.0, CC-BY-SA-4.0; all on commons.wikimedia.org | 0.38 |

Answers (`POST /v1/ask`) for the same photographs. Each cell: status of the answer, statements quoted from a source, citations; every citation resolved to evidence returned with the answer and every quotation was found in its cited passage (whitespace aside) in all 25 answers: **True**.

| Landmark | (overview) | When was it built? | Who built it? | What are the opening hours? | Who painted the ceiling? |
|---|---|---|---|---|---|
| Great Sphinx of Giza | answered, 3 quoted, 13 citations | answered, 2 quoted, 12 citations | answered, 2 quoted, 12 citations | unanswered, 0 quoted, 10 citations; notice `question_unanswered` | unanswered, 0 quoted, 10 citations; notice `question_unanswered` |
| Mortuary Temple of Hatshepsut | answered, 3 quoted, 13 citations | answered, 2 quoted, 12 citations | answered, 1 quoted, 11 citations | unanswered, 0 quoted, 10 citations; notice `question_unanswered` | unanswered, 0 quoted, 10 citations; notice `question_unanswered` |
| Great Temple of Abu Simbel | qualified, 2 quoted, 12 citations; notice `statement_about_wider_scope` | answered, 2 quoted, 12 citations | qualified, 2 quoted, 12 citations; notice `statement_about_wider_scope` | qualified, 1 quoted, 11 citations; notice `time_sensitive_information` | unanswered, 0 quoted, 10 citations; notice `question_unanswered` |
| Citadel of Qaitbay | answered, 3 quoted, 13 citations | answered, 2 quoted, 12 citations | answered, 1 quoted, 11 citations | qualified, 1 quoted, 11 citations; notice `time_sensitive_information` | unanswered, 0 quoted, 10 citations; notice `question_unanswered` |
| Mortuary Temple of Hatshepsut (weak match) | qualified, 3 quoted, 13 citations; notice `low_confidence_identification` | qualified, 2 quoted, 12 citations; notice `low_confidence_identification` | qualified, 1 quoted, 11 citations; notice `low_confidence_identification` | unanswered, 0 quoted, 10 citations; notice `low_confidence_identification`, `question_unanswered` | unanswered, 0 quoted, 10 citations; notice `low_confidence_identification`, `question_unanswered` |

A quoted statement as returned: Wikipedia, "Citadel of Qaitbay" states: "It was built from 1477 to 1479 AD (882–884 AH) by Sultan of Egypt al-Ashraf Sayf al-Din Qaitbay." [T1]

A time-sensitive statement as returned: Wikivoyage, "Alexandria" (entry "Citadel of Qaitbay") stated, as last updated Oct 2024: "Daily 9AM-8PM." [T1]

Lookalike and unrelated photographs:

| Photograph | Decision | Closest candidate (diagnostic) | Evidence | Answer to “What is this?” |
|---|---|---|---|---|
| near-OOD: Meidum Pyramid (`img_d2b47241aeb95ba5`) | unknown (`low_similarity`) | `lm_great_sphinx` at 0.423 | 0 photographs, 0 passages | abstained, 0 sentences |
| near-OOD: Temple of Seti I in Abydos (`img_11007cd4bf3ca3f4`) | unknown (`low_similarity`) | `lm_abu_simbel_great_temple` at 0.425 | 0 photographs, 0 passages | abstained, 0 sentences |
| near-OOD: Red Pyramid (`img_3ac7be9c185208fa`) | unknown (`low_similarity`) | `lm_great_sphinx` at 0.448 | 0 photographs, 0 passages | abstained, 0 sentences |
| near-OOD: Temple of Kalabsha (`img_326bcf0b698037cb`) | unknown (`low_similarity`) | `lm_hatshepsut_temple` at 0.451 | 0 photographs, 0 passages | abstained, 0 sentences |
| far-OOD: forest (`img_14b3b2f3a5500335`) | unknown (`low_similarity`) | `lm_hatshepsut_temple` at 0.032 | 0 photographs, 0 passages | abstained, 0 sentences |

A calibration photograph rewritten as a JPEG with a Multi-Picture index (two frames): HTTP 200, identified as `lm_great_sphinx`.

Refusals and other answers:

| Case | HTTP | Code | Detail |
|---|---|---|---|
| not an image | 400 | `invalid_image` | The file could not be read as an image. Accepted types: JPEG, PNG, WEBP. |
| truncated JPEG | 400 | `invalid_image` | The file could not be read as an image. Accepted types: JPEG, PNG, WEBP. |
| GIF image | 415 | `unsupported_image_type` | This image type is not accepted. Accepted types: JPEG, PNG, WEBP. |
| HEIC header | 415 | `unsupported_image_type` | This image type is not accepted. Accepted types: JPEG, PNG, WEBP. |
| 22 MB body | 413 | `request_too_large` | The request body is larger than this service accepts. |
| no image field | 422 | `invalid_request` | The request is not valid: this field is required (body.image). |
| question of 900 characters | 422 | `invalid_question` | The question exceeds 500 characters. |
| landmark outside the slice | 404 | `landmark_not_found` | This service does not recognise a landmark with this id. GET /v1/landmarks lists the supported ones. |
| malformed landmark id | 422 | `invalid_request` | The request is not valid: the value does not have the required form (path.landmark_id). |
| calibration image as evidence | 404 | `evidence_image_not_found` | No reduced copy is served for this image id. |
| unknown route | 404 | `not_found` | There is nothing at this address. |
| interactive docs | 404 | `not_found` | There is nothing at this address. |
| two image parts | 422 | `invalid_request` | Send one image and at most one question in a request. |
| body that is not multipart | 400 | `malformed_request` | The request body could not be read as multipart form data, or one of its parts is too large. |
| trailing slash | 404 | `not_found` | There is nothing at this address. |
| wrong method | 405 | `method_not_allowed` | This method is not allowed at this address. |

### 7.2 The gated real-model tests

`HF_HUB_OFFLINE=1 EYE_OF_RA_RUN_MODEL_TESTS=1 python -m pytest tests/integration/test_demo_real.py` is one of the gated test files run on the final tree (all of them: `27 passed in 353.96s`). It checks, through `TestClient` on the real pipeline: the catalogue is the four landmarks of the slice with 232 reference photographs in total and at least three sources each; four known photographs are identified, their evidence is of the identified landmark with Commons source pages and served thumbnails, and their answers cite evidence that is returned, with quotations found in the cited passage (whitespace aside, the verifier's rule); a weak match is identified with its caveat flag and notice; five lookalike or unrelated photographs are Unknown, with no evidence and no answer; none of these stored images is served as evidence; every response validates against the committed contract.

All gated test files together on the final tree: `EYE_OF_RA_RUN_MODEL_TESTS=1 python -m pytest tests/integration/test_demo_real.py tests/integration/test_pipeline_real.py tests/integration/test_encoder_real.py tests/integration/test_gate3_cli.py` → `27 passed in 353.96s` (the nine gated tests and the eighteen ungated ones of the Gate 3 file; development data only).

### 7.3 The page in browsers

The page script is executed by a test (§8, `test_demo_page_script.py`, fifteen tests under Node.js, added after the review) and was exercised in two real browsers against the real pipeline.

Because a browser automation tool cannot drive the native file chooser, a **scratch harness outside the repository** served the real application plus three verification-only routes: the bytes of seven pinned calibration photographs, the real page with one extra script tag, and that script, which does what a visitor does (puts a `File` into the page's file input, presses Identify, submits a question). The product has no such route.

| Check | How | Result |
|---|---|---|
| Page opens on the real `serve` | in-app browser, `http://localhost:8000/` | six requests, all 200; “Ready · 4 landmarks supported”; hint “JPEG, PNG or WebP · up to 20 MB”; four landmarks with 55, 57, 58 and 62 reference photographs and five sources each; versions panel filled from `/v1/version`; no console message |
| Identify, known photograph | in-app browser, file injected, real click on the button | “IDENTIFIED · Great Sphinx of Giza · أبو الهول · Giza Necropolis · Giza”; similarity 0.98, threshold 0.69, lead 0.42 against 0.11; “Limited coverage” callout; five evidence cards with attribution, license and Commons links |
| Ask, phone width | in-app browser at 375 × 812 | “ANSWERED FROM THE SOURCES”; three statements with citation buttons and six rule checks each; cards `evidence-V1` to `V5` with loaded thumbnails and `evidence-T1`, five more passages marked “Retrieved, not quoted”; document width 375 = viewport width, no element outside the viewport |
| Weak match | harness page | pill “IDENTIFIED · WEAK MATCH”, “Weak match” callout; the answer opens “This photograph may show … but the visual match is weak” and carries the service's weak-match notice |
| Time-sensitive answer | harness page, “What are the opening hours?” on Abu Simbel | “ANSWERED WITH A CAVEAT”; the statement is quoted with the retrieval date of its source and the notice that hours and prices change |
| Unknown | harness page, a lookalike (Red Pyramid) with a question | “NOT IDENTIFIED · Unknown” with the reason; candidates collapsed and labelled as diagnostic; “NOT ANSWERED … does not answer questions about a photograph it could not identify”; no evidence card |
| Refused before upload | HEIC and GIF files | a sentence under the drop zone, Identify disabled, no request to `/v1/identify` |
| Refused by the service | a text file named `holiday.jpg`, declared `image/jpeg` | the service's sentence in the result panel, the button usable again; console shows the expected 400 only |
| Service without a pipeline | harness in “unavailable” mode | status “Recognition is not set up”, the fixed 503 sentence in the result and coverage panels, Identify and Ask disabled |
| Rendering | headless Microsoft Edge at 1280 and 800 pixels wide, before and after the review fixes; in-app browser at 375 | the layouts in the screenshots; no content security policy violation was reported in any console |

The DOM checks of this table were made before the review fixes; after them the same flows are covered by the page-script test, by the fresh screenshots and by the rerun of §7.1.

**Screenshots** (PNG, outside git as D-008 requires): kept on the development machine in the session's scratch folder, outside the repository, and not part of the evidence in it: `01_desktop_identified_answer`, `02_desktop_weak_match`, `03_desktop_unknown`, `04_desktop_time_sensitive`, `05_desktop_heic_refused`, `06_desktop_server_refused`, `07_tablet_identified`, `08_desktop_disclosure`, taken after the review fixes. The calibration photographs in them show people and are not to be published.

**Limits of this verification.** The in-app browser pane was in the background during the session, so its screenshots were unreliable and results were read from the page's document instead; the headless browser cannot be narrower than about 500 pixels, so the phone layout was measured (no overflow at 375 pixels) and photographed only for the upload panel. No person looked at the page; no screen reader was used; drag and drop was exercised only as a synthetic event; only Chromium-based browsers were used. The Node.js stand-in has no layout, no focus order and no real HTML parser.

## 8. Tests

| File | Tests | What it guards |
|---|---|---|
| `tests/unit/test_catalogue.py` | 3 | Only gallery identities, in registry order; sources ordered by scope; an identity the registry cannot describe is an error |
| `tests/unit/test_image_decoding_rules.py` | 32 | Refusal kinds; only accepted decoders run; signatures; a malformed-EXIF JPEG and any decoder failure are refusals; Multi-Picture JPEG; pixel limit without lowering the library's; thumbnails from the store; fewer copies give the same pixels (8 orientations × 10 modes); library warnings not printed |
| `tests/unit/test_api_middlewares.py` | 8 | The three middlewares called directly: non-HTTP traffic untouched; headers once; unhandled exception → fixed 500, logged without message; the last resort survives its own failure; at most eight logged frames; body limit with honest, lying and absent lengths |
| `tests/unit/test_threshold_ties.py` | 3 | D-Q33: a fitted threshold is one calibration image's score and is accepted; the observed difference below it is a rejection with its reason; the calibration report and the serving rule agree at the thresholds |
| `tests/integration/test_api_service.py` | 26 | Catalogue and limits; error shape on every error; unavailable pipeline without its local reason; corrupted, empty, oversized, disguised and unsupported uploads; no spooling to disk; unknown photographs; missing evidence; citations; thumbnails only from the gallery |
| `tests/integration/test_api_hardening.py` | 27 | The review's cases: faults are 500 on both routes and say nothing; questions; parser errors; duplicate parts; no redirect; `Allow`; Multi-Picture JPEG; strict pixel limit keeps thumbnails; settings the service cannot honour (persistence, five undecodable type lists, the contract command); the parser logs nothing |
| `tests/integration/test_openapi_contract.py` | 14 | Drift between the committed document and the application; documented responses per operation; real responses and errors validated against the committed schemas; the command |
| `tests/integration/test_demo_ui.py` | 12 | The page and its assets are served; nothing from another origin; no markup writes in the script; notice, statuses and numbers as recorded; the calls of the page end to end on the synthetic service |
| `tests/integration/test_demo_page_script.py` | 15 | `app.js` executed under Node.js (`tests/js/page_harness.js`): opening, choosing, identified, answer, weak and site-level match, unknown never named, refused question, undisplayable answer, outages, hostile text, reset |
| `tests/integration/test_serve_command.py` | 8 | `serve` checks the settings before loading anything, loads the pipeline first, does not start without one, warns beyond the local machine, writes no access log, handles no WebSocket, logs this package with time, level and name; catalogue sources need title, publisher, landmark, license, scope and a web address |
| `tests/integration/test_demo_real.py` | 5 | Gated: the real service through HTTP on calibration photographs (§7.2) |
| **Total new** | **153** | 148 run by default, 5 gated |

Existing tests: `tests/integration/test_api.py` and `test_api_contract.py` pass unmodified. One existing test file was changed, `tests/integration/test_gate3_cli.py`: a fixture writes a missing report figure, the figure test additionally requires that the folder holds exactly the rendered set, and no assertion was removed (§3, D-Q32). No threshold of coverage or of any criterion was lowered.

The page-script test was checked against four deliberate regressions of `app.js` (naming an unknown photograph, accepting any address as a link, wiping the recognition result on a refused question, sending the file name): each made one or two of its tests fail, and the script was restored byte for byte.

## 9. Quality checks

Commands run on the final tree (the tree of the source snapshot in §12), with their output:

| Command | Result |
|---|---|
| `python -m ruff check .` | `All checks passed!` |
| `python -m ruff format --check .` | `197 files already formatted` |
| `python -m mypy` | `Success: no issues found in 171 source files` |
| `lint-imports` | 4 contracts kept, 0 broken (layers; domain standard-library only; application without adapters, interfaces, config; adapters on domain only) |
| `python -m pytest --cov=eye_of_ra --cov-report=term` | `724 passed, 9 skipped in 252.86s`; total coverage **89.65 %** (required 80 %); includes the 15 page-script tests under Node.js |
| `EYE_OF_RA_RUN_MODEL_TESTS=1 python -m pytest tests/integration/test_demo_real.py tests/integration/test_pipeline_real.py tests/integration/test_encoder_real.py tests/integration/test_gate3_cli.py` | `27 passed in 353.96s` (the 9 gated tests, among them the 5 of the real-service demonstration, and the 18 ungated ones of the Gate 3 file; development data only) |
| `python -m pip_audit` | `No known vulnerabilities found` (the project itself is skipped: not on PyPI) |
| `eye-of-ra validate-registry` | `RESULT: OK` |
| `eye-of-ra validate-manifest data/manifests/slice-0.2.0/manifest.jsonl` and `slice-0.1.0` | `RESULT: OK`, `RESULT: OK` |
| `eye-of-ra check-corpus --questions data/corpus/eval/questions-0.1.0.json` | `RESULT: OK` |
| `eye-of-ra gate3-report --check` | `RESULT: CURRENT (… sha256 e5d25488958e)` |
| `eye-of-ra gate3-report --check-manifest reports/milestone_09_reproducibility.json` | `RESULT: CURRENT (10 files)` |
| `eye-of-ra answer-audit-package --check` | `CURRENT: … matches the current answers (6f3f3976bda8); audit DELEGATED / PENDING` (regenerated at the closeout, §11) |
| `eye-of-ra evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` | `SAME: inputs 0c9a774c…` |
| `eye-of-ra openapi --check` | `CURRENT: contracts/openapi-v1.json matches the application (8 paths)` |
| `eye-of-ra source-snapshot --check reports/milestone_10_source_snapshot.json` | `SAME: source 82f16549…` |
| `uv lock --check` | `Resolved 108 packages` (the lock file is unchanged) |
| `node --check` on `app.js` and `tests/js/page_harness.js` | no output (syntax valid) |

Counts before this milestone (Milestone 9 closeout): 576 passed, 4 skipped, coverage 89.07 %, 155 files type-checked. Before the closeout's corrections (end of implementation): 701 passed, 9 skipped, 89.63 %. The commands were run with the project's virtual environment directly (`.venv/Scripts/python.exe -m …`); CI runs the same tools through `uv run`.

## 10. Security and privacy

In place after this milestone:

- **Uploads.** Type and size read from the header before anything is decoded; type decided from the bytes; only the decoders of the accepted types run; any failure inside a decoder is a refusal; file name and declared type ignored (a JPEG named `notes.txt` is accepted, a script named `photo.jpg` is refused, both tested); byte limit and pixel limit; request body limit enforced before parsing, with and without a declared length; one image and at most one question per request; nothing written to disk; nothing persisted (the service has no code that stores an upload, `images_persisted` is always false, and a setting that asks for persistence stops the service).
- **Errors.** Fixed sentences only: no path, trace, object address, exception text, framework wording or client input in any error body (asserted on every error in the tests); validation errors do not echo the submitted value.
- **Logging.** `serve` writes no access log and handles no WebSocket. The application logs why a pipeline is unavailable (once) and, for a fault of the service, the type of the exception, the request id and the innermost eight code locations; never the exception's message, and the exception is not passed to the web server, which would log it, even when sending the 500 itself fails. The warnings of the image library and the messages of the multipart parser, which quote values from the upload, are not printed. The application's lines carry time, level and logger name. What the web server still prints: its start-up lines and, for malformed HTTP, the fixed line “Invalid HTTP request received.” with its own plain-text 400.
- **Files.** Assets are served from a fixed list of names; thumbnails by a validated image id that must be gallery evidence; no route takes a path; no redirect is built from the `Host` header.
- **Untrusted text.** Questions are used as search text only (unchanged, Milestone 6 and 8); the page writes service and source text as text, never as markup (tested by executing the script with hostile names, attributions, passages, labels and addresses).
- **Headers.** On every response, the 500 included: `Content-Security-Policy` (`default-src 'none'`, script and style from the same origin only, no framing), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, `Permissions-Policy`; `Cache-Control: no-store` on results and errors; no CORS header.
- **Exposure.** `serve` binds 127.0.0.1 by default and warns for any other address; the framework's interactive documentation pages are not served; there is no debug endpoint.

**Deferred to Milestone 11 (not started):** authentication and API keys; rate limiting and a bound on concurrent decoding and inference (measured on the decoder at the closeout, peak memory above the level before the call: +503 MB for a flat 50-megapixel PNG of 146 KB and +502 MB for a JPEG, down from about +900 MB before the closeout's change, and +1.3 GB for a lossy WebP; up to 40 requests can decode at once); the default pixel limit; an origin and host policy (a page on another origin can make a browser post a photograph to a local service, though it cannot read the answer; DNS rebinding is not addressed); structured logs with redaction and request timing; metrics; timeouts for slow uploads; the container and its hardening; a load test; a dependency and license review for any HEIC decoder; `HEAD` on the page and validators for its assets.

## 11. Research integrity

- `reports/milestone_09_gate3_eval.json` sha256 `e5d25488958e5ec5f54a5f7415dea3bf651bf28e8988f48798226d6229d7e2ae` and `reports/milestone_09_preregistration.json` sha256 `7c1e15aae33c84360de6cd409b578f5947e9276cb4228857135414770a262d25`: unchanged; the ledger still has its one completed entry; `gate3-report --check` and `--check-manifest` → CURRENT.
- `gate3-evaluate --final` was not run. No command of this milestone scored the test split or the holdout. The gated Gate 3 rehearsal test ran on validation data, as it has since Milestone 9.
- The data an evaluation reads is unchanged: `evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` → SAME (`0c9a774c…`). The calibration file, the gallery index and the corpus were not rebuilt.
- The answer layer changed in one sentence at the closeout (the match-score wording, §3). Because the blind answer-audit package carries that sentence, `answer-audit-package --check` reported STALE and the package was regenerated, as the working agreement requires when no annotation exists (none did). The regenerated package differs from the previous one in that sentence only: 147 answers and 133 quoted statements, the same blind identifiers, an unchanged `key.json`, content hash `6f3f3976bda8…` (was `88f7a0c3fa76…`). The audit stays DELEGATED / PENDING; no human judgement exists.
- Images read: gallery images (as evidence thumbnails) and calibration images (the pins, and one pass over the 58 calibration known images to find a weak match). Every script and test that opens a pinned image first asserts from the manifest that its split is `calib`. The independent reviewer was instructed not to open any file of the image store and reports that it did not.
- The Milestone 9 source snapshot no longer matches the tree, as expected: it identifies commit `93c20b4`, and `src/` and `tests/` changed here.

## 12. Provenance

- `base_commit`: `56456dc000d81c8191227db2a7c68db0fd988848`. The code that produced this report is not that commit: it is the working tree identified by `reports/milestone_10_source_snapshot.json` (`eye-of-ra source-snapshot`): fingerprint ``82f165498a4e89e3151fbc5999d6d029d3a0cbfb5eea6b8afb32d6888ea427c4`` over 178 files (`src/`, `tests/`, `pyproject.toml`, `uv.lock`). Run `eye-of-ra source-snapshot --check reports/milestone_10_source_snapshot.json` on the commit that finally holds the work.
- Data, as a separate record: the evaluation inputs of Milestone 9 (`0c9a774c98625121e48834cef3731c7749640125640c1bc14a21f3619a23f833`), unchanged. Model weights are identified there by their recorded checksum.
- `contracts/`, the documents, the CI workflow and this report are outside the source snapshot; the contract is tied to the code by the drift test.

## 13. Observations and limits

1. **Threshold ties (D-Q33), investigated at the closeout on the calibration split only.** The running service rejects 6 of 58 calibration known images; `calibration.json` records 4. The investigation (`artifacts/slice-0.2.0/milestone_10_dq33_threshold_ties.json`, git-ignored) encoded the calibration photographs three ways and decided each with the same code:

   | Check | Finding |
   |---|---|
   | Serialisation | Both thresholds are exact float32 values; the file and the loaded policy are equal (`0.6860378980636597`, `0.11121273040771484`) |
   | Comparisons | Calibration counts acceptance with `RecognitionPolicy.decide`, the function `/v1/identify` calls: a score below the threshold or a lead below the minimum is a rejection, equality is accepted (`tests/unit/test_threshold_ties.py`) |
   | Scoring path | The same nearest-neighbour recognizer fitted on the same gallery vectors in both |
   | Model | One encoder (`timm:vit_small_patch14_dinov2.lvd142m@224`, torch 2.15.0+cpu, 14 threads) |
   | Embeddings | Batches of 16 in calibration order equal the embedding cache bit for bit (58 of 58); one photograph at a time, as the service encodes, differs by at most 3.58e-7 per component, 2.98e-7 in similarity and 4.77e-7 in margin, and is repeatable bit for bit |
   | Effect | The thresholds are lower empirical quantiles, so each equals the score of one calibration image. Served, `img_160cb91e6c01af50` scores 1.19e-7 below the similarity threshold and `img_c80c92a6e422b406` 4.77e-7 below the minimum lead; both are rejected. Over all 388 calibration records these are the only two decisions that differ |

   Operational meaning: a served decision differs from the evaluated one only for a photograph whose score lies within about 5e-7 of a threshold. The calibration and Gate 3 numbers were computed from batch embeddings. On the calibration split no image other than the two that define the thresholds is that close: served, 2 known images lie within 1e-4 of a threshold, 3 within 1e-3 and 6 within 1e-2, the two included. Not corrected, because each correction moves the operating point: a tolerance makes the service more permissive than what was measured, and recalibrating with single-image encoding changes the thresholds. Both are owner decisions (D-Q33 recommends recalibrating with single-image encoding at the next calibration, together with D-Q4 and D-Q20).
2. **“Word for word” is whitespace aside.** A quotation that spans a line break in its passage is not a plain substring of the passage text the API returns; it is after whitespace is collapsed, which is the verifier's rule since Milestone 8.
3. **Recognition is as measured in Milestone 9:** a lookalike monument can be named as a supported landmark (31 of 124 in the one test evaluation) and a supported landmark can be reported Unknown (16 of 91). The demonstration states this; it does not reduce it. The pinned lookalikes used here are ones the service rejects.
4. **The match-score sentence** said “The calibrated recognition confidence is …” until the closeout. “Calibrated” suggested a calibrated probability, and the Gate 3 result records a reliability error of 0.408, so the sentence now reads “The match score is … on a scale from 0 at the acceptance threshold to 1 at the top (a rescaled score of the recognizer, not a probability that the identification is right)”. The number is unchanged, and so are the claim kind `recognition_confidence` and the API field `confidence` (renaming either would break the v1 contract). The Milestone 8 and 9 reports quote the old wording as the historical record.
5. **An Unknown response still carries ranked hypotheses,** the first with a rescaled score that can be high when the refusal is for a small lead. The fields predate this milestone and are documented as diagnostics; the page keeps them collapsed. A client that reads them as an identification would be wrong.
6. **Answers are extractive and in English;** Arabic appears in names only. A question naming another landmark is not answered (D-Q26).
7. **Thumbnails** are served from the local image store; a deployment without the store shows links only. Redistribution of reduced copies rests on the licenses recorded in the manifest (CC BY, CC BY-SA, CC0, Public Domain Mark) and on showing attribution, license and source with each copy; the owner can switch it off.
8. **HEIC is refused,** which matters for phone photographs that are not converted on upload. How common Multi-Picture JPEGs are among real phone photographs was not measured; the fix was tested on a synthetic file and on a calibration photograph rewritten in that form.
9. **`persist_user_images`** has existed as a setting since Milestone 3 with no code behind it; setting it now stops the service.
10. **Linux** behaviour of the new code is untested until CI runs on a commit; the page-script test needs Node.js there (present on the CI image, skipped where absent).

## 14. Independent review

A separate agent session with no access to this session's reasoning reviewed the uncommitted tree read-only (requirements and file list given, conclusions withheld). It ran its own probes against the synthetic service, including 37,500 mutated images and a Node.js stand-in for the browser, and reported no blocker, five major findings and a list of minor ones. The two decoder findings were reproduced here before they were fixed; the other three were confirmed in the code they cite. All five are fixed, each with a test:

| Finding | Resolution |
|---|---|
| **Major.** `/v1/ask` returned the text of any domain error as 422 `invalid_question`, so an internal fault could send a path to the client and was blamed on the request | The question is checked once, with a fixed sentence; any later error is 500 on both routes (`test_a_fault_of_the_service_is_a_500_on_both_routes_and_says_nothing`, eight cases) |
| **Major.** A JPEG with a malformed EXIF block escaped the decoder as `struct.error` → 500 | Any failure inside a decoder is a refusal; the reviewer's file is embedded in a test |
| **Major.** A JPEG with a Multi-Picture index was refused with 415 | It is a JPEG; unit and API tests, and the real service identifies a calibration photograph rewritten in that form (§7.1) |
| **Major.** Unhandled exceptions were re-raised to the web server, which logs them with their message, and the 500 lacked the security headers; the access log recorded client addresses | A middleware of the application answers and logs (type, request id, location; no message) and does not re-raise; the 500 passes through the header middleware; `serve` writes no access log |
| **Major.** The contract did not match what operations return: the parser's own 400s had an undocumented code and the framework's wording; 500 was in no operation; `invalid_question` was documented on identify; the body limit applied everywhere but was documented on two operations; a trailing slash redirected using the `Host` header | `malformed_request` with a fixed sentence; 500 on every operation; separate response sets; the general answers stated in the description and validated against the error schema; redirects off |
| Minor. `openapi --check` missed drift outside paths and schemas | Reported; tested with a security scheme |
| Minor. 405 dropped `Allow` | Passed through; tested |
| Minor. Duplicate parts accepted silently | 422; tested |
| Minor. The decoder lowered Pillow's process-wide pixel limit, which broke thumbnails under a strict limit | The decoder enforces its limit from the header and never lowers the library's; tested |
| Minor. Validation details exposed implementation text | Three fixed phrases; tested |
| Minor. Page: a refused question hid the recognition result; a rendering failure left an empty panel; a check was shown as “words match the source: passed” for statements that quote nothing; the privacy sentence was static | Fixed, and the page script is now executed by a test |
| Minor. Types without a known signature are 400 where they were 415 | Documented as a change (§4) |
| Minor. `/v1/landmarks` was 500 when the gallery holds an identity missing from the registry | 503, and the pipeline build fails first; tested |
| Minor. Catalogue sources without a license or scope were listed | Left out; tested |
| Minor. Tests: no execution of the page script; one vacuous clause; no negative tests for the above | Added and removed respectively (§8) |
| Nits | Score and threshold never printed as the same number; a site-level match is headed by the site; “shown reduced in size” only with a copy; readable units in refusal sentences; two letters no longer sniffed as a bitmap; contrast of controls and the score bar; live regions, `noscript`, notice landmark, group role; `serve` builds the application inside its start-up check, prints a usable IPv6 address and flushes it; the unavailable reason is logged once; wording of the evidence introduction and of Gate B; statuses in the letter case of the brief |

Not changed, with the reason: the resource cost of large images and unbounded concurrency (Milestone 11: limits; lowering the pixel limit now works without breaking thumbnails); `HEAD` requests answer 405 (with `Allow`); the page's assets are revalidated without a validator; ranked hypotheses in an Unknown response and the word “calibrated” in the answer text (§13, items 4 and 5: both predate this milestone and belong to layers under audit); the widened `GalleryIndex` port (one implementation exists and already had the property).

The reviewer did not check: a real browser, the real model path, live `uvicorn`, `pip-audit`, and this report. Those were done in this session (§7, §9).

**Recheck (closeout, 2026-11-10).** A second separate session, again given the requirements and the files but not this session's reasoning, rechecked the five major fixes adversarially (about 232,000 mutated images through the decoder and the API, 1,584 requests over four configurations of the service, hand-written ASGI calls, uvicorn 0.54.0 read from source):

| Fix | Verdict | Evidence |
|---|---|---|
| 1. Faults of the service are 500 with a fixed sentence | Holds | 28 exception kinds on both routes, faulty pipeline members, failing serialisation, NaN scores: always 500 `internal_error`, nothing raised past the application; question boundaries as documented |
| 2. Any decoder failure is a refusal | Holds | 150,000 + 40,000 (warnings as errors) + 20,000 MPO-index mutations: 0 escapes; 22,000 mutated uploads through the API: only 200, 400 and 413 |
| 3. Multi-Picture JPEGs are JPEGs | Holds | 2 and 5 frames, mixed sizes, orientation 6: the first frame, oriented, as `image/jpeg`; only registered decoders are passed to Pillow |
| 4. Unhandled exceptions answered and not passed on | Partly held, now holds | Held for every path a client reaches; it escaped when sending the 500 itself failed or the 500 could not be built (fault injection only). Guarded at the closeout and tested |
| 5. The contract matches behaviour | Holds | every observed status and code documented; every error body valid against `ErrorResponse`; 21 distinct sentences, all authored; no `Location` anywhere. Two wording gaps fixed (the body limit; the identify 422) |

New findings and what was done with them:

| Finding | Severity | Done |
|---|---|---|
| A small upload can need up to 1.7 GB while it is decoded at the default limits, and decodes are not bounded | Major, present before this milestone | Two full-size copies removed without changing a pixel (tested for every EXIF orientation and mode): about 400 MB less at 50 megapixels. The bound on concurrent decodes and the default pixel limit are Milestone 11 (§10) |
| The last-resort 500 was not guarded against its own failure | Minor | Guarded, logged by type; tested with a broken connection and an unbuildable response |
| Pillow warnings and multipart-parser messages carrying values from the upload reached the console; the warning registry grew per distinct message | Minor | Not printed; a subprocess test checks stderr and the registry |
| The application's own lines had no handler under `serve` | Minor | Handler with time, level and name; tested |
| Image types without a decoder, or `persist_user_images`, started a service that refused everything, or failed late, also in `eye-of-ra openapi` | Minor | Refused before anything is loaded, with a sentence; tested |
| WebSocket handshakes would be logged if a WebSocket library were installed | Minor, latent | `ws="none"`; tested |
| The description promised a 413 for undeclared bodies on every address; the identify 422 did not mention a second question part | Minor, nit | Reworded; the contract regenerated |
| The logged locations of a deep recursion filled one line of 133,447 characters | Nit | At most eight innermost frames; tested |
| “Larger than 390 KB” for a limit of 400,000 bytes | Nit | Written without rounding down (390.6 KB) |
| `HEAD` answers 405; a thumbnail stays cached after its file changes; the question limit is applied twice; a raw question above 16 times the limit is refused before normalisation | Nits | Unchanged and recorded: `HEAD` is Milestone 11; gallery files are content-addressed and do not change; production passes one limit to both |

Each fix is covered by a test in the default suite. The fixes made after the recheck were not reviewed a third time.

## 15. Acceptance check of the brief

The brief's twelve criteria for engineering acceptance. “Met” below means met as engineering work in this session; none of it is research or release acceptance, and the owner's review is outstanding.

| # | Criterion | Evidence | Assessment |
|---|---|---|---|
| 1 | The actual HTTP v1 service works | `eye-of-ra serve` started and answered over real HTTP on the real pipeline (§7.1); gated test (§7.2) | Met |
| 2 | The committed OpenAPI contract matches the application | Drift test, byte for byte; `openapi --check` CURRENT; the running `serve` returned a document equal to the committed one (§5, §7.1) | Met |
| 3 | All existing endpoints remain functional | The fifteen earlier API tests pass unmodified; no Milestone 7 field removed or retyped; documented changes in error bodies and edge cases (§4) | Met, with the documented changes |
| 4 | The landmark catalogue reflects supported identities | Four landmarks from the gallery index (55, 57, 58, 62 reference photographs), not the registry's 37; a landmark outside the slice is 404 (§7.1, tests) | Met |
| 5 | The single-page UI loads successfully | Served by the real `serve`; opened in the in-app browser and in headless Edge; route and asset tests (§6, §7.3) | Met |
| 6 | Photograph upload and identification work | Real upload through the page in a browser (file injected by the harness, real click) and through HTTP; five calibration photographs identified as expected, a Multi-Picture JPEG included (§7) | Met on calibration photographs; the native file chooser and a real drag were not exercised |
| 7 | Question answering works with genuine evidence and citations | 25 real answers: every citation resolves to returned evidence and every quotation is in its cited passage; evidence carries attribution, license and source link (§7.1) | Met as a mechanism; whether the answers are correct is AC-10 to AC-12, DELEGATED / PENDING |
| 8 | Unknown and low-confidence situations are handled honestly | Five lookalike or unrelated photographs → Unknown, no evidence, no answer; a weak match is labelled on the result and in the answer; the page-script test fails if an Unknown is given a name (§7, §8) | Met for the cases shown; the service still accepts some lookalikes, as measured in Milestone 9 and stated on the page |
| 9 | End-to-end integration tests pass | Synthetic end to end (page calls, script execution) in the default suite; real end to end gated, 5 passed (§7.2, §8) | Met |
| 10 | Lint, types, import contracts and relevant tests pass | §9 | Met locally; CI not run (no commit) |
| 11 | Relevant documentation is updated | README.md, ARCHITECTURE.md §7, DECISIONS.md (D-036, D-Q13, D-Q27, D-Q32, D-Q33), IMPLEMENTATION_STATUS.md, CLAUDE.md, this report | Met |
| 12 | No test/holdout contamination occurs | Only gallery and calibration images were read, each checked against the manifest first; no scoring command ran on test or holdout; evidence files unchanged (§11) | Met |

## 16. Open items for the owner

- D-036 stays Provisional and is carried into Milestone 11: serving reduced copies of the reference photographs, not serving `/docs` and writing no access log await the owner's confirmation.
- D-Q33 (threshold ties) is open with its cause established; D-Q13 (HEIC not accepted), D-Q27 (three-year limit for visitor information, unconfirmed) and D-Q32 (generated figures out of git unless approved) are unchanged; D-Q4, D-Q14, D-Q20, D-Q30 and D-Q31 were not answered.
- The human audits stay DELEGATED / PENDING (D-032); the regenerated answer package is the one to hand over.
- Milestone 11 has not been started; its plan is in IMPLEMENTATION_STATUS.md §7.
