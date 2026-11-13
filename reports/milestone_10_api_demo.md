# Milestone 10: versioned HTTP API, OpenAPI contract and demonstration page

**Date:** 2026-11-10 · **State:** implemented, tested, independently reviewed and rechecked twice; committed as `5a9df91` on the owner's authorisation (GitHub Actions run #10 green). On the owner's further instruction the memory and logging findings of the second recheck were corrected before closing, a focused recheck of those corrections found further defects, and they were corrected too (§14b, D-037); all of it is in the commit that follows `5a9df91`, which cannot name its own hash. **Base commit:** `56456dc000d81c8191227db2a7c68db0fd988848` (`main` = `origin/main`). Everything below was produced from an uncommitted tree on top of it, identified by the source snapshot in §12.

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
| Tests (286 new) | §8 |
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

`contracts/openapi-v1.json` (OpenAPI 3.1.0, 8 paths, 25 schemas, sha256 `8ea7b09bc80cbcc586cc340596f6f743d2dbb1e81b88874c7f79f91e09309367`) is written by `eye-of-ra openapi` from `create_app(...).openapi()` with sorted keys; no part of it is written by hand.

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

`eye-of-ra serve --port 8000` was started on the final tree (the tree of the source snapshot, §12) and a script uploaded the stored JPEG bytes with `httpx`, as a browser does. Record: `artifacts/slice-0.2.0/milestone_10_demo_e2e.json` (git-ignored; sha256 `0f56f6fcbe96834ed03d294c7dc41e907fd53dad33f2d570c0e7948f53433731`). It was run again on the final tree after the corrections of §14b. The standard output held the address line of `serve`; the standard error stream held the web server's four start-up lines and one `upload refused` line per refused upload (request id, code, cause), all JSON, and nothing else: no access log and no request data.

Service as started: encoder `timm:vit_small_patch14_dinov2.lvd142m@224`, recognizer `nearest_neighbour` with rule `similarity_and_margin` (threshold 0.6860, minimum lead 0.1112), gallery of 232, dataset 0.2.0, retriever `hybrid`, fusion `diverse`, answers `grounded`, contract 1.0.0. `GET /` → 200 (10897 bytes); `/v1/openapi.json` equals the committed contract: **True**. Limits served: 20 MB, 24 megapixels, question of 500 characters, `images_persisted` false.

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
| `img_a6513b56e4ad8f18` | identified: Great Sphinx of Giza (as expected) | 0.979 | 0.93 | `near_duplicates_suppressed` | 5 photographs, 5 thumbnails served; licenses CC-BY-3.0, CC-BY-SA-3.0, CC-BY-SA-4.0; all on commons.wikimedia.org | 0.43 |
| `img_0fcb51336ca985ad` | identified: Mortuary Temple of Hatshepsut (as expected) | 0.940 | 0.81 | none | 5 photographs, 5 thumbnails served; licenses CC-BY-3.0, CC-BY-SA-4.0, CC0-1.0; all on commons.wikimedia.org | 0.37 |
| `img_5673544b6592b003` | identified: Great Temple of Abu Simbel (as expected) | 0.955 | 0.86 | `near_duplicates_suppressed`, `passage_names_other_landmark`, `visual_evidence_group_cap_relaxed`, `wider_scope_evidence` | 5 photographs, 5 thumbnails served; licenses CC-BY-SA-4.0, CC0-1.0; all on commons.wikimedia.org | 0.3 |
| `img_988da27bab18868d` | identified: Citadel of Qaitbay (as expected) | 0.899 | 0.68 | none | 5 photographs, 5 thumbnails served; licenses CC-BY-SA-4.0; all on commons.wikimedia.org | 0.3 |
| `img_d3af56e5ed1a536e` | identified: Mortuary Temple of Hatshepsut (as expected) | 0.790 | 0.33 | `low_confidence_identification` | 5 photographs, 5 thumbnails served; licenses CC-BY-2.0, CC-BY-4.0, CC-BY-SA-4.0; all on commons.wikimedia.org | 0.39 |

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
| `tests/unit/test_image_decoding_rules.py` | 32 | Refusal kinds; only accepted decoders run; signatures; a JPEG whose EXIF block breaks the library's rewriting is decoded upright, any decoder failure is a refusal; Multi-Picture JPEG; pixel limit without lowering the library's; thumbnails from the store; fewer copies give the same pixels (8 orientations × 10 modes); library warnings not printed |
| `tests/unit/test_api_middlewares.py` | 8 | The three middlewares called directly: non-HTTP traffic untouched; headers once; unhandled exception → fixed 500, logged without message; the last resort survives its own failure; at most eight logged frames; body limit with honest, lying and absent lengths |
| `tests/unit/test_threshold_ties.py` | 3 | D-Q33: a fitted threshold is one calibration image's score and is accepted; the observed difference below it is a rejection with its reason; the calibration report and the serving rule agree at the thresholds |
| `tests/integration/test_api_service.py` | 26 | Catalogue and limits; error shape on every error; unavailable pipeline without its local reason; corrupted, empty, oversized, disguised and unsupported uploads; no spooling to disk; unknown photographs; missing evidence; citations; thumbnails only from the gallery |
| `tests/integration/test_api_hardening.py` | 28 | The review's cases: a PNG whose text could expand too far is refused; faults are 500 on both routes and say nothing; questions; parser errors; duplicate parts; no redirect; `Allow`; Multi-Picture JPEG; strict pixel limit keeps thumbnails; settings the service cannot honour (persistence, five undecodable type lists, the contract command); the parser logs nothing |
| `tests/integration/test_openapi_contract.py` | 14 | Drift between the committed document and the application; documented responses per operation; real responses and errors validated against the committed schemas; the command |
| `tests/integration/test_demo_ui.py` | 12 | The page and its assets are served; nothing from another origin; no markup writes in the script; notice, statuses and numbers as recorded; the calls of the page end to end on the synthetic service |
| `tests/integration/test_demo_page_script.py` | 15 | `app.js` executed under Node.js (`tests/js/page_harness.js`): opening, choosing, identified, answer, weak and site-level match, unknown never named, refused question, undisplayable answer, outages, hostile text, reset |
| `tests/integration/test_serve_command.py` | 10 | `serve` checks the settings before loading anything, applies the JSON log and captures warnings before the pipeline loads, does not start without one, reports any loading failure in a sentence, warns beyond the local machine, writes no access log, handles no WebSocket; catalogue sources need title, publisher, landmark, license, scope and a web address |
| `tests/unit/test_upload_decoding.py` | 77 | Closeout (D-037): an image that fits is used pixel for pixel, a larger one reduced in proportion and upright; collection does not reduce; the WebP header and its half limit, never zero; the orientation read without rewriting the EXIF block (8 orientations × 3 formats, and as a fraction, same pixels as the library); PNG text and colour profiles counted at the most they can inflate to, and headers Pillow would walk in too many steps (following its own JPEG marker table), refused before opening; decoder settings it cannot honour |
| `tests/unit/test_service_logging.py` | 37 | Closeout: path redaction (the forms the rechecks and the verification found, case, whole folders, `..`, home and temp replaced whole), source locations, one ASCII JSON object per record with the allowed fields, warnings as category and location, the configuration, invalid settings (a list that is not JSON, a `.env` that is not UTF-8) as a sentence without the value |
| `tests/integration/test_upload_memory.py` | 12 | Closeout: peak memory of one decode measured by the operating system in a fresh process (JPEG, PNG, WebP, refused headers, a 10 MB EXIF block, PNG text in and over the limit); two uploads at a time with two decoded images held at most; a cancelled request keeps its slot until its thread ends, and is cancelled even when its work fails, without that failure reaching the log; one bound per event loop |
| `tests/integration/test_log_privacy.py` | 4 | Closeout: the logging of `serve` in a fresh process under hostile requests, faults and warnings: every line JSON, the events with their fields, no planted value and no local path |
| `tests/integration/test_demo_real.py` | 5 | Gated: the real service through HTTP on calibration photographs (§7.2) |
| **Total new** | **286** | 281 run by default, 5 gated |

Existing tests: `tests/integration/test_api.py` and `test_api_contract.py` pass unmodified. One existing test file was changed, `tests/integration/test_gate3_cli.py`: a fixture writes a missing report figure, the figure test additionally requires that the folder holds exactly the rendered set, and no assertion was removed (§3, D-Q32). No threshold of coverage or of any criterion was lowered.

The page-script test was checked against four deliberate regressions of `app.js` (naming an unknown photograph, accepting any address as a link, wiping the recognition result on a refused question, sending the file name): each made one or two of its tests fail, and the script was restored byte for byte.

## 9. Quality checks

Commands run on the final tree (the tree of the source snapshot in §12), with their output:

| Command | Result |
|---|---|
| `python -m ruff check .` | `All checks passed!` |
| `python -m ruff format --check .` | `204 files already formatted` |
| `python -m mypy` | `Success: no issues found in 178 source files` |
| `lint-imports` | 4 contracts kept, 0 broken (layers; domain standard-library only; application without adapters, interfaces, config; adapters on domain only) |
| `python -m pytest --cov=eye_of_ra --cov-report=term` | `857 passed, 9 skipped in 111.88s`; total coverage **89.83 %** (required 80 %); includes the 15 page-script tests under Node.js and the memory and logging tests in fresh processes |
| `EYE_OF_RA_RUN_MODEL_TESTS=1 python -m pytest tests/integration/test_demo_real.py tests/integration/test_pipeline_real.py tests/integration/test_encoder_real.py tests/integration/test_gate3_cli.py` | `27 passed in 133.10s` (the 9 gated tests, among them the 5 of the real-service demonstration, and the 18 ungated ones of the Gate 3 file; development data only) |
| `python -m pip_audit` | `No known vulnerabilities found` (the project itself is skipped: not on PyPI) |
| `eye-of-ra validate-registry` | `RESULT: OK` |
| `eye-of-ra validate-manifest data/manifests/slice-0.2.0/manifest.jsonl` and `slice-0.1.0` | `RESULT: OK`, `RESULT: OK` |
| `eye-of-ra check-corpus --questions data/corpus/eval/questions-0.1.0.json` | `RESULT: OK` |
| `eye-of-ra gate3-report --check` | `RESULT: CURRENT (… sha256 e5d25488958e)` |
| `eye-of-ra gate3-report --check-manifest reports/milestone_09_reproducibility.json` | `RESULT: CURRENT (10 files)` |
| `eye-of-ra answer-audit-package --check` | `CURRENT: … matches the current answers (6f3f3976bda8); audit DELEGATED / PENDING` (regenerated at the closeout, §11; the corrections of §14b do not touch the answer layer) |
| `eye-of-ra evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` | `SAME: inputs 0c9a774c…` |
| `eye-of-ra openapi --check` | `CURRENT: contracts/openapi-v1.json matches the application (8 paths)` (regenerated: the description of the uploads changed, no route, model or error code) |
| `eye-of-ra source-snapshot --check reports/milestone_10_source_snapshot.json` | `SAME: source aa28a1dc…` |
| `uv lock --check` | `Resolved 108 packages` (the lock file is unchanged) |
| `node --check` on `app.js` and `tests/js/page_harness.js` | no output (syntax valid) |

Counts before this milestone (Milestone 9 closeout): 576 passed, 4 skipped, coverage 89.07 %, 155 files type-checked. End of implementation: 701 passed, 9 skipped, 89.63 %. As committed in `5a9df91` (GitHub Actions run #10): 724 passed, 9 skipped, 89.65 %. The commands were run on the final tree with the project's virtual environment directly (`.venv/Scripts/python.exe -m …`); CI runs the same tools through `uv run`.

## 10. Security and privacy

In place after this milestone:

- **Uploads.** At most 24 megapixels (WebP 12), checked from the header before anything is decoded, for WebP from the file's own header because Pillow allocates the canvas on opening; a photograph above 3072 pixels is reduced before recognition; only the orientation tag of an EXIF block is read; a PNG whose text could expand past 8 MiB, and a PNG or JPEG of more than 65,536 metadata chunks or segments, are refused; two uploads are processed at a time, each holding its slot from decoding to the end of recognition. Type and size read from the header before anything is decoded; type decided from the bytes; only the decoders of the accepted types run; any failure inside a decoder is a refusal; file name and declared type ignored (a JPEG named `notes.txt` is accepted, a script named `photo.jpg` is refused, both tested); byte limit and pixel limit; request body limit enforced before parsing, with and without a declared length; one image and at most one question per request; nothing written to disk; nothing persisted (the service has no code that stores an upload, `images_persisted` is always false, and a setting that asks for persistence stops the service).
- **Errors.** Fixed sentences only: no path, trace, object address, exception text, framework wording or client input in any error body (asserted on every error in the tests); validation errors do not echo the submitted value.
- **Logging.** Every log line of `serve` is one ASCII JSON object (time, level, logger, message, request id, code, cause, status), local paths shortened or replaced, exceptions as their type only, Python warnings as their category and location; a subprocess test plants values in every place a client controls and in failure messages and finds none of them in the output. `serve` writes no access log and handles no WebSocket. The application logs why a pipeline is unavailable (once) and, for a fault of the service, the type of the exception, the request id and the innermost eight code locations; never the exception's message, and the exception is not passed to the web server, which would log it, even when sending the 500 itself fails. The warnings of the image library and the messages of the multipart parser, which quote values from the upload, are not printed. The application's lines carry time, level and logger name. What the web server still prints: its start-up lines and, for malformed HTTP, the fixed line “Invalid HTTP request received.” with its own plain-text 400.
- **Files.** Assets are served from a fixed list of names; thumbnails by a validated image id that must be gallery evidence; no route takes a path; no redirect is built from the `Host` header.
- **Untrusted text.** Questions are used as search text only (unchanged, Milestone 6 and 8); the page writes service and source text as text, never as markup (tested by executing the script with hostile names, attributions, passages, labels and addresses).
- **Headers.** On every response, the 500 included: `Content-Security-Policy` (`default-src 'none'`, script and style from the same origin only, no framing), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, `Permissions-Policy`; `Cache-Control: no-store` on results and errors; no CORS header.
- **Exposure.** `serve` binds 127.0.0.1 by default and warns for any other address; the framework's interactive documentation pages are not served; there is no debug endpoint.

**Deferred to Milestone 11 (not started):** authentication and API keys; rate limiting; a bound on the number of waiting requests and an overload answer (each waiting request holds its upload, up to 20 MB); `GET /v1/limits` does not yet state the WebP limit or the processing size (an addition, contract 1.1.0); 16-bit greyscale PNGs decode white (clipped, not scaled; pre-existing, also in collection); an origin and host policy (a page on another origin can make a browser post a photograph to a local service, though it cannot read the answer; DNS rebinding is not addressed); structured logs with redaction and request timing; metrics; timeouts for slow uploads; the container and its hardening; a load test; a dependency and license review for any HEIC decoder; `HEAD` on the page and validators for its assets.

## 11. Research integrity

- `reports/milestone_09_gate3_eval.json` sha256 `e5d25488958e5ec5f54a5f7415dea3bf651bf28e8988f48798226d6229d7e2ae` and `reports/milestone_09_preregistration.json` sha256 `7c1e15aae33c84360de6cd409b578f5947e9276cb4228857135414770a262d25`: unchanged; the ledger still has its one completed entry; `gate3-report --check` and `--check-manifest` → CURRENT.
- `gate3-evaluate --final` was not run. No command of this milestone scored the test split or the holdout. The gated Gate 3 rehearsal test ran on validation data, as it has since Milestone 9.
- The data an evaluation reads is unchanged: `evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` → SAME (`0c9a774c…`). The calibration file, the gallery index and the corpus were not rebuilt.
- The answer layer changed in one sentence at the closeout (the match-score wording, §3). Because the blind answer-audit package carries that sentence, `answer-audit-package --check` reported STALE and the package was regenerated, as the working agreement requires when no annotation exists (none did). The regenerated package differs from the previous one in that sentence only: 147 answers and 133 quoted statements, the same blind identifiers, an unchanged `key.json`, content hash `6f3f3976bda8…` (was `88f7a0c3fa76…`). The audit stays DELEGATED / PENDING; no human judgement exists.
- Images read: gallery images (as evidence thumbnails) and calibration images (the pins, and one pass over the 58 calibration known images to find a weak match). Every script and test that opens a pinned image first asserts from the manifest that its split is `calib`. The independent reviewer was instructed not to open any file of the image store and reports that it did not.
- The Milestone 9 source snapshot no longer matches the tree, as expected: it identifies commit `93c20b4`, and `src/` and `tests/` changed here.

## 12. Provenance

- `base_commit`: `2da6e7d46a31e9be961f42f7ffaf15e0335ec559` (the CI fix of the closeout corrections `56b8654`, §14b; Milestone 10 was first committed as `5a9df91`, and this report first written on `56456dc`). The code that produced this report is not that commit: it is the working tree identified by `reports/milestone_10_source_snapshot.json` (`eye-of-ra source-snapshot`): fingerprint ``aa28a1dcc0fa90ebcf08827f5e8d68fa42c49de58f3d536835f4ef6f193800bd`` over 185 files (`src/`, `tests/`, `pyproject.toml`, `uv.lock`). Run `eye-of-ra source-snapshot --check reports/milestone_10_source_snapshot.json` on the commit that finally holds the work.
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

## 14b. Corrections after the second recheck (closeout, D-037)

The owner asked for the decode-memory finding and the privacy-relevant logging findings to be resolved before Milestone 10 closes. `5a9df91` had already been committed and pushed under the earlier closeout authorisation, so the corrections follow it in a separate commit.

**Why one decode needed so much memory.** A decoded image is one full-size buffer (3 bytes per pixel in RGB). The decoder of Milestone 10 then made a transposed copy, converted it to RGB again and turned it into bytes through a list of chunks that was joined (about 17 bytes per pixel in all); the closeout's first change removed the first two copies (about 10 bytes per pixel). WebP costs more in any case: Pillow decodes it through libwebp's animation decoder, which holds the canvas twice and returns a copy of the frame (about 24 bytes per pixel), and it allocates that canvas when the file is opened, before any size check could run. Up to 40 such decodes could run at once (the worker thread pool). Metadata costs memory whatever the pixel limit: to turn a photograph upright, `ImageOps.exif_transpose` rewrites the EXIF block, decoding every tag into Python objects (a 19 MB block cost 1.9 GB and 11 s), and Pillow parses the text chunks of a PNG on each opening, a compressed chunk expanding up to a thousandfold and held at up to 4 bytes a character.

**What changed.** The pixel limit is 24 megapixels (WebP 12) and a WebP's declared canvas is read from its header before Pillow opens it; an upload above 3072 pixels is reduced before recognition, a JPEG by decoding at a reduced scale, and only the reduced pixels are copied out; only the orientation tag of an EXIF block is read, looked up as Pillow does; an uploaded PNG whose text and colour-profile chunks could expand past 8 MiB, or a PNG or JPEG whose header Pillow would walk in more than 65,536 steps, is refused before it is opened; the header probe is released before the pixels are decoded and each intermediate image is closed once the next exists; at most two uploads are processed at a time, a request holding its slot from decoding to the end of recognition and, if it is cancelled, until its thread has finished.

**Peak process memory of one decode** (peak commit above the level before the call, Windows, one fresh process per decode, synthetic images; Python's tracemalloc would not see Pillow's allocations). "Original" is Milestone 10 before the closeout, "committed" is `5a9df91`, "now" is the final tree with the default limits (`mem/measure.py`, run after the last change):

| Input | Original | Committed `5a9df91` | Now |
|---|---|---|---|
| JPEG 12 MP (4.1 MB file) | +209 MB | +116 MB | +29 MB (decoded at 2000 × 1500) |
| JPEG 24 MP (8.2 MB) | +415 MB | +231 MB | +57 MB (3000 × 2000) |
| JPEG 24 MP, EXIF orientation 6 | +415 MB | +232 MB | +58 MB (2000 × 3000) |
| JPEG 50 MP (17 MB) | +863 MB | +480 MB | refused, +0 MB |
| PNG 24 MP (79 KB, flat) | +416 MB | +232 MB | +163 MB (3072 × 2048) |
| PNG 24 MP RGBA (flat) | +415 MB | +324 MB | +184 MB |
| PNG 50 MP (161 KB, flat) | +863 MB | +480 MB | refused, +0 MB |
| WebP 12 MP (3.2 MB) | +401 MB | +309 MB | +206 MB (3072 × 2304) |
| WebP 24 MP (6.4 MB) | +797 MB | +613 MB | refused, +0 MB |
| WebP 50 MP (13 MB) | +1655 MB | +1272 MB | refused, +0 MB |
| WebP declaring a 16000 × 16000 canvas (30 bytes) | not measured | about +400 MB before refusal (recheck) | refused, +0 MB |

**Metadata found by the focused recheck** (peak commit above the level before the call; the recheck's own files and probe, `recheck2/probe.py` through `make_upload_decoder`, run again on the final tree):

| Input | Committed `5a9df91` (recheck) | First correction (recheck) | Now |
|---|---|---|---|
| PNG with a 19 MB EXIF block: orientation 6 and one SHORT tag of 9.9 million values | +1916 MB | +1916 MB, 11.1 s | +76 MB, 0.07 s (turned upright) |
| WebP with the same EXIF block | +1938 MB | +1937 MB, 11.7 s | +78 MB, 0.08 s |
| PNG, the same block with a RATIONAL tag | not measured | +880 MB, 41.9 s | +76 MB, 0.06 s |
| PNG of 65 KB with 63 compressed iTXt chunks of a million characters | +489 MB | +488 MB | refused, +0 MB |
| The same text with 24 MP RGBA pixels and orientation 6 (1.5 MB) | +804 MB | +737 MB | refused, +0 MB |
| Largest accepted decode among the recheck's 71 files (PNG of 24,000,000 × 1 RGBA pixels) | not measured | +275 MB | +275 MB |

Across the 71 files no decode took more than 0.55 s of processor time. With two decodes at a time the worst case is about 0.55 GB of decoding, where 40 concurrent 50-megapixel WebP files could previously ask for tens of gigabytes. `tests/integration/test_upload_memory.py` measures the peak working set of the operating system in a fresh process and fails above 120 MB for a 24-megapixel JPEG, 200 MB for a 24-megapixel PNG, 420 MB for a 12-megapixel WebP, 120 MB and 10 s for a 10 MB EXIF block with the orientation tag, 120 MB for a PNG with seven compressed text chunks of a million characters, and 40 MB for refused headers and for 63 such chunks (bounds the committed decoder exceeds); further tests send eight uploads at once and find two processed at a time, two decoded images held at a time (the recheck counted 28), and `/v1/health` answering, and cancel half of twelve requests and find no third decode started beside the two (the closeout's own trace had found three).

**Model consistency** (`artifacts/slice-0.2.0/milestone_10_upload_consistency.json`, calibration and validation data only):

| Check | Result |
|---|---|
| The 451 stored calibration and validation photographs, uploaded as their stored bytes | 451 decode to exactly the pixels the evaluations used (the largest is 2916 pixels, below the 3072 at which reduction starts) |
| Orientation from the one tag against `ImageOps.exif_transpose` (`recheck2/identity.py`, rerun on the final tree; synthetic) | 352 images (sizes up to 3072 × 3072, orientations 1–8, 13 modes, JPEG, PNG and WebP): 0 differences from the committed decoder; the unit tests compare every orientation for the three formats |
| Stress test: the 388 calibration photographs reduced to 640 pixels through the same code (production reduces only above 3072 pixels, where no stored image is) | 384 of 388 decisions unchanged; top score changed by 0.007 on average, at most 0.072; 2 of 58 known photographs near a threshold went to Unknown and 1 was accepted instead; 1 of 170 lookalikes went to Unknown; no far-OOD image changed |

So every number the evaluations reported still describes the service for images of the evaluated size. A larger upload reaches the encoder through one more reduction; the encoder itself works at 224 pixels, and the stress test bounds how much a reduction can move a decision.

**Three sizes.** The *input dimensions* are those the file declares (after its orientation tag, width and height may swap); they decide acceptance: 24 megapixels at most, WebP 12. The *decoded dimensions* are those of the RGB pixels the pipeline receives: the input dimensions when the longer side is at most 3072 pixels (every stored calibration and validation photograph, the largest being 2916), otherwise reduced in proportion so that the longer side is at most 3072 (a JPEG to between 1536 and 3072, decoded at a reduced scale; other types to exactly 3072). The *model input* is fixed by the encoder's own transform (`timm` data configuration of `vit_small_patch14_dinov2.lvd142m` at 224): the shorter side resized to 224 pixels (bicubic, antialiased), a centre crop of 224 × 224 and ImageNet normalisation. So the model always sees 224 × 224 pixels of the central square, whatever the upload size; the reduction only changes the path by which a large upload reaches those pixels (Lanczos to at most 3072, then bicubic to 224, instead of bicubic straight to 224), and the 640-pixel stress test above bounds its effect from far beyond what production does. The `ask` command reduces like the API; collection and evaluation never reduce. One behaviour changes: a JPEG whose EXIF block has a malformed tag other than the orientation, which the committed decoder refused (`ImageOps.exif_transpose` raised `struct.error`), is now decoded and turned upright, in collection as well; no collection ran and no manifest changed.

**Logging (N3, N5).** Under `serve` every logger writes one ASCII JSON object per line through `interfaces/service_logging.py`, Python warnings included (their category and location, not their text, which can quote request values); local paths are shortened to paths inside the repository or the interpreter's folders (`<python>`, `<site-packages>`), the home and temporary folders are replaced whole (`<home>`, `<temp>`: a user's file names stay out), and any other absolute path, with spaces, on a network share, under any POSIX root, as a `file:` address or as `~user`, becomes `<path>`, folders of this machine being matched regardless of case on Windows; an exception is written as its type only; the access log, WebSocket handling and the multipart parser's messages are off; Pillow's warnings, which quote values from a file, are filtered, and every refused upload is logged as `upload refused` with its code and the kind or type of its cause, so a decoder failure stays visible without the file's content. `tests/integration/test_log_privacy.py` runs the logging configuration of `serve` in a fresh process, plants a value in the file name, the question, a header, a cookie, the query, the image's EXIF and comment, a malformed multipart body and an exception message, puts foreign home folders and the path forms the recheck found in a failure reason, and raises two warnings quoting the value during a request: every line parses as JSON, the expected events are there with their fields, and neither the value nor a local path appears. A real `serve` on the final tree, driven by the end-to-end run of §7 and by six large or hostile synthetic uploads carrying planted values in the file name, question, headers, cookie and query, wrote 11 lines to the standard error stream: all JSON, no planted value, no user name, no local path; the only other output is the address line on the standard output.

**Configuration.** A decoder refuses image types it cannot decode; `serve` checks the settings before loading anything; every command reports an invalid setting, a list setting that is not JSON included, as `error: invalid configuration: …` with exit code 2, naming the setting, without its value and without a traceback; `serve` reports any failure while loading the pipeline in a sentence with its type; WebSocket handling is off.

**Focused recheck of these corrections** (independent agent; its scripts and outputs stayed in the session's scratch folder, nothing written to the repository). It confirmed the header checks (every oversized PNG, JPEG and WebP header, and every attempt to defeat `webp_canvas_size`, refused at 0.0 to 2.8 MB), pixel identity (352 images, 0 differences), the reduction (204 images), the bound of two, its release on every failure path, the planted values kept out of the log and `openapi --check`. It found, most severe first, with what was done:

| # | Finding | Disposition |
|---|---|---|
| 1 | EXIF amplification (blocker for the memory claim; pre-existing): a 19 MB block cost 1.9 GB, a RATIONAL tag 42 s | Fixed: only the orientation tag is read (+76 MB, 0.07 s); tests in a fresh process |
| 2 | PNG text amplification (pre-existing): 488 MB for a 65 KB file, 737 MB with pixels; the probe held during the second opening | Fixed: the probe is released, intermediates closed, uploads with too much text refused before opening; tests |
| 3 | Python warnings printed as text with paths and source lines, beside the JSON log | Fixed: warnings are records of their category and location; tests and the real `serve` run |
| 4 | A list setting that is not JSON gave a traceback and exit 1 | Fixed: reported in a sentence, exit 2; tests |
| 5 | Decoding and recognition took the slot separately: up to 28 decoded images waited for recognition | Fixed: one slot per request from decoding to the end of recognition (2 held at most); test. The closeout's trace then found a cancelled request freeing its slot while its thread ran (3 decodes at once): fixed, the slot is kept until the thread finishes; test |
| 6 | Paths the redaction missed: spaces, case, other POSIX roots, WSL, `file:` addresses, forward-slash shares, `~user`, sibling folders, kept tails under home and temp | Fixed for every form listed; tests in the unit suite and in the log probe |
| 7 | JSON lines with characters outside ASCII became invalid on a legacy console | Fixed: ASCII JSON; test |
| 8 | Commands other than `serve` accept an image type no decoder supports (`validate-registry` exits 0) | Recorded for Milestone 11: harmless where nothing is decoded; `ask` and `serve` refuse in a sentence |
| 9 | An oversized WebP header answered 413 when WebP is not accepted | Fixed: 415; test |
| 10 | A WebP limit of 0 at `max_image_pixels=1` | Fixed: never below 1; test |
| 11 | The docstring and the API description said "reduced to fit" where a JPEG may come out at half to all of the limit; `/v1/limits` names neither the WebP limit nor the processing size | Wording fixed; the two fields recorded for Milestone 11 (an addition to the contract) |
| 12 | Plain-text lines of `serve` before it listens; an exception outside the caught types while loading would print a traceback | Any loading failure is now a sentence with its type (test); the operator sentences before listening stay plain text, and README says so |

**Verification of these corrections** (a second, narrower independent agent; read-only, synthetic inputs). It confirmed the memory and logging findings resolved: the five 19 MB EXIF files at +76 MB and 0.06 to 0.09 s, the text bombs refused at 0 MB, the largest accepted text at +38 MB, every warning in a fresh process written as JSON without its text, twelve settings cases in a sentence with exit 2, the bound of two under 50 concurrent requests and under cancellation, no harmful false positive of the redaction on the service's real messages, and ASCII lines on a cp1252 console. It reproduced six further defects, all fixed in the same tree except the third:

| # | Finding | Disposition |
|---|---|---|
| 1 | A 20 MB PNG of 1.4 million tiny text chunks passed the text limit and held a worker for 27 s (a JPEG of a million tiny segments: 5 s per 4 MB); pre-existing | Fixed: a PNG or JPEG whose header Pillow would walk in more than 65,536 steps is refused before opening, in 0.02 to 0.03 s, both walks bounded; tests |
| 2 | A request cancelled while its decoding failed returned the decoding's 400 instead of being cancelled | Fixed: the cancellation wins once the thread has finished; test |
| 3 | Under an anyio cancel scope, the wait for the thread re-receives the cancellation on every turn of the loop (CPU while the thread runs) | Not reachable under `serve` (no such scope around these endpoints); recorded for Milestone 11 with the inference deadline |
| 4 | Redaction let through names with commas, parentheses or apostrophes, `..` out of the repository, drive-less, drive-relative and glued drive paths, `dir:/home/…` | Fixed: a path runs to the end of its line, known folders match only whole, `..` tails are `<path>`; tests in the unit suite and the log probe. A single-segment POSIX path (`/carol`) and a space inside a path under the repository stay as they are |
| 5 | An orientation stored as 6.0 or 6/1 was not applied, where `exif_transpose` applies it | Fixed: looked up as Pillow does; 172 unusual orientation values, 0 differences; test |
| 6 | A `.env` file that is not UTF-8 gave a traceback | Fixed: a sentence, exit 2; test |

**CI of the correction commit.** `56b8654` failed GitHub Actions run #11 on Linux in one test (848 passed): `display_path` returned a Windows path whole on POSIX, where `Path` does not split at backslashes: a real defect of the kind these corrections address, since a log line on Linux would have carried a foreign path. The name is now taken with `PureWindowsPath`, which splits at both separators, a POSIX case was added to the test, and the full suite passed again on Windows (849 passed, 9 skipped). The fix is `2da6e7d`; GitHub Actions run #12 passed on it (849 passed, 9 skipped, coverage 89.82 %, `openapi --check` CURRENT, pip-audit clean).

**Demonstration check (2026-11-13, on `2da6e7d` and repeated on the final tree after the final recheck's fixes, with the same results).** The demonstration server of 2026-11-10 was no longer running; one `serve` was started and checked over HTTP with calibration photographs (checked against the manifest first): the four landmarks identified, each with the same decision and score whether uploaded as the stored JPEG, as PNG or as lossless WebP (Great Sphinx 0.979318, Mortuary Temple of Hatshepsut 0.93952, Great Temple of Abu Simbel 0.954504, Citadel of Qaitbay 0.899506); two lookalikes and one unrelated photograph `unknown` (`low_similarity`) with the answer abstained; three questions on the Sphinx photograph answered with citations that resolve and quotations verbatim in their passages, the opening hours reported as not stated by the sources (`question_unanswered`). The service logged its address and four start-up lines in JSON and nothing for the 35 requests.

**Final independent recheck (2026-11-13, of `56b8654` and `2da6e7d`; read-only, synthetic inputs).** Confirmed: no exception other than a refusal from the pre-scans on 3,000 mutated and 7 tiny files; 65,000 counted segments or chunks cost 0.12 to 0.38 s; an 18 MB camera JPEG with EXIF, a 200 KB colour profile and XMP accepted in 0.14 s; the orientation equal to the library's in 14 more cases; the bound of two under load and under every cancellation case, no slot leaked; no harmful false redaction on the service's messages; every configuration case in a sentence with exit 2. Findings and what was done:

| # | Severity | Finding | Disposition |
|---|---|---|---|
| 1 | High | The JPEG pre-scan stopped at an end-of-image marker and read lengths for markers that have none, where Pillow reads on: 20 MB files it counted as 1 to 329 steps cost 3.3 to 8.3 s before their refusal | Fixed: the pre-scan follows Pillow's own marker table; all four files refused before opening in 0.00 to 0.02 s; tests |
| 2 | High | Compressed colour profiles (`iCCP`) were not counted: 19,859 of them in a 20 MB PNG were accepted after 30 s | Fixed: counted with the text in one metadata limit (`UPLOAD_METADATA_LIMIT`, 8 MiB); refused in 0.03 s; one ordinary profile still accepted; tests |
| 3 | Low | A request cancelled while its work failed left that exception unretrieved; asyncio then logged it with its message | Fixed: retrieved before the cancellation is raised; test |
| 4 | Low | Redaction gaps: `C://Users/…`, a path after `>`, a first folder with a space (`/My Files/…`), a bare `\\server`, relative paths | `C://` and `>` fixed (tests); the others recorded for Milestone 11 |

Also recorded, pre-existing and unchanged: 16-bit greyscale PNGs decode white (Pillow clips mode `I;16`), in collection as well as uploads (Milestone 11 or later, with an owner decision, since it changes pixels). The recheck's run listed an interlaced RGBA PNG as undecodable; the committed decoder and the final one both decode it in a fresh process, so that outcome came from the memory pressure of its run (about 1 GB free), not from the code.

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
| 10 | Lint, types, import contracts and relevant tests pass | §9 | Met locally; GitHub Actions run #10 green for `5a9df91`; the run for the correction commit is recorded outside this report, which cannot name it |
| 11 | Relevant documentation is updated | README.md, ARCHITECTURE.md §7, DECISIONS.md (D-036, D-Q13, D-Q27, D-Q32, D-Q33), IMPLEMENTATION_STATUS.md, CLAUDE.md, this report | Met |
| 12 | No test/holdout contamination occurs | Only gallery and calibration images were read, each checked against the manifest first; no scoring command ran on test or holdout; evidence files unchanged (§11) | Met |

## 16. Open items for the owner

- D-036 stays Provisional and is carried into Milestone 11: serving reduced copies of the reference photographs, not serving `/docs` and writing no access log await the owner's confirmation.
- D-Q33 (threshold ties) is open with its cause established; D-Q13 (HEIC not accepted), D-Q27 (three-year limit for visitor information, unconfirmed) and D-Q32 (generated figures out of git unless approved) are unchanged; D-Q4, D-Q14, D-Q20, D-Q30 and D-Q31 were not answered.
- The human audits stay DELEGATED / PENDING (D-032); the regenerated answer package is the one to hand over.
- Milestone 11 has not been started; its plan is in IMPLEMENTATION_STATUS.md §7.
