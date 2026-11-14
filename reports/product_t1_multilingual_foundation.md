# Tourism product T1 — Multilingual foundation, four-language interface, Arabic right-to-left

**Date:** 2026-11-14.

**Product milestone:** T1 of T1–T8 (PRODUCT_SPEC.md). D-040 was accepted by the owner at the Git closeout with restrictions: restricted local development only; French, Spanish and Arabic are shown only as unreviewed drafts and are not approved for public tourism release.

**State:** implemented, tested and independently reviewed. Committed on `455145d` in the owner-authorized Git
closeout as `feat: add four-language tourism UI and Arabic RTL foundation`, and pushed. The GitHub Actions run of
that commit is verified after the push and reported outside this file, which the commit contains.

This is a product report. It creates no acceptance evidence for a research gate and moves no research status
(§12). Every number below comes from a command run in this session on the working tree of §2. The code that ran
is that working tree, recorded by its source snapshot (§9); `455145d` is only its base commit.

## 1. Preflight and Milestone 12 closeout

| Check | Result |
|---|---|
| Repository | `E:\Blitz Eye Of Ra`, remote `https://github.com/Valkyiri/Blitz-Eye-Of-Ra.git`, branch `main` |
| Milestone 12 | `HEAD` = `origin/main` = `455145d5af4d2dfefb6bd13dd4954b75bc07d8a8` (`feat: complete Eye of Ra reproducibility and engineering handover`). GitHub Actions run #15 succeeded: 956 passed, 11 skipped, coverage 90.13 %, every step successful |
| Working tree before T1 | Clean, apart from the untracked root file `tone 4 end-to-end vertical slice…` (4,916 bytes). T1 did not touch it (still 4,916 bytes) |

T1 started only after this check, as the brief required.

## 2. Files

**New.**

| Area | Files |
|---|---|
| Code | `src/eye_of_ra/domain/locales.py` (rules, standard library only), `src/eye_of_ra/adapters/locale_files.py` (fail-closed readers) |
| Catalogs | `src/eye_of_ra/interfaces/static/locales/en.json`, `fr.json`, `es.json`, `ar.json`; `landmarks.json` (French and Spanish names) |
| Tests | `tests/unit/test_locales.py`, `tests/integration/test_page_locales.py` |
| Documents | `PRODUCT_SPEC.md`, `PRODUCT_STATUS.md`, `LOCALIZATION.md`, this report, `reports/product_t1_source_snapshot.json` |

**Changed.**

| Area | Files |
|---|---|
| Page | `src/eye_of_ra/interfaces/static/app.js`, `index.html`, `app.css` |
| Serving | `src/eye_of_ra/interfaces/web_ui.py` (the locale route) |
| Packaging | `pyproject.toml` (package data `interfaces/static/locales/*`) |
| Tests | `tests/js/page_harness.js`, `tests/integration/test_demo_page_script.py`, `tests/integration/test_demo_ui.py` |
| Documents | `DECISIONS.md` (D-040, D-Q38 to D-Q45), `README.md`, `ARCHITECTURE.md`, `IMPLEMENTATION_STATUS.md`, `HANDOVER.md`, `CLAUDE.md` (repository map) |

**Not changed:** anything under `reports/` other than the two new files, `data/` or `contracts/`, any
`application/` module, and any `domain/` module other than the new `locales.py` (`git diff --stat 455145d`).

## 3. Roadmap

PRODUCT_SPEC.md §3 defines T1 to T8, each with its scope and measurable criteria. Four product checkpoints
follow: P1 after T2, P2 after T4, P3 after T6 and P4 (release) after T8. Every criterion target after T1 is a
proposal; the owner confirms it at the checkpoint before that milestone.

Status lives in two places:

- product status in PRODUCT_STATUS.md;
- research status in IMPLEMENTATION_STATUS.md, unchanged.

PRODUCT_SPEC.md §2 describes the tourist and business experiences. T1 builds no business feature.

## 4. Localization architecture

Details are in LOCALIZATION.md §1.

**Code.**

- **Rules:** `domain/locales.py`, standard library only, with:
  - the locales and their direction;
  - the CLDR plural categories;
  - `{name}` placeholders;
  - checks for markup, direction control characters and Unicode normal form C;
  - fallback to English;
  - `check_catalogs`.
- **Readers:** `adapters/locale_files.py`. A malformed file is an error, never an empty catalog.

**Catalogs.**

- One JSON catalog per locale, served from a fixed list at `/static/locales/{name}`.
- This route is outside the API contract. Any other name gets 404.
- English is the source catalog: it is, word for word, the page's own text.

**The page.**

- `t()` and `tParts()` place service and visitor values in `<bdi>`.
- `Intl` writes numbers, dates and plurals.
- The chosen language lives in the address only.

No framework, no new dependency, no build step.

## 5. Four-language completion

| | en | fr | es | ar |
|---|---|---|---|---|
| Keys | 221 | 221 | 221 | 221 |
| `check_catalogs` issues | 0 | 0 | 0 | 0 |
| Review state | source | draft | draft | draft |
| Version | 1.0.0 | 1.0.0 | 1.0.0 | 1.0.0 |

**Plurals.** Eight messages are plural: two forms in English, three in French and Spanish, six in Arabic.

**Errors.** Every error code of the API has a sentence in each catalog, plus `network`, `status`, `unreadable`
and `unknown` (a code the page does not know).

**Displayed values.** Every value the page words by key family has a text in all four languages, checked
against the domain's enumerations: `AnswerStatus`, `ClaimKind`, `Check`, `FactualSupport`, `UnknownReason`
and `ViewType`.

**Landmark names.** The names file (1.0.0, French and Spanish marked draft) holds the 4 landmarks, 4 sites and
4 regions of the service. Their ids are those of the registry.

## 6. Arabic right-to-left

### 6.1 What was built

**Direction.** The script sets `<html lang="ar" dir="rtl">` and resets both on a switch.

**Stylesheet.** It lays out by logical properties. A test checks that no physical left or right remains, with
one documented exception: the margin of a name written in the other script.

**Score meter.** It fills from the start of the line, and the threshold marker uses `inset-inline-start`.

**Mixed-direction text.**

- English quotations, attributions and English service values are marked `lang="en" dir="ltr"`.
- Arabic names are marked `lang="ar" dir="rtl"`.
- Service and visitor values inside a translated sentence are isolated with `<bdi>`.
- The visitor's question takes its direction from what was typed.

**Numbers.** They use `ar-EG`, with Arabic-Indic digits and the Arabic decimal separator.

**Typefaces.** The Arabic stack, with no letter spacing or capitals on Arabic text.

**The notice.** The research notice stays in English, word for word, with its draft translation beside it.

### 6.2 Browser check

The check ran in the in-app browser (Chromium) against one loopback `eye-of-ra serve` started on this tree. The
photographs were reduced copies (256 pixels) of two calibration-split photographs. No `test` or `holdout` image
was read. Because the browser pane was hidden, its screenshots were stale, so the results were read from the
live DOM, as at Milestone 10.

| Check | Result |
|---|---|
| `?lang=ar` opens | `lang="ar"`, `dir="rtl"`, Arabic title. Status "جاهز · يدعم ٤ معالم". Draft notice and English-status note visible. Measured numbers in Arabic-Indic digits |
| Identify (calibration photograph of the Sphinx) | Heading "أبو الهول" (`lang="ar"`). Pill "تم التعرّف · تطابق ضعيف" (the reduced copy was a weak match). Score "٠٫٨١". Five evidence cards. The name shown is the right one; this is not a measure of accuracy |
| Meter at 1280 px | Track 102–681 px; fill 213–680 px (anchored at the right, 81 % of the track); threshold marker at 283 px, 69 % from the right |
| Mirrored layout at 1280 px | Brand at the right (986–1194 px). Upload panel (step 1) at the right, result panel at the left. Name margin mirrored |
| Ask | Pill "إجابة مع تحفّظ". The question is shown in « ». Statements `lang="en" dir="ltr"`, computed direction ltr. Citation buttons labelled "اعرض الدليل V1". Callout "الإجابات بالإنجليزية" |
| Switch en → fr → es → ar | Name, score and pill change language. 12 citation buttons each time. Address `?lang=` follows. Draft notice only off English. Score 0.81, 0,81, 0,81, ٠٫٨١. `/v1` requests 5 before and 5 after (no new call). No horizontal overflow |
| Unknown (calibration photograph, unrelated scene) | "غير معروف", "لم يُتعرّف عليه". None of the eight English or Arabic names of the landmarks outside the collapsed block |
| Keyboard | Tab order: skip link, language selector, file input, Identify, (Use another photograph), question, Ask, chips. The selector takes focus and its label is "اللغة". Options carry `lang` |
| Phone width 375 px | No element outside the viewport in ar, fr, es and en |
| Console and requests | No console message. No request to another origin |

**After the review fixes** (§10), `?lang=ar` was opened again:

- the English notice is marked `lang="en"`, with its Arabic translation and the disclosure translation shown;
- the placeholders and the status are in Arabic;
- "Blitz" keeps its capitals and letter spacing;
- there is no overflow.

**Not checked:**

- a screen reader (DELEGATED / PENDING, PRODUCT_STATUS.md §5);
- Firefox and Safari;
- a person's reading of the Arabic layout;
- the native file chooser (the photographs were injected with `DataTransfer`);
- the full flow again after the review fixes. That flow is covered by the tests of §9.

## 7. Landmark identity

Names are looked up by the stable id that the service returns, and nothing else.

| Language | Name source |
|---|---|
| English | the registry (`name_en`) |
| Arabic | the registry (`name_ar`) |
| French, Spanish | `landmarks.json` |

The registry and the model inputs are unchanged.

The page tests run the same scenarios in all four languages and assert the following.

**Same in every language:**

- the same request (address, fields, image size, the name "photograph", the question);
- the same scores, read back from each language's digits;
- the same meter geometry;
- the same evidence ids, image addresses and links;
- the same citation labels;
- the same English answer sentences;
- the same highlighted card.

**Unknown photographs.** An unknown photograph is never named, in any language and in any of the names.

**Switching language:**

- en → ar → fr → es → en returns exactly the English state;
- no `/v1` request is made;
- a switch while a request is in flight does not bring back the replaced answer;
- out-of-order catalogs never override the latest choice.

## 8. Existing demonstration compatibility

**English is unchanged:**

- The English catalog is the page's own text.
- The Milestone 10 page tests (`test_demo_page_script.py`) pass. The only changes to them are the catalog
  request, now part of the expected requests, and the meter style key, `left` → `insetInlineStart`.
- The independent reviewer ran the same scenarios against `455145d`. The visible English output was identical,
  apart from that style key and one rounding edge case (§10, L1), which is fixed.

**The API is unchanged:** `openapi --check` → `CURRENT: contracts/openapi-v1.json matches the application (9 paths)`.

**Security restrictions are unchanged:**

- loopback-only `serve`;
- no external resource;
- text-only writes;
- no storage on the device;
- the content security policy.

The locale route sends `nosniff` and `no-cache` and refuses every other name and traversal attempt (tested).

## 9. Tests and checks

All checks ran on the final working tree.

| Check | Command | Result |
|---|---|---|
| Full suite with coverage | `.venv/Scripts/python.exe -m pytest --cov --cov-report=term-missing` | 1018 passed, 12 skipped (11 gated real-model tests, 1 symbolic-link test, as at Milestone 12) in 137.72 s; coverage 90.20 % (required 80 %) |
| Real-model tests | `EYE_OF_RA_RUN_MODEL_TESTS=1 HF_HUB_OFFLINE=1 … pytest` on the gated modules | 38 passed in 124.78 s (`test_demo_real`, `test_encoder_real`, `test_gate3_cli`, `test_pipeline_real`, `test_settings`; cached weights, `HF_HUB_OFFLINE=1`; calibration and validation images only) |
| Page and locale tests | `pytest tests/unit/test_locales.py tests/integration/test_page_locales.py tests/integration/test_demo_ui.py tests/integration/test_demo_page_script.py` | 90 passed (Node.js v24.19.0, ICU 78.3) |
| Lint, format | `ruff check .`, `ruff format --check .` | All checks passed; 230 files already formatted (this ruff version also checks Markdown files; the 230th is this report) |
| Types | `mypy` (strict) | Success: no issues found in 196 source files |
| Import contracts | `lint-imports` | 4 kept, 0 broken |
| API contract | `eye-of-ra openapi --check` | CURRENT (9 paths) |
| Lock file | `uv lock --check --offline` | Resolved 108 packages |
| Dependency audit | `python -m pip_audit` | No known vulnerabilities found (`eye-of-ra` itself skipped: not on PyPI) |
| Registry | `eye-of-ra validate-registry` | RESULT: OK |
| Manifest | `eye-of-ra validate-manifest data/manifests/slice-0.2.0/manifest.jsonl` | RESULT: OK (the known MAN-MIXED-VERSIONS warning) |
| Corpus | `eye-of-ra check-corpus --questions data/corpus/eval/questions-0.1.0.json` | RESULT: OK (205 chunks, 20 documents) |
| Gate 3 report | `gate3-report --check`; `--check-manifest reports/milestone_09_reproducibility.json` | CURRENT; CURRENT (10 files) |
| Evaluation inputs | `evaluation-inputs --check reports/milestone_09_evaluation_inputs.json` | SAME (`0c9a774c…`) |
| Answer audit package | `answer-audit-package --check` | CURRENT (`6f3f3976bda8`); audit DELEGATED / PENDING |
| Milestone 12 records | `source-snapshot --check reports/milestone_12_source_snapshot.json`; `release-manifest --check reports/milestone_12_release_manifest.json` | DIFFERENT, as expected: T1 changed `src/` and `tests/`. Neither record was overwritten; both belong to the Milestone 12 release |
| Wheel contents | `uv build --wheel --offline` in a disposable copy of the tree (nothing written to the repository) | `eye_of_ra-0.4.0.dev0-py3-none-any.whl` (pure Python, the same on Linux) contains `interfaces/static/locales/` `ar.json`, `en.json`, `es.json`, `fr.json` and `landmarks.json`. CI builds no wheel: there, `test_the_package_ships_the_translation_catalogs` checks the package-data patterns |
| T1 source snapshot | `eye-of-ra source-snapshot --out reports/product_t1_source_snapshot.json` | `3419be63a3721ffc93551860b34df7c2a39eb88fe80afc6952ab035745eb967c` (208 files under `src`, `tests`, `pyproject.toml`, `uv.lock`; base commit `455145d`, source matches it: False); `--check` → SAME |

**Coverage of the new code:** `domain/locales.py` 94.6 %, `adapters/locale_files.py` 97.6 %, `interfaces/web_ui.py` 94.9 %. The page script is covered by the Node.js scenarios, not by the coverage figure.

## 10. Independent review

A separate agent reviewed the uncommitted tree read-only. It was given the requirements and the file list, but
not this session's conclusions, and it covered the brief's ten areas. It ran the locale tests, the contract,
report and audit checks, and its own Node.js probes with delayed responses. It found:

- 0 Critical;
- 2 High;
- 5 Medium;
- 5 Low.

Every finding was checked against the code and fixed. Each fix has a test, except where noted.

| # | Finding | Fix | Test |
|---|---|---|---|
| H1 | Placeholders, status, upload hint and coverage line stayed English until the service answered, and stayed English for good if `/v1/limits` failed | `start()` draws every text in the chosen language before calling the service | Placeholders in the opened state of every language; `limits-unavailable-es`; `service-in-flight-ar` (held responses) |
| H2 | The factual-support result of every statement (`single_source`, `not_assessed`, …) was shown as an English value on French, Spanish and Arabic pages | `check.result_<value>` for the five `FactualSupport` values in all catalogs. The English texts equal what English showed before | Every value of six domain enumerations has a text. No English result word in French, Spanish or Arabic checks |
| M1 | The visitor's question was declared English, even when typed in Arabic | `<bdi>` with no `lang`: direction from the text | `arabic-question` |
| M2 | Switching language during a request redrew the result or answer being replaced | `begin()` forgets what it hides | `language-during-a-question` |
| M3 | Out-of-order catalogs (quick switches, or a switch during start) could leave the page in an older choice | A ticket in `useLocale`: only the latest choice is applied | `out-of-order-catalogs`, `language-during-start` |
| M4 | The research notice, which CLAUDE.md requires word for word, was replaced by an unreviewed translation | The notice stays in English, marked `lang="en"`. The draft translation is shown beside it. Recorded in D-040, PA-T1.7 and LOCALIZATION.md | Notice and translations in every language; `test_the_research_notice_is_shown_word_for_word` |
| M5 | Documents cited this report before it existed, and claimed the review was done | This report written; PRODUCT_STATUS.md updated after the fixes | — |
| L1 | Locale formatting could round a score just below the threshold up to the threshold, in English too | Round with `toFixed` as before T1, then write in the language's digits | `near-threshold-en` and `-ar` (0.59995 against 0.6 prints 0.5999) |
| L2 | The draft-names sentence was shown even when the names file failed | Shown only when the names are loaded | `names-unavailable-fr` |
| L3 | English service values (recognizer, passage section) were isolated but not marked English | `isolate(value, "en")` marks `lang="en" dir="ltr"` | Model id in the English-marked list |
| L4 | `html[lang="ar"] :not([lang="en"])` also stripped capitals from children of English containers ("Blitz") | `:not(:lang(en))` | Stylesheet test; seen in the browser |
| L5 | "الإعدادات المعتمدة" for "deployed settings" can read as "approved settings" | "الإعدادات المستخدمة". Still a draft, for the fluent reviewer | Catalog checks |

**Areas where the reviewer found nothing:**

- identity;
- citations;
- XSS and the route (traversal, encoded paths, `__proto__`, hostile service text);
- API compatibility;
- protected research components.

**Two catalog defects found while fixing.** Two of the new Arabic texts were not in Unicode normal form C.
`check_catalogs` refused them, and they were normalized.

**Regression efficacy (closeout, 2026-11-14).** The regression tests were written after the fixes. Whether they
catch the defects was then shown in a disposable copy; the repository was only read.

**Method.**

- The working tree was copied to a folder outside the repository, leaving out `.git`, `.venv`, the image store,
  `artifacts` and caches.
- The four page and locale test modules ran against the copy. `PYTHONPATH` pointed at the copy's `src`, and the
  import was checked to resolve there.
- Each code defect of the review was put back into the copy, one at a time, and the copy was restored after each.

**Results.** Script and result: `t1_mutation.py` and `t1_mutants/results.json` in the session's scratch folder,
outside git.

| Defect put back | Result | Tests that failed |
|---|---|---|
| none (the copy as is) | 90 passed | — |
| H1 texts before the service answers | 2 failed, 88 passed | `test_every_language_opens_in_its_own_words_and_direction`, `test_texts_shown_before_the_service_answers_are_in_the_chosen_language` |
| H2 factual-support results untranslated (keys removed) | 2 failed, 88 passed | `test_every_rule_check_result_is_worded_in_the_language`, `test_every_value_the_service_can_send_for_display_has_a_text` |
| M1 question declared English | 1 failed, 89 passed | `test_text_in_another_direction_is_marked_or_isolated` |
| M2 stale answer during a request | 1 failed, 89 passed | `test_a_language_change_during_a_question_does_not_bring_back_the_previous_answer` |
| M3 out-of-order catalogs | 1 failed, 89 passed | `test_only_the_latest_choice_of_language_is_applied` |
| M4 research notice translated | 2 failed, 88 passed | `test_the_research_notice_is_shown_word_for_word`, `test_every_language_opens_in_its_own_words_and_direction` |
| L1 rounding at the threshold | 1 failed, 89 passed | `test_a_score_just_below_the_threshold_is_printed_below_it_in_every_language` |
| L2 draft-names sentence without names | 1 failed, 89 passed | `test_without_the_names_file_the_page_does_not_claim_draft_names` |
| L3 English values unmarked | 1 failed, 89 passed | `test_text_in_another_direction_is_marked_or_isolated` |
| L4 Arabic rule reaching English | 1 failed, 89 passed | `test_the_stylesheet_lays_out_by_logical_direction` |
| restored | 90 passed | — |

**Coverage of the findings.** Every code finding is caught by at least one test. Two findings are not code, so
no test can catch them:

- L5 is a wording choice, left for the fluent reviewer.
- M5 concerned the documents.

**Limits.**

- The defects were reintroduced as the minimal reverse of each fix. Other ways of breaking the same behaviour
  are not covered by this experiment.
- The tests run the script in the Node.js stand-in, not in a browser.

## 11. Unverified translations and limitations

**Every French, Spanish and Arabic text and name is an AI-drafted, unreviewed translation.** The page says so,
and every file is marked `draft`. Human review by fluent speakers is PA-T1.9: DELEGATED / PENDING. The open
decisions are:

- D-Q38: Arabic register, digits and glossary;
- D-Q39: the review process for historical content;
- D-Q40: who owns the translations.

**What a catalog does not hold:**

- No catalog holds a historical statement.
- A landmark name is a display label, not a fact.

**Answering is English only.**

- Answers and source passages are English quotations.
- Questions are understood in English only.
- Nothing about French, Spanish or Arabic historical answering is claimed, validated or implemented: that is
  T2.

**Not verified:**

- a screen reader;
- browsers other than Chromium;
- the native file chooser and real drag and drop;
- a person's reading of the right-to-left layout;
- behaviour with a real tourist's photographs.

**Language choice:**

- The language is not remembered across visits: it lives in the address, and the page stores nothing.
- A visitor whose browser asks for an unsupported language gets English.

## 12. Research statuses (unchanged)

- Gate 3 NOT PASSED;
- AC-1 partly met;
- AC-4 not met;
- AC-10, AC-11, AC-12 and AC-14 DELEGATED / PENDING;
- Gate B OPEN;
- Gate 2's independent evaluation OPEN;
- human audits PENDING;
- AC-15 PENDING (D-Q35);
- AC-16 NOT MET (D-Q31);
- AC-18 NOT MET;
- NFR-3 NOT MET;
- container BLOCKED / NOT VERIFIED;
- upstream model provenance NOT VERIFIED (D-Q36);
- Gate 4 NOT PASSED.

**What T1 did not change:**

- the encoder, its weights, thresholds, similarity scoring or calibration;
- frozen manifests, the test split or the holdout;
- the evaluation ledger, the preregistration or any historical report;
- retrieval or answer generation.

T1 read no `test` or `holdout` image and ran no reserved evaluation. D-Q4, D-Q14, D-Q20, D-Q30 and D-Q31 were
not answered. D-040 is accepted with restrictions (local development only, drafts not approved for public release); D-Q38 to D-Q45 are open and none is approved.

## 13. Git status

The owner authorized the T1 Git closeout on 2026-11-14.

**The commit.**

- Parent `455145d` (= `origin/main` before the push).
- Message `feat: add four-language tourism UI and Arabic RTL foundation`.
- Staged by explicit path: the files of §2, 28 in all.
- Pushed normally to `origin/main`: no amend, no force-push, no tag.

**Left out:** the untracked file `tone 4 end-to-end vertical slice…` (4,916 bytes), untouched.

The commit hash and the CI run are reported in the closeout, because this file is part of the commit.

## 14. Readiness for the T1 commit

**State at the commit:**

- all checks of §9 are green;
- the review findings are fixed, and the regression tests are shown to catch them (§10);
- the API contract and the research records are unchanged.

**The owner's decision D-040 (closeout).**

- Restricted local development only.
- The French, Spanish and Arabic drafts may be committed and shown locally when identified as unreviewed.
- They are not approved for public tourism release.

T1 is an engineering localization foundation, not a production-ready tourism product.

PA-T1.9 (human review of the translations) remains DELEGATED / PENDING and does not block the commit. It does
block any claim that a translation is reviewed.

## 15. Prerequisites for T2 (multilingual grounded answers)

1. **Owner decisions.**
   - D-Q41: the multilingual retrieval method.
   - D-Q39: whether and how a translated statement may be shown.
   - D-Q40: who reviews.
   - D-Q38: Arabic register and glossary.
2. **Sources.** Licensed, provenanced French, Spanish and Arabic sources under D-018 and D-Q21, collected only
   with the owner's go-ahead, with their own corpus version.
3. **Development question sets.** One per language, written or reviewed by fluent speakers who did not build
   the system. `val` and `calib` only, never `test` or `holdout`.
4. **Evaluation per language.** Retrieval and answers measured per language (PRODUCT_SPEC.md §3, T2) before any
   claim. English retrieval scoring is unchanged unless evaluated.
5. **No new models without permission.** No language model, translation model or cross-lingual encoder is
   downloaded or added without explicit permission and an ablation.
