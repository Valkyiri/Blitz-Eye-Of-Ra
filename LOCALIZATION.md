# Blitz: Eye of Ra — Localization

Interface languages of the tourism product (T1, D-040: approved by the owner only for restricted local development; French, Spanish and Arabic are unreviewed drafts, not approved for public tourism release). This document has three parts: the architecture of
the localization layer, the language catalog, and the guide to testing right-to-left layout. The product
roadmap is in [PRODUCT_SPEC.md](PRODUCT_SPEC.md).

**Scope of T1.** The words of the interface are localized. The knowledge is not. Answers and source passages
are quoted in English from English sources and are never translated. Questions are understood in English only.
Multilingual questions and answers are T2 (PRODUCT_SPEC.md §5).

## 1. Architecture

### 1.1 Where each part lives

| Part | File | Role |
|---|---|---|
| Rules | `src/eye_of_ra/domain/locales.py` (standard library only) | `Locale` (en, fr, es, ar); direction; CLDR plural categories; placeholder, key and version patterns; `parse_locale`, `resolve`, `fallback_chain`; `check_catalog` / `check_catalogs` |
| Files | `src/eye_of_ra/adapters/locale_files.py` | Fail-closed readers: `read_catalog`, `read_catalogs`, `read_landmark_names`. A file that is not a well-formed catalog is an error, never an empty catalog |
| Catalogs | `src/eye_of_ra/interfaces/static/locales/{en,fr,es,ar}.json` | One per locale: `format`, `locale`, `version`, `direction`, `intl_locale`, `native_name`, `review` (`source`, `draft` or `reviewed`), `messages` |
| Landmark names | `src/eye_of_ra/interfaces/static/locales/landmarks.json` | French and Spanish display names keyed by the stable `lm_*`, `site_*` and `reg_*` ids of `data/landmarks.json`, with their own version and review state |
| Serving | `src/eye_of_ra/interfaces/web_ui.py` | `GET /static/locales/{name}` from a fixed list (`LOCALE_FILES`), as `application/json; charset=utf-8`; anything else is 404. Not part of the OpenAPI contract |
| Use | `src/eye_of_ra/interfaces/static/app.js` | Loads the English catalog, then the chosen one; `t(key, params)` for text; `tParts` isolates service and visitor values with `<bdi>` |
| Static text | `src/eye_of_ra/interfaces/static/index.html` | Every static text carries `data-i18n="key"`; translated attributes use `data-i18n-attr="aria-label=key;alt=key"`. The English catalog is, word for word, the page's own text |

The research registry (`data/landmarks.json`) is not changed. It keeps the English and Arabic names that the
API already returns. The French and Spanish names live beside the page, so a translation can never change an
identity, a score or a model input.

### 1.2 Keys, versions and fallback

**Keys** are dotted lower-case words, grouped by part of the page:

- page and service: `page.*`, `language.*`, `service.*`, `notice.*`, `network.*` (offline note, T3);
- the three steps and their navigation: `journey.*` (T3), `upload.*`, `result.*`, `unknown.*`, `score.*`,
  `ask.*`, `answer.*`, `request.*` (cancel, try again, time-out, stopped; T3);
- statements and their checks: `claim.*`, `check.*`;
- evidence: `evidence.*`, `card.*`, `view.*`;
- discovery and the itinerary (T4): `discover.*`, `itinerary.*`, `kind.*` (the kinds of monument the service
  can recognise, keyed by the registry's kind with `_` for spaces and hyphens);
- the disclosure section and footer: `about.*`, `versions.*`, `footer.*`;
- formats and errors: `format.*`, `error.<API code>`.

A key is never reused for a different meaning. When the meaning of a text changes, the key changes.

**Versions.** Each catalog and the names file carry a `MAJOR.MINOR.PATCH` version:

- added keys raise the minor number;
- reworded texts raise the patch number;
- removed or re-meant keys raise the major number.

**Fallback** goes from the locale to English (`fallback_chain`). A missing key is a defect that the test suite
refuses. The fallback only keeps the page readable:

- **A catalog cannot be loaded:** the page stays in English and says so (`page.text_unavailable`).
- **No catalog can be loaded at all:** the page shows its own English notice (`page.texts_missing`), sends
  nothing to the service and accepts no photograph. A key is never shown in place of a sentence.

### 1.3 Placeholders, plurals, numbers and dates

- **Placeholders** are written `{name}`. Every translation of a message has exactly the placeholders of the
  English text. In a plural form, `{count}` may be left out where the language says the number in words.
- **Plurals** use the CLDR cardinal categories, and every plural message gives all the categories its
  language needs. The page chooses with `Intl.PluralRules`.

  | Language | Categories |
  |---|---|
  | English | one, other |
  | French | one, many, other |
  | Spanish | one, many, other |
  | Arabic | zero, one, two, few, many, other |

  Eight messages are plural.
- **Numbers** are written with `Intl.NumberFormat` of the catalog's `intl_locale`, without grouping. Arabic
  uses `ar-EG`: Arabic-Indic digits (٠–٩) and the Arabic decimal separator (٫). A score is the same number in
  every language; only its writing changes.
- **Dates.** A source's ISO date is written long-form in French, Spanish and Arabic. English keeps the ISO
  date, as before T1.

### 1.4 Rules every text follows

`check_catalog` refuses:

- markup or character references;
- bidirectional embedding or isolate controls (U+202A–U+202E, U+2066–U+2069);
- text not in Unicode normal form C;
- a stray brace;
- a missing or unknown key;
- a text where English has plural forms, or the reverse;
- a wrong direction or version.

Direction is set by the page's markup (`dir`, `<bdi>`), never hidden in a translation. A catalog holds no
historical statement, address or markup; the tests check this.

### 1.5 How the language reaches the page

1. **Choosing.** The first supported language wins:
   - `?lang=` in the address;
   - then the browser's languages, by primary subtag (`fr-CA` gives `fr`; `es-419` gives `es`);
   - then English.

   Anything else (an unknown code, script, `__proto__`) is ignored.
2. **Remembering.** The choice is kept in the address only (`history.replaceState`). Nothing is stored on the
   device. The page script may not use `localStorage` or `sessionStorage`.
3. **Switching.** Changing the language redraws everything from what the service already returned:
   - the decision, the answer, the evidence, an error and a refused file;
   - the highlighted citation.

   No `/v1` request is made. The landmark, the score, the evidence ids, the citation labels and the answer
   sentences do not change. A result or answer that is being replaced by a request in flight is not drawn
   again. Only the latest choice is applied: a catalog that arrives after the visitor chose another language
   changes nothing.
4. **Errors.** In English the page shows the service's own sentence, as before T1. In other languages it shows
   the catalog's sentence for the error code (`error.<code>`), and `error.unknown` with the code for a code it
   does not know.
5. **The API** is unchanged: no route, response model or error code was added or changed by T1.

### 1.6 Changing or adding a text

1. **Change the English text.** Edit `en.json` and, when the text is in `index.html`, the element with that
   `data-i18n` key: the test suite requires both to match.
2. **Change every other catalog.** Edit the same key in `fr.json`, `es.json` and `ar.json`. Keep the
   placeholders, give every plural category, and set `review` to `draft` unless a fluent reviewer approved the
   change (D-Q40).
3. **Raise the versions** (§1.2).
4. **Run the tests** of §3.2.

### 1.7 Questions in another language (tourism product T2, D-041)

The interface words come from the catalogs; questions are read with a second file,
`data/multilingual/question_lexicon.json` (version 0.3.0, every language `draft`). It lists, per language:

- the phrasings of each question type (what it is, an overview, when it was built, who built it, where it is,
  opening hours, whether it is open, the ticket price, how to get there);
- the words of the dimensions (height, length, width, size, weight) and of the seven days;
- filler words that cannot change what is asked (articles, pronouns, *please*, *this monument*; never a noun
  such as *photo*, *statue*, *place* or *site*, a preposition such as *for*, a season or tense word, or Arabic
  *day*);
- interrogatives (*quel*, *cuál*, *ما*): fillers, except in the yes-or-no question *is it open*;
- words understood only in one question type (`intent_fillers`: tense words for build date and builder, ticket
  nouns with a price word);
- words that join two questions or two subjects (*et*, *y*, و), determiners before a common noun (*les*, *un*,
  *una*: *un sphinx* is not the Great Sphinx) and demonstratives (*ce*, *esta*, هذا: *ce lundi* is one date),
  written with their accents (Spanish *está* is not *esta*);
- phrasings outside the closed list made of understood words (`refused`: *d'où*, *por qué*);
- for Arabic, conjunctions joined to any word (و, ف); the article is never a prefix, so a phrasing with the
  article lists it (`السعر`);
- localized landmark names, keyed by registry id.

Every field is read fail-closed: an unknown or retired field (such as the former `plural_determiners`) is an
error, and the lexicon check reports an English starter that is also a word of the language (a Spanish question
beginning *Describe* would otherwise be read as English).

A question is answered only when exactly one type matches and every word is understood; it is then answered with
that type's English question by the unchanged English pipeline (`domain/question_language.py`). The rest is
refused with a localized explanation (`question.*` keys). Matching folds case, Latin accents, Arabic diacritics,
tatweel and letter variants, and splits apostrophes and hyphens; the question itself is shown as the visitor
wrote it, marked with the language it was read in.

To add a phrasing: add it to the type in the lexicon, raise the lexicon's version, run
`tests/unit/test_question_language.py` (every development case and every example question of the page must still
be read as expected), and keep the language `draft` until a fluent reviewer has approved it (D-Q40).

### 1.8 Adding a language

Adding a language is a product decision (D-Q38 for Arabic sets the pattern). It touches these places:

1. **Rules:** a `Locale` member with its direction and plural categories in `domain/locales.py`.
2. **Files:** a catalog `xx.json` and its name in `web_ui.LOCALE_FILES`, then an `<option lang="xx">` named
   in its own language in `index.html`.
3. **Page script:** the code in `LOCALES` in `app.js`.
4. **Names:** if the language should show landmark names, add them to `landmarks.json` and to `NAME_LOCALES`.
5. **Tests:** `check_catalogs` must return no issue, and the scenarios of `tests/integration/test_page_locales.py`
   must run in the new language.

### 1.9 The phone page (tourism product T3, D-042)

T3 added 24 keys to every catalog (version 1.2.0); the French, Spanish and Arabic ones are drafts like the rest.

- **What they name:** the camera button and its note (`upload.camera`, `upload.camera_note`), the drop zone on a
  touch screen (`upload.choose_device`), the step links (`journey.*`, with their numbers written in each
  language's digits), Cancel, Try again, the time-out and the stopped states (`request.*`), the offline note
  (`network.offline`), the answer's heading (`answer.title`), and the landmark profile: its actions, its facts
  and its technical details (`result.read_sources`, `result.ask_question`, `result.start_over`,
  `result.profile_*`, `result.match_title`, `result.technical*`).
- **No history in a catalog.** The profile's facts are counts and states from the service's catalogue
  (reference photographs, text sources, whether the labels were audited), never a historical statement.
- **States are drawn again in the new language.** A stopped request, a time-out, the offline note and the
  profile are kept as keys and redrawn when the language changes, like every other text; no request is sent.
- **Numbers and identifiers.** Counts use the language's digits; a landmark or site identifier is shown in its
  Latin form, isolated (`<bdi lang="en">`) in another language.

### 1.10 Discovery and the itinerary (tourism product T4, D-043)

T4 added 66 keys to every catalog (version 1.3.0; 58, then 8 more with the review fixes); the French, Spanish and Arabic ones are drafts like the rest.

- **What they name:** the search field and the two filters, the count of landmarks shown and the message when a
  query matches several landmarks or none (`discover.*`), the location lines and their source, the note that
  replaces a map, the itinerary and its controls and announcements (`itinerary.*`), and the four kinds of
  monument of the served landmarks (`kind.*`; a kind without a text stays the registry's English, isolated).
- **Nothing overstated.** Every language says "approximate", says the location comes from one source not
  checked against a second, says the itinerary is a planned sequence and not a route, and says opening hours,
  prices and access are not verified. No text names a distance, a direction, a travel time, an hour or a price.
- **Values stay values.** Coordinates use the language's digits with two decimal places and the hemisphere
  in words (°N and °E in Latin languages, شمالًا and شرقًا in Arabic); the source's publisher stays as
  written, isolated in another language. A query the visitor typed is isolated (`<bdi>`) inside a sentence.
- **Announcements belong to their language.** An itinerary announcement is cleared when the language changes;
  the lists, the query, the filters and the stops are kept and redrawn.
- **A control's name starts with its visible label** ("Move up: Great Sphinx of Giza"), so that speech input
  finds it (WCAG 2.5.3); French and Spanish put their no-break space or nothing before the colon as usual.
- **Words chosen not to suggest navigation.** French says "programme de visites" (not "itinéraire", which
  map applications use for directions) and "aucun guidage"; Spanish "indicaciones"; Arabic says الإحداثيات for
  coordinates and الخدمة for the service, never الموقع alone, which also means "the website".

### 1.11 The partner portal (tourism product T5, D-044)

The partner page (`/portal`) has its own catalogs, `static/locales/portal/{en,fr,es,ar}.json` (version 1.0.0,
154 keys each), read by the same rules (`check_catalogs`) and checked by `eye-of-ra check-locales`. English
is the source; French, Spanish and Arabic are drafts, shown with the draft notice, and Arabic is laid out
right to left. The tourist catalogs gained only six error sentences for the portal's error codes (version
1.4.0, 341 keys).

- **Honest words.** Every language says the portal is for development, that its organisations and people
  are fictional, that the sign-in is a development token and not production authentication, that nobody is
  invited and no e-mail is sent, and that only the platform adds people to an organisation.
- **Business text stays the business's.** An itinerary's note is labelled as written by the organisation,
  never as a cited source; nothing historical is written by the portal or its catalogs.
- **Values stay values.** Identifiers (`org_…`, `usr_…`), slugs, field names in the audit log and the time of
  a record stay as the service sends them, left to right; roles and statuses are translated.

### 1.12 The guest guide (tourism product T6, D-045)

The guest guide page (`/guide`) has its own catalogs, `static/locales/guide/{en,fr,es,ar}.json` (version
1.0.1, 45 keys each), checked by `eye-of-ra check-locales` like the others. English is the source; French,
Spanish and Arabic are drafts, shown with the draft notice; Arabic is right to left with Arabic-Indic digits.
The portal catalogs moved to 1.1.0 (guide decisions, QR codes, figures), and to 1.1.1 with the guide catalogs' 1.0.1 at the T6 final review (figures are now deleted within an hour while the service runs: the deletion sentence was reworded in every language, the French, Spanish and Arabic ones as drafts); the tourist catalogs to 1.5.0 (one
error sentence, `guide_unavailable`). T7 moved the tourist catalogs to 1.6.0: one error sentence, `not_ready`
(readiness, `/v1/ready`), the French, Spanish and Arabic ones as drafts.

- **A consent notice, not a promise.** The counting notice says what would be counted, what is never
  collected, that reports never show a total below 10 and that someone who sends events could still work out
  a smaller one, when figures stop being shown and are deleted, and that it is an unreviewed development
  draft (no lawyer, no fluent reader). It is shown only when its texts loaded.
- **Business text stays the business's.** The organisation's name, label, title and note are isolated and
  labelled as written by the organisation, never a cited source; the order of places is not a route.
- **Names start with the visible words.** Every control's accessible name begins with its visible text, in
  every language (WCAG 2.5.3, tested).
- **Figures are values on the partner page.** The partner page shows figures, their days and totals as the
  service sends them (Western digits, ISO dates), as T5's values are; the guest page uses the language's
  digits.

## 2. Language catalog

| | English | French | Spanish | Arabic |
|---|---|---|---|---|
| Tag · native name | `en` · English | `fr` · Français | `es` · Español | `ar` · العربية |
| Direction | ltr | ltr | ltr | **rtl** |
| `intl_locale` (numbers, dates, plurals) | `en` | `fr` | `es` | `ar-EG` (Arabic-Indic digits) |
| Catalog version · keys | 1.3.0 · 335 | 1.3.0 · 335 | 1.3.0 · 335 | 1.3.0 · 335 |
| Review state | `source` | `draft`: made with an AI assistant, not reviewed | `draft`: as French | `draft`: as French |
| Landmark names | registry (`name_en`) | `landmarks.json` 1.0.0, draft | `landmarks.json` 1.0.0, draft | registry (`name_ar`) |
| Conventions | the page's own words | vous; no-break space before `: ; ? !` and inside « »; typographic apostrophe | tú; opening ¿ before a question; « » around a quoted question; accents kept | Modern Standard Arabic (provisional, D-Q38); Arabic comma ، and question mark ؟; « » quotation marks |
| Typeface | system sans and serif | as English | as English | `--arabic`: Segoe UI, Noto Naskh Arabic, Geeza Pro, Tahoma. No letter spacing or capitals |

**What stays English in every language:**

- **The research notice.** It is shown in English, word for word and marked `lang="en" dir="ltr"`, under the
  masthead and in the disclosure section. In another language its draft translation follows it.
- **Research statuses.** The list of recorded research statuses is shown exactly as recorded, marked
  `lang="en" dir="ltr"`, with a localized note saying so.
- **The brand.** "Blitz: Eye of Ra" is a name and stays as written.
- **Answers and passages.** They are English quotations, marked `lang="en" dir="ltr"`.
- **Example questions.** They send their English question; the button shows the translated label.

**Review states.** Every French, Spanish and Arabic text is a draft and the page says so. Moving a catalog or
the names file to `reviewed` needs a fluent reviewer named in the review record. That is PA-T1.9, DELEGATED /
PENDING, and the process is open (D-Q39, D-Q40). An agent never sets `reviewed`.

## 3. Right-to-left testing guide

### 3.1 What right-to-left must do

- `<html lang="ar" dir="rtl">`, set by the script with the catalog. Switching back to a left-to-right language
  resets both.
- **Layout mirrors through logical properties:**
  - `margin-inline`, `padding-inline` and `inset-inline-start`;
  - `border-inline-start`, `text-align: end` and `match-parent`.

  The stylesheet has no physical left or right, except the margins of a name in the other script in the list
  of landmarks. That name sits at its physical side, and `html[dir="rtl"]` mirrors it.
- **The score meter** fills from the start of the line (the right in Arabic). Its threshold marker uses
  `inset-inline-start`, and its gradient is mirrored.
- **Mixed-direction text:**
  - English quotations, attributions and the English landmark name are marked `lang="en" dir="ltr"`;
  - Arabic names are marked `lang="ar" dir="rtl"` in every language;
  - service and visitor values inside a translated sentence (file name, site, region, license, address host)
    are isolated with `<bdi>`; English values of the service (model id, recognizer, passage section) are
    isolated and marked `lang="en" dir="ltr"`;
  - the visitor's question is isolated with `<bdi>` and takes its direction from what was typed; it is not
    declared English, because a visitor may type it in Arabic;
  - the question field uses `dir="auto"`.
- **Latin addresses** (`/v1/openapi.json`, source links) keep left-to-right order.
- **Keyboard and screen readers.** The language selector is a native `<select>` with a visible `<label>`, and
  each option carries its own `lang`. Focus is not moved by a language change. Translated `aria-label`, `alt`
  and `placeholder` attributes come from the catalog. The draft notice is `role="note"`.

### 3.2 Automated checks

**Run all of them:**

```bash
uv run pytest tests/unit/test_locales.py tests/integration/test_page_locales.py tests/integration/test_demo_ui.py tests/integration/test_demo_page_script.py tests/integration/test_page_mobile.py
```

```bash
uv run eye-of-ra check-locales
```

**What each covers:**

- **`tests/unit/test_locales.py`:** catalog rules and completeness; French and Spanish letters; Arabic script
  and punctuation; error codes; key use; the English text of the page; the names file.
- **`tests/integration/test_page_locales.py`** runs `app.js` unmodified in Node.js with the shipped catalogs.
  It checks:
  - every language and direction;
  - language choice and fallback, including a missing catalog and no catalog at all;
  - switching with no stale text and no `/v1` request, during a request in flight, and with catalogs that
    arrive out of order;
  - texts shown before the service answers, and every rule-check result, in the chosen language;
  - identity, score, evidence and citations in every language;
  - unknown photographs never named;
  - localized errors;
  - mixed-direction marks and isolation;
  - hostile text in Arabic;
  - Arabic-Indic digits and long-form dates.
- **`tests/integration/test_demo_ui.py`:**
  - the locale routes, packaging and the language selector;
  - catalogs without addresses or markup;
  - the stylesheet's logical-direction rule.
- **`tests/integration/test_page_mobile.py`** (T3): camera input, cancel, try again and time-out, offline,
  focus, the landmark profile in four languages (Arabic included), and the stylesheet's touch-target rules.
- **`tests/integration/test_page_discovery.py`** (T4): search with folding and ambiguity, filters, the
  itinerary (add, move, remove, clear, at most 20 stops, each landmark once) with its focus and announcements,
  language switching during editing (Arabic included), offline sources, hostile text and unsafe addresses.
- **`eye-of-ra check-locales`** (T3, also a CI step): the four catalogs, the localized landmark names and the
  question lexicon, fail-closed.
- **`tests/js/layout_probe.js`** (T3, in a browser, not in the suite): horizontal overflow, clipped controls,
  touch targets and text contrast at the width, language and state the page is in.

### 3.3 Manual browser check (for each release of the page)

1. **Start one loopback server:** `eye-of-ra serve`. Use `val`, `calib` or your own photographs only, never
   `test` or `holdout`. Screenshots stay outside git.
2. **Open `/?lang=ar` at a wide and at a narrow width.** Check:
   - the masthead, the steps and the cards read from the right;
   - the selector shows العربية;
   - the draft notice and the note on English statuses are visible.
3. **Identify a supported landmark.** Check:
   - the Arabic name is the heading, with the English name below it;
   - the score uses Arabic-Indic digits;
   - the meter fills from the right, and the threshold marker sits at the same proportion from the right.
4. **Ask a question.** Check:
   - the English question is shown inside « » without breaking the sentence around it;
   - statements and passages read left to right;
   - citation buttons follow their sentence, and focus moves to the cited card.
5. **Switch to English, then French, without reloading.** Check:
   - the direction flips;
   - nothing of the previous language remains;
   - the address shows `?lang=`;
   - no new recognition request appears in the network panel.
6. **Use the keyboard only.** Tab through the selector, the file input, the buttons, the citations and the
   evidence links. The focus ring must stay visible in both directions.
7. **Try an unknown photograph.** "غير معروف" is shown, with no name outside the collapsed candidate list.
8. **At 320, 375 and 430 CSS pixels** (T3), in each language, run `layoutProbe()` from `tests/js/layout_probe.js`
   at the opening, after an identification and an answer, and for an unknown photograph: `overflow` 0 and empty
   `small`, `clipped` and `lowContrast`.
9. **Explore and plan** (T4), in each language: add every landmark to the itinerary, show every landmark's
   sources, reorder with the keyboard (Enter on "Move up" or "Move down": the focus stays on the moved stop's
   button and the change is announced), switch language while stops are listed (they stay, in order), and
   run `layoutProbe()` at 320, 375, 430, 768 and 1280 CSS pixels.

The T1 report records the results of this check: reports/product_t1_multilingual_foundation.md.
