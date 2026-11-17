// Blitz: Eye of Ra demonstration page.
//
// Everything shown comes from the v1 API of the same origin: /v1/limits, /v1/version, /v1/landmarks,
// /v1/identify and /v1/ask. Text from the service (names, passages, attributions, notices) is untrusted data:
// it is only ever placed in the page as text, never as markup, and only http(s) addresses become links.
//
// The words of the page come from one place: the translation catalogs in /static/locales (English is the
// source; French, Spanish and Arabic are checked against it by the test suite). A catalog never holds a
// historical statement: answers and source passages are quoted from their sources, in English, and are marked
// as English text. Changing the language re-renders what is shown from what the service returned; the
// landmark, the scores, the decision and the citations do not change. The chosen language lives in the
// address (?lang=); nothing is stored on the device.
//
// Phones (tourism product T3): a photograph is taken through the file input (its capture hint hands over to
// the device's own camera application; the page never opens a camera itself), a request can be cancelled, a
// failed request can be tried again with the same photograph and question, a stalled connection ends after
// CLIENT_TIMEOUT_MS, the page says when the device is offline, and the focus never stays on a control that
// has just been disabled or hidden.
//
// Discovery and itinerary (tourism product T4): the supported landmarks are searched and filtered in the
// page, grouped by region from north to south by the latitude one cited source records, and a visitor may
// keep an ordered list of the ones to visit. No map is drawn (no provider is approved, and no location is
// cross-checked), no distance, route or travel time is computed, nothing is stored on the device and the
// device's location is never asked for. A landmark's sources are fetched only when the visitor asks. The
// catalogue is read into plain, typed entries once, so that a malformed field cannot stop the page; the focus
// survives every redraw of the lists; and a screen reader hears what changed once, in the page's language.
"use strict";

(() => {
  const byId = (id) => document.getElementById(id);

  const ui = {
    service: byId("service-status"),
    language: byId("language-select"),
    languageDraft: byId("language-draft"),
    metaDescription: byId("meta-description"),
    dropzone: byId("dropzone"),
    fileInput: byId("file-input"),
    cameraInput: byId("camera-input"),
    offlineNote: byId("offline-note"),
    journey: ["journey-photo", "journey-result", "journey-ask"].map(byId),
    resultTitle: byId("result-title"),
    resultCancel: byId("result-cancel"),
    resultRetry: byId("result-retry"),
    answerTitle: byId("answer-title"),
    answerCancel: byId("answer-cancel"),
    answerRetry: byId("answer-retry"),
    discoverForm: byId("discover-form"),
    discoverQuery: byId("discover-query"),
    discoverRegion: byId("discover-region"),
    discoverKind: byId("discover-kind"),
    discoverCount: byId("discover-count"),
    discoverStatus: byId("discover-status"),
    discoverEmpty: byId("discover-empty"),
    discoverFull: byId("discover-full"),
    discoverResults: byId("discover-results"),
    itineraryTitle: byId("itinerary-title"),
    itineraryList: byId("itinerary-list"),
    itineraryEmpty: byId("itinerary-empty"),
    itineraryStatus: byId("itinerary-status"),
    itineraryClear: byId("itinerary-clear"),
    itineraryUndo: byId("itinerary-undo"),
    uploadHint: byId("upload-hint"),
    preview: byId("preview"),
    previewImage: byId("preview-image"),
    previewCaption: byId("preview-caption"),
    uploadError: byId("upload-error"),
    privacyNote: byId("privacy-note"),
    identifyButton: byId("identify-button"),
    resetButton: byId("reset-button"),
    result: byId("result"),
    resultPlaceholder: byId("result-placeholder"),
    resultLoading: byId("result-loading"),
    resultError: byId("result-error"),
    resultBody: byId("result-body"),
    askForm: byId("ask-form"),
    questionInput: byId("question-input"),
    askButton: byId("ask-button"),
    questionHint: byId("question-hint"),
    suggestions: byId("suggestions"),
    answer: byId("answer"),
    answerPlaceholder: byId("answer-placeholder"),
    answerLoading: byId("answer-loading"),
    answerError: byId("answer-error"),
    answerBody: byId("answer-body"),
    evidencePlaceholder: byId("evidence-placeholder"),
    evidenceBody: byId("evidence-body"),
    visualGroup: byId("visual-group"),
    visualList: byId("visual-list"),
    textGroup: byId("text-group"),
    textList: byId("text-list"),
    coverageSummary: byId("coverage-summary"),
    coverageList: byId("coverage-list"),
    versions: byId("versions"),
    statusesNote: byId("statuses-note"),
    measuredNote: byId("measured-note"),
    textsMissing: byId("page-texts-missing"),
    noticeTranslation: byId("research-notice-translation"),
    disclosureTranslation: byId("disclosure-translation"),
  };

  const state = {
    file: null,
    previewUrl: null,
    limits: null,
    versions: null,
    catalogue: null,
    landmarks: new Map(),
    available: false,
    unavailable: null,
    halted: false,
    highlighted: null,
    busy: false,
    controller: null,
    service: ["checking", "service.checking", {}],
    uploadProblem: null,
    shown: { decision: null, answer: null, evidence: null },
    failure: { result: null, answer: null },
    // T3: what the request in flight is drawing (the result panel, the answer, or both), the request whose
    // failure each panel shows (to try it again), a request the visitor stopped, the stall timer and whether
    // the device is offline.
    pending: { result: false, answer: false },
    failed: { result: null, answer: null },
    stopped: { result: false, answer: false },
    timer: null,
    offline: false,
    // T4: the search and filters, the landmarks whose sources the visitor opened (and what was loaded), and
    // the itinerary: landmark ids in the visitor's order, in memory only.
    discover: { query: "", region: "", kind: "" },
    sourcesShown: new Set(),
    details: new Map(),
    itinerary: [],
    // the stops just cleared, until the visitor brings them back or changes the itinerary again
    undo: null,
    // the landmarks the page may list, worked out once per catalogue; the last count spoken, and its timer
    discoverCache: { from: null, list: [] },
    // the catalogue and language the filter lists were last filled for (refilling closes an open list)
    filledFor: { catalogue: undefined, locale: undefined },
    announced: "",
    countTimer: null,
  };

  // ----- languages -------------------------------------------------------------------------------------

  const LOCALES = ["en", "fr", "es", "ar"];
  const SOURCE_LOCALE = "en";
  const CATALOG_PATH = "/static/locales/";
  const PLACEHOLDER = /\{([a-z_][a-z0-9_]*)\}/g;
  const i18n = { locale: SOURCE_LOCALE, direction: "ltr", intl: SOURCE_LOCALE, review: "source", failed: false, catalogs: new Map(), names: null };

  function primaryTag(value) {
    const match = /^([A-Za-z]{2,3})(?:[-_][A-Za-z0-9]{1,8})*$/.exec(String(value || ""));
    return match ? match[1].toLowerCase() : null;
  }

  function requestedLocale() {
    let asked = null;
    try {
      asked = new URLSearchParams(location.search).get("lang");
    } catch {
      asked = null;
    }
    const browser = typeof navigator !== "undefined" && navigator ? navigator.languages || [navigator.language] : [];
    for (const tag of [asked, ...browser]) {
      const code = primaryTag(tag);
      if (code && LOCALES.includes(code)) return code;
    }
    return SOURCE_LOCALE;
  }

  function own(object, key) {
    return object !== null && typeof object === "object" && Object.prototype.hasOwnProperty.call(object, key);
  }

  function lookup(key) {
    for (const code of [i18n.locale, SOURCE_LOCALE]) {
      const catalog = i18n.catalogs.get(code);
      if (catalog && own(catalog.messages, key)) return catalog.messages[key];
    }
    return null;
  }

  function has(key) {
    return lookup(key) !== null;
  }

  function choose(message, count) {
    if (typeof message === "string") return message;
    const category = new Intl.PluralRules(i18n.intl).select(typeof count === "number" ? count : 0);
    return own(message, category) ? message[category] : message.other;
  }

  function display(value) {
    return typeof value === "number" ? formatNumber(value) : String(value);
  }

  // A message as text. A key no catalog has (the test suite keeps that from happening) shows as the key.
  function t(key, params = {}) {
    const message = lookup(key);
    if (message === null) return key;
    return choose(message, params.count).replace(PLACEHOLDER, (whole, name) => (own(params, name) ? display(params[name]) : whole));
  }

  // A message as text and elements: in a language other than English, a value that comes from the service or
  // the visitor is isolated (<bdi>), so that a name or an address in another script keeps its own direction.
  function tParts(key, params = {}) {
    const text = choose(lookup(key) === null ? key : lookup(key), params.count);
    const parts = [];
    let last = 0;
    for (const match of text.matchAll(PLACEHOLDER)) {
      if (match.index > last) parts.push(text.slice(last, match.index));
      const name = match[1];
      parts.push(own(params, name) ? isolate(params[name]) : match[0]);
      last = match.index + match[0].length;
    }
    if (last < text.length) parts.push(text.slice(last));
    return parts;
  }

  // ``lang`` names the language of a value the service wrote in English (a section heading, a recognizer name).
  function isolate(value, lang) {
    if (value !== null && typeof value === "object") return value;
    const text = display(value);
    if (i18n.locale === SOURCE_LOCALE || typeof value === "number") return text;
    return node("bdi", { text, attrs: lang ? { lang, dir: lang === "ar" ? "rtl" : "ltr" } : {} });
  }

  function formatNumber(value, digits) {
    const options = digits === undefined ? { useGrouping: false, maximumFractionDigits: 6 } : { useGrouping: false, minimumFractionDigits: digits, maximumFractionDigits: digits };
    return new Intl.NumberFormat(i18n.intl, options).format(value);
  }

  function formatDate(value) {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || ""));
    if (!match || i18n.locale === SOURCE_LOCALE || !realDay(value)) return String(value);
    const date = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
    return new Intl.DateTimeFormat(i18n.intl, { year: "numeric", month: "long", day: "numeric", timeZone: "UTC" }).format(date);
  }

  function usableCatalog(body, code) {
    return own(body, "messages") && body.locale === code && (body.direction === "ltr" || body.direction === "rtl") && typeof body.intl_locale === "string";
  }

  async function loadCatalog(code) {
    if (i18n.catalogs.has(code)) return true;
    try {
      const body = await call(`${CATALOG_PATH}${code}.json`);
      if (!usableCatalog(body, code)) return false;
      i18n.catalogs.set(code, body);
      return true;
    } catch {
      return false;
    }
  }

  async function loadNames() {
    if (i18n.names) return;
    try {
      const body = await call(`${CATALOG_PATH}landmarks.json`);
      i18n.names = own(body, "names") ? body : null;
    } catch {
      i18n.names = null;
    }
  }

  // Only the latest choice of language is applied: a catalog that arrives after the visitor chose another
  // language changes nothing.
  let localeTicket = 0;

  async function useLocale(code) {
    localeTicket += 1;
    const ticket = localeTicket;
    await loadCatalog(SOURCE_LOCALE);
    const wanted = LOCALES.includes(code) ? code : SOURCE_LOCALE;
    const loaded = wanted === SOURCE_LOCALE || (await loadCatalog(wanted));
    const chosen = loaded ? wanted : SOURCE_LOCALE;
    if (chosen === "fr" || chosen === "es") await loadNames();
    if (ticket !== localeTicket) return false;
    const catalog = i18n.catalogs.get(chosen);
    i18n.locale = chosen;
    i18n.direction = catalog ? catalog.direction : "ltr";
    i18n.intl = catalog ? catalog.intl_locale : SOURCE_LOCALE;
    i18n.review = catalog ? catalog.review : "source";
    i18n.failed = !loaded;
    return true;
  }

  // The name of a landmark, site or region in the page's language, with the language it is written in.
  function placeName(entity) {
    if (!entity) return { text: "", lang: SOURCE_LOCALE };
    if (i18n.locale === "ar" && entity.name_ar) return { text: entity.name_ar, lang: "ar" };
    const drafts = i18n.names && own(i18n.names.names, entity.id) ? i18n.names.names[entity.id] : null;
    if (drafts && own(drafts, i18n.locale)) return { text: drafts[i18n.locale], lang: i18n.locale };
    return { text: entity.name_en || entity.id || "", lang: SOURCE_LOCALE };
  }

  function nameNode(tag, className, entity) {
    const name = placeName(entity);
    return node(tag, { className, text: name.text, attrs: { lang: name.lang, dir: name.lang === "ar" ? "rtl" : "ltr" } });
  }

  // The registry's other names of a landmark beside the one the page shows: Arabic under English, English
  // under Arabic, both under French or Spanish.
  function otherNames(entity) {
    const shown = placeName(entity).lang;
    const lines = [];
    if (shown !== SOURCE_LOCALE && entity.name_en) lines.push(["result-name-alt", entity.name_en, "en", "ltr"]);
    if (shown !== "ar" && entity.name_ar) lines.push(["result-name-ar", entity.name_ar, "ar", "rtl"]);
    return lines;
  }

  function applyStatic() {
    const root = document.documentElement;
    if (root) {
      root.setAttribute("lang", i18n.locale);
      root.setAttribute("dir", i18n.direction);
    }
    document.title = t("page.title");
    if (ui.metaDescription) ui.metaDescription.setAttribute("content", t("page.description"));
    for (const element of document.querySelectorAll("[data-i18n]")) element.textContent = t(element.getAttribute("data-i18n"));
    for (const element of document.querySelectorAll("[data-i18n-attr]")) {
      for (const pair of String(element.getAttribute("data-i18n-attr")).split(";")) {
        const [name, key] = pair.split("=").map((part) => part.trim());
        if (name && key) element.setAttribute(name, t(key));
      }
    }
    if (ui.language) ui.language.value = i18n.locale;
    if (ui.languageDraft) {
      // A draft translation says so; a language whose texts could not be loaded says that instead.
      if (i18n.failed) ui.languageDraft.textContent = t("page.text_unavailable");
      show(ui.languageDraft, i18n.review === "draft" || i18n.failed);
    }
    if (ui.statusesNote) show(ui.statusesNote, i18n.locale !== SOURCE_LOCALE);
    // The research notice stays in English, word for word; another language shows its draft translation beside it.
    for (const element of [ui.noticeTranslation, ui.disclosureTranslation]) if (element) show(element, i18n.locale !== SOURCE_LOCALE);
    if (ui.measuredNote) {
      const counts = {};
      for (const name of ["rejected", "known", "accepted", "lookalikes", "far_accepted", "far"]) {
        counts[name] = Number(ui.measuredNote.getAttribute(`data-${name.replace("_", "-")}`));
      }
      ui.measuredNote.textContent = t("about.measured", counts);
    }
  }

  async function changeLocale(code) {
    if (!(await useLocale(code))) return;
    try {
      history.replaceState(null, "", `${location.pathname}?lang=${i18n.locale}${location.hash || ""}`);
    } catch {
      // The address cannot be changed here; the page is still shown in the chosen language.
    }
    rerender();
  }

  function rerender() {
    applyStatic();
    // An announcement belongs to the language it was made in; the lists themselves are redrawn (last).
    ui.itineraryStatus.textContent = "";
    ui.discoverStatus.textContent = "";
    clearTimeout(state.countTimer);
    state.countTimer = null;
    state.announced = "";
    renderService();
    applyLimits();
    renderCoverage();
    if (state.versions) renderVersions(state.versions);
    renderUploadProblem();
    renderCaption();
    renderPlaceholders();
    if (state.shown.decision) renderDecision(state.shown.decision);
    if (state.shown.answer) renderAnswer(state.shown.answer.body, state.shown.answer.question);
    if (state.shown.evidence) renderEvidence(...state.shown.evidence);
    if (state.failure.result) ui.resultError.textContent = errorText(state.failure.result);
    if (state.failure.answer) ui.answerError.textContent = errorText(state.failure.answer);
    refreshControls();
    drawPlanning();
  }

  const DEFAULT_TYPES = ["image/jpeg", "image/png", "image/webp"];
  const TYPE_NAMES = { "image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WebP" };
  const THUMBNAIL_PREFIX = "/v1/evidence/images/";
  const LABEL = /^[VT][0-9]{1,3}$/;
  const CHECKS = ["citation_validity", "verbatim_integrity", "entity_scope", "question_relevance", "temporal_support", "factual_support"];
  const ANSWER_PILL = { answered: "pill-identified", qualified: "pill-caution", unanswered: "pill-neutral", abstained: "pill-neutral" };
  // A request that has not been answered after this long is stopped and offered again (a stalled mobile
  // connection). It is beyond what the service's own default bounds add up to (a 30-second wait for a slot, 30
  // seconds for the upload, 60 seconds of processing); a service configured with longer bounds needs it longer.
  const CLIENT_TIMEOUT_MS = 150000;
  // Failures that the same photograph and question may not meet a second time: the connection, a busy or slow
  // service. A refused file or question fails again, so it is not offered again.
  const RETRYABLE = ["network", "timeout", "unreadable", "overloaded", "processing_timeout", "request_timeout", "internal_error", "http_error"];

  class ServiceError extends Error {
    constructor(code, detail, status) {
      super(detail || code);
      this.code = code;
      this.detail = detail || "";
      this.status = status || null;
    }
  }

  // What the visitor reads for an error. In English it is the service's own sentence, as before; in another
  // language it is the page's sentence for the error's code (the service's sentence is English only).
  function errorText(error) {
    if (!(error instanceof ServiceError) || error.code === "page") return t("page.error");
    if (error.code === "network") return t("error.network");
    if (error.code === "unreadable") return t("error.unreadable");
    if (error.code === "timeout") return t("request.timeout");
    if (i18n.locale === SOURCE_LOCALE) return error.detail || t("error.status", { status: error.status });
    if (has(`error.${error.code}`)) return t(`error.${error.code}`);
    return t("error.unknown", { code: error.code });
  }

  function retryable(error) {
    return error instanceof ServiceError && RETRYABLE.includes(error.code);
  }

  // ----- small helpers ---------------------------------------------------------------------------------

  function node(tag, options = {}, children = []) {
    const element = document.createElement(tag);
    if (options.className) element.className = options.className;
    if (options.text !== undefined && options.text !== null) element.textContent = String(options.text);
    for (const [name, value] of Object.entries(options.attrs || {})) element.setAttribute(name, String(value));
    for (const child of children) if (child) element.append(child);
    return element;
  }

  // Text the service quoted from an English source: marked as English so that it is read, and laid out, as
  // English whatever the page's language.
  function english(tag, className, text) {
    return node(tag, { className, text, attrs: { lang: "en", dir: "ltr" } });
  }

  function show(element, visible) {
    element.hidden = !visible;
  }

  function humanise(value) {
    return String(value || "").replaceAll("_", " ");
  }

  // Rounded as before T1 (toFixed), then written in the digits of the language: a score just below the
  // threshold is never printed as the threshold.
  function fixed(value, digits = 2) {
    return typeof value === "number" && Number.isFinite(value) ? formatNumber(Number(value.toFixed(digits)), digits) : t("format.not_available");
  }

  function digitsToTellApart(first, second) {
    if (first === second) return 2;
    for (let digits = 2; digits < 7; digits += 1) if (first.toFixed(digits) !== second.toFixed(digits)) return digits;
    return 7;
  }

  function formatBytes(bytes) {
    if (bytes >= 1024 * 1024) return t("format.megabytes", { value: formatNumber(bytes / (1024 * 1024), bytes % (1024 * 1024) ? 1 : 0) });
    if (bytes >= 1024) return t("format.kilobytes", { value: Math.round(bytes / 1024) });
    return t("format.bytes", { value: bytes });
  }

  function typeNames(types) {
    const names = types.map((type) => TYPE_NAMES[type] || type);
    return names.length > 1
      ? t("format.list_or", { items: names.slice(0, -1).join(t("format.list_separator")), last: names[names.length - 1] })
      : names.join("");
  }

  function hostOf(url) {
    try {
      const parsed = new URL(url);
      return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.host : null;
    } catch {
      return null;
    }
  }

  function externalLink(url, parts) {
    if (!hostOf(url)) return null;
    return node("a", { attrs: { href: new URL(url).href, target: "_blank", rel: "noopener noreferrer" } }, parts);
  }

  function landmarkName(landmarkId) {
    const landmark = state.landmarks.get(landmarkId);
    return landmark ? placeName(landmark).text : landmarkId;
  }

  function callout(kind, title, content) {
    const body = typeof content === "string" ? node("span", { text: content }) : content;
    return node("div", { className: `callout callout-${kind}` }, [node("span", { className: "callout-title", text: title }), body]);
  }

  // ----- talking to the service ------------------------------------------------------------------------

  async function call(path, options = {}) {
    let response;
    try {
      response = await fetch(path, { ...options, headers: { Accept: "application/json" } });
    } catch (error) {
      if (error && error.name === "AbortError") throw error;
      throw new ServiceError("network");
    }
    let body = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }
    if (!response.ok) {
      const code = body && typeof body.code === "string" ? body.code : "http_error";
      const detail = body && typeof body.detail === "string" ? body.detail : "";
      throw new ServiceError(code, detail, response.status);
    }
    if (body === null) throw new ServiceError("unreadable");
    return body;
  }

  // ----- start-up --------------------------------------------------------------------------------------

  async function start() {
    wire();
    await useLocale(requestedLocale());
    if (!i18n.catalogs.has(i18n.locale)) {
      halt();
      return;
    }
    // Every text the page shows before the service answers is in the chosen language from the start.
    applyStatic();
    renderService();
    applyLimits();
    renderCoverage();
    renderPlaceholders();
    drawPlanning();
    try {
      state.limits = await call("/v1/limits");
      applyLimits();
    } catch {
      state.limits = null;
    }
    try {
      const [versions, body] = await Promise.all([call("/v1/version"), call("/v1/landmarks")]);
      const catalogue = readCatalogue(body);
      state.versions = versions;
      state.available = true;
      state.catalogue = catalogue;
      state.landmarks = new Map(catalogue.landmarks.map((landmark) => [landmark.id, landmark]));
      renderCoverage();
      renderVersions(versions);
      setService("ready", "service.ready", { count: catalogue.count });
    } catch (error) {
      state.available = false;
      state.unavailable = error;
      state.catalogue = null;
      state.landmarks = new Map();
      setService("unavailable", error && error.code === "pipeline_unavailable" ? "service.not_set_up" : "service.unavailable");
      renderCoverage();
      renderPlaceholders();
    }
    refreshControls();
    drawPlanning();
  }

  const textOf = (value) => (typeof value === "string" ? value : "");
  const countOf = (value) => (typeof value === "number" && Number.isInteger(value) && value >= 0 ? value : null);

  function placeOf(value) {
    if (!value || typeof value !== "object" || typeof value.id !== "string" || typeof value.name_en !== "string") return null;
    return { id: value.id, name_en: value.name_en, name_ar: textOf(value.name_ar) };
  }

  // One catalogue entry as the page uses it: the fields it reads, each of the type it expects. An entry
  // without an id, an English name, a site, a region or its counts is dropped; a text field of another type
  // becomes empty; the location is kept as sent and checked where it is shown (locationOf).
  function entryOfCatalogue(entry) {
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) return null;
    if (typeof entry.id !== "string" || typeof entry.name_en !== "string") return null;
    const site = placeOf(entry.site);
    const region = placeOf(entry.region);
    const images = countOf(entry.reference_images);
    const sources = countOf(entry.text_sources);
    if (!site || !region || images === null || sources === null) return null;
    const location = entry.location && typeof entry.location === "object" && !Array.isArray(entry.location) ? entry.location : null;
    return {
      id: entry.id,
      name_en: entry.name_en,
      name_ar: textOf(entry.name_ar),
      aliases_en: Array.isArray(entry.aliases_en) ? entry.aliases_en.filter((alias) => typeof alias === "string") : [],
      kind: textOf(entry.kind),
      site,
      region,
      reference_images: images,
      text_sources: sources,
      validation_status: textOf(entry.validation_status),
      location,
    };
  }

  // The catalogue as the page uses it (each entry read by entryOfCatalogue), so that one malformed entry or
  // field cannot stop the page; a body without a list of landmarks is unreadable. The count is the service's.
  function readCatalogue(body) {
    if (!body || typeof body !== "object" || !Array.isArray(body.landmarks)) throw new ServiceError("unreadable");
    const landmarks = body.landmarks.map(entryOfCatalogue).filter(Boolean);
    const count = countOf(body.count);
    return { dataset_version: textOf(body.dataset_version) || null, count: count === null ? landmarks.length : count, landmarks };
  }

  // No catalog could be loaded, not even the English one: the page cannot word a result, so it says so in
  // the English of the page itself, sends nothing to the service and accepts no photograph.
  function halt() {
    state.halted = true;
    ui.service.dataset.state = "unavailable";
    ui.service.textContent = ui.textsMissing.textContent;
    show(ui.textsMissing, true);
    ui.fileInput.disabled = true;
    ui.cameraInput.disabled = true;
    if (ui.language) ui.language.disabled = true;
  }

  function setService(stateName, key, params = {}) {
    state.service = [stateName, key, params];
    renderService();
  }

  function renderService() {
    const [stateName, key, params] = state.service;
    ui.service.dataset.state = stateName;
    ui.service.textContent = t(key, params);
  }

  function unavailableText() {
    return state.unavailable instanceof ServiceError ? errorText(state.unavailable) : t("service.unreachable");
  }

  function applyLimits() {
    const limits = state.limits;
    if (!limits) {
      ui.uploadHint.textContent = t("upload.hint_default");
      ui.questionHint.textContent = t("ask.hint");
      ui.privacyNote.textContent = t("upload.privacy");
      return;
    }
    ui.uploadHint.textContent = t("upload.hint_limit", { types: typeNames(limits.allowed_image_types), size: formatBytes(limits.max_image_bytes) });
    ui.fileInput.setAttribute("accept", limits.allowed_image_types.join(","));
    ui.cameraInput.setAttribute("accept", limits.allowed_image_types.join(","));
    ui.questionInput.setAttribute("maxlength", String(limits.max_question_chars));
    ui.questionHint.textContent = t("ask.hint_limit", { count: limits.max_question_chars });
    ui.privacyNote.textContent = t(limits.images_persisted ? "upload.privacy_kept" : "upload.privacy");
  }

  function renderCoverage() {
    const catalogue = state.catalogue;
    if (!catalogue) {
      ui.coverageSummary.textContent = state.unavailable ? unavailableText() : t("about.coverage_loading");
      return;
    }
    const unaudited = catalogue.landmarks.filter((landmark) => landmark.validation_status !== "validated").length;
    const sentences = [
      catalogue.dataset_version
        ? t("about.coverage_summary_versioned", { count: catalogue.count, version: catalogue.dataset_version })
        : t("about.coverage_summary", { count: catalogue.count }),
    ];
    if (unaudited) sentences.push(t("about.coverage_unaudited"));
    if ((i18n.locale === "fr" || i18n.locale === "es") && i18n.names) sentences.push(t("about.names_draft"));
    ui.coverageSummary.textContent = sentences.join(" ");
    ui.coverageList.replaceChildren(
      ...catalogue.landmarks.map((landmark) =>
        node("li", {}, [
          nameNode("span", "coverage-name", landmark),
          ...otherNames(landmark).map(([className, text, lang, dir]) =>
            node("span", { className: className === "result-name-ar" ? "coverage-name-ar" : "coverage-name-alt", text, attrs: { lang, dir } }),
          ),
          node(
            "span",
            { className: "coverage-meta" },
            tParts("about.coverage_meta", { site: placeName(landmark.site).text, images: landmark.reference_images, sources: landmark.text_sources }),
          ),
        ]),
      ),
    );
  }

  function renderVersions(versions) {
    const rows = [
      ["versions.model", versions.model_id],
      ["versions.recognizer", [versions.recognizer, versions.rule].filter(Boolean).map(humanise).join(", ")],
      ["versions.threshold", typeof versions.threshold === "number" ? fixed(versions.threshold, 3) : null],
      ["versions.margin", typeof versions.min_margin === "number" ? fixed(versions.min_margin, 3) : null],
      ["versions.gallery", typeof versions.gallery_size === "number" ? formatNumber(versions.gallery_size) : versions.gallery_size],
      ["versions.dataset", versions.dataset_version],
      ["versions.retriever", versions.text_retriever],
      ["versions.fusion", versions.fusion_policy],
      ["versions.answer_policy", versions.answer_policy],
      ["versions.contract", versions.contract ? t("versions.contract_value", { contract: versions.contract }) : versions.api],
      ["versions.software", versions.package],
    ];
    ui.versions.replaceChildren(
      ...rows
        .filter(([, value]) => value !== null && value !== undefined && value !== "")
        .flatMap(([key, value]) => [node("dt", { text: t(key) }), node("dd", {}, [isolate(String(value), "en")])]),
    );
  }

  function renderPlaceholders() {
    if (state.stopped.result) ui.resultPlaceholder.textContent = t("request.stopped_result");
    else ui.resultPlaceholder.textContent = state.available || !state.unavailable ? t("result.placeholder") : `${unavailableText()} ${t("result.setup_steps")}`;
    ui.answerPlaceholder.textContent = state.stopped.answer ? t("request.stopped_answer") : t("answer.placeholder");
    if (!state.shown.evidence) ui.evidencePlaceholder.textContent = t("evidence.placeholder");
  }

  // ----- choosing a photograph -------------------------------------------------------------------------

  function wire() {
    ui.fileInput.addEventListener("change", () => selectFile(ui.fileInput.files && ui.fileInput.files[0]));
    ui.cameraInput.addEventListener("change", () => selectFile(ui.cameraInput.files && ui.cameraInput.files[0]));
    ui.identifyButton.addEventListener("click", () => identify());
    ui.resetButton.addEventListener("click", () => reset());
    for (const button of [ui.resultCancel, ui.answerCancel]) button.addEventListener("click", () => stopRequest());
    ui.resultRetry.addEventListener("click", () => retry("result"));
    ui.answerRetry.addEventListener("click", () => retry("answer"));
    ui.discoverForm.addEventListener("submit", (event) => event.preventDefault());
    ui.discoverQuery.addEventListener("input", () => {
      state.discover.query = String(ui.discoverQuery.value || "").slice(0, MAX_QUERY_CHARS);
      renderDiscover("query");
    });
    ui.discoverRegion.addEventListener("change", () => {
      state.discover.region = String(ui.discoverRegion.value || "");
      renderDiscover("filter");
    });
    ui.discoverKind.addEventListener("change", () => {
      state.discover.kind = String(ui.discoverKind.value || "");
      renderDiscover("filter");
    });
    ui.itineraryClear.addEventListener("click", () => clearItinerary());
    ui.itineraryUndo.addEventListener("click", () => undoClear());
    window.addEventListener("offline", () => setOffline(true));
    window.addEventListener("online", () => setOffline(false));
    if (typeof navigator !== "undefined" && navigator && navigator.onLine === false) setOffline(true);
    ui.askForm.addEventListener("submit", (event) => {
      event.preventDefault();
      ask(ui.questionInput.value);
    });
    for (const chip of ui.suggestions.querySelectorAll("button")) {
      chip.addEventListener("click", () => {
        // In English the chip sends its English question (data-question). In another language it sends the
        // question as the chip shows it, which the service reads in that language; the overview chip sends none.
        const question = chip.dataset.question ? (i18n.locale === SOURCE_LOCALE ? chip.dataset.question : chip.textContent) : "";
        ui.questionInput.value = question;
        ask(question);
      });
    }
    if (ui.language) ui.language.addEventListener("change", () => changeLocale(ui.language.value));
    for (const name of ["dragenter", "dragover"]) {
      ui.dropzone.addEventListener(name, (event) => {
        event.preventDefault();
        ui.dropzone.classList.add("is-dragging");
      });
    }
    for (const name of ["dragleave", "drop"]) {
      ui.dropzone.addEventListener(name, () => ui.dropzone.classList.remove("is-dragging"));
    }
    ui.dropzone.addEventListener("drop", (event) => {
      event.preventDefault();
      const files = event.dataTransfer ? event.dataTransfer.files : null;
      selectFile(files && files[0]);
    });
    // A photograph dropped beside the drop zone must not make the browser leave the page.
    for (const name of ["dragover", "drop"]) window.addEventListener(name, (event) => event.preventDefault());
    ui.previewImage.addEventListener("error", () => show(ui.previewImage, false));
  }

  function fileProblem(file) {
    if (!file) return ["upload.none", {}];
    if (file.size === 0) return ["upload.empty", {}];
    const allowed = state.limits ? state.limits.allowed_image_types : DEFAULT_TYPES;
    const type = (file.type || "").toLowerCase();
    if (type === "image/heic" || type === "image/heif" || /[.]hei[cf]$/i.test(file.name || "")) {
      return ["upload.heic", { types: allowed }];
    }
    if (type && !allowed.includes(type)) return ["upload.type", { types: allowed }];
    if (state.limits && file.size > state.limits.max_image_bytes) {
      return ["upload.too_large", { size: file.size, limit: state.limits.max_image_bytes }];
    }
    return null;
  }

  function renderUploadProblem() {
    if (!state.uploadProblem) return;
    const [key, params] = state.uploadProblem;
    const values = {};
    if (params.types) values.types = typeNames(params.types);
    if (params.size !== undefined) values.size = formatBytes(params.size);
    if (params.limit !== undefined) values.limit = formatBytes(params.limit);
    ui.uploadError.textContent = t(key, values);
  }

  function renderCaption() {
    if (!state.file) return;
    ui.previewCaption.replaceChildren(...tParts("upload.preview_caption", { name: state.file.name || t("upload.unnamed"), size: formatBytes(state.file.size) }));
  }

  function selectFile(file) {
    if (state.halted) return;
    cancel();
    clearResults();
    releasePreview();
    const problem = fileProblem(file);
    if (problem) {
      state.file = null;
      state.uploadProblem = problem;
      ui.fileInput.value = "";
      ui.cameraInput.value = "";
      renderUploadProblem();
      show(ui.uploadError, true);
      show(ui.preview, false);
      refreshControls();
      return;
    }
    state.uploadProblem = null;
    show(ui.uploadError, false);
    state.file = file;
    // The file is held; both inputs are emptied, so that the next choice in either is always seen.
    ui.fileInput.value = "";
    ui.cameraInput.value = "";
    state.previewUrl = URL.createObjectURL(file);
    show(ui.previewImage, true);
    ui.previewImage.src = state.previewUrl;
    renderCaption();
    show(ui.preview, true);
    refreshControls();
    ui.identifyButton.focus();
  }

  function releasePreview() {
    if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
    state.previewUrl = null;
    ui.previewImage.removeAttribute("src");
  }

  function reset() {
    cancel();
    clearResults();
    releasePreview();
    state.file = null;
    state.uploadProblem = null;
    ui.fileInput.value = "";
    ui.cameraInput.value = "";
    ui.questionInput.value = "";
    show(ui.preview, false);
    show(ui.uploadError, false);
    refreshControls();
    ui.fileInput.focus();
  }

  // Stops the request in flight, if any, without drawing anything: the caller says what the page shows next.
  function cancel() {
    if (state.controller) state.controller.abort();
    if (state.timer !== null) clearTimeout(state.timer);
    state.timer = null;
    state.controller = null;
    state.busy = false;
    state.pending = { result: false, answer: false };
    settle();
  }

  function refreshControls() {
    const usable = Boolean(state.file) && state.available && !state.busy;
    ui.identifyButton.disabled = !usable;
    ui.askButton.disabled = !usable;
    ui.questionInput.disabled = !(Boolean(state.file) && state.available);
    for (const chip of ui.suggestions.querySelectorAll("button")) chip.disabled = !usable;
    for (const button of ui.resultBody.querySelectorAll(".needs-photo")) button.disabled = !usable;
    show(ui.resetButton, Boolean(state.file));
    show(ui.resultCancel, state.busy && state.pending.result);
    show(ui.answerCancel, state.busy && state.pending.answer);
    show(ui.resultRetry, !state.busy && retryable(state.failure.result) && state.failed.result !== null);
    show(ui.answerRetry, !state.busy && retryable(state.failure.answer) && state.failed.answer !== null);
    show(ui.answerTitle, !ui.answerBody.hidden || !ui.answerError.hidden);
    // The step the visitor is at: the answer, else the result, else the photograph.
    const step = !ui.answerTitle.hidden ? 2 : !ui.resultBody.hidden || !ui.resultError.hidden ? 1 : 0;
    ui.journey.forEach((link, index) => {
      if (!link) return;
      if (index === step) link.setAttribute("aria-current", "step");
      else link.removeAttribute("aria-current");
    });
  }

  function setOffline(offline) {
    state.offline = offline;
    show(ui.offlineNote, offline);
  }

  function clearResults() {
    ui.resultBody.replaceChildren();
    ui.answerBody.replaceChildren();
    ui.visualList.replaceChildren();
    ui.textList.replaceChildren();
    for (const element of [ui.resultBody, ui.resultError, ui.resultLoading, ui.answerBody, ui.answerError, ui.answerLoading, ui.evidenceBody]) {
      show(element, false);
    }
    state.shown = { decision: null, answer: null, evidence: null };
    state.failure = { result: null, answer: null };
    state.failed = { result: null, answer: null };
    state.stopped = { result: false, answer: false };
    state.highlighted = null;
    ui.evidencePlaceholder.textContent = t("evidence.placeholder");
    if (state.available) ui.resultPlaceholder.textContent = t("result.placeholder");
    ui.answerPlaceholder.textContent = t("answer.placeholder");
    for (const element of [ui.resultPlaceholder, ui.answerPlaceholder, ui.evidencePlaceholder]) show(element, true);
  }

  // ----- identify and ask ------------------------------------------------------------------------------

  function upload(question, locale) {
    const form = new FormData();
    // The file name stays on this device: the service decides the type from the bytes.
    form.append("image", state.file, "photograph");
    if (question) form.append("question", question);
    // A question in another language is read by the service with that language's phrasings (tourism product
    // T2). English sends no locale, as before.
    if (question && locale && locale !== SOURCE_LOCALE) form.append("locale", locale);
    return form;
  }

  // The controls that start a request are disabled while it runs, and what the request replaces is hidden or
  // emptied when it starts. A visitor whose focus is on one of them is taken to the Cancel button of the
  // request, so that the focus is never left on a disabled, hidden or removed element.
  function focusWillBeLost(kind) {
    const active = document.activeElement;
    if (!active || !active.classList) return false;
    if ([ui.identifyButton, ui.askButton, ui.resultRetry, ui.answerRetry].includes(active)) return true;
    if (active.classList.contains("chip") || active.classList.contains("needs-photo")) return true;
    const emptied = [];
    if (kind === "ask") emptied.push(ui.answerTitle, ui.answerBody, ui.textList, ui.visualList);
    if (kind === "identify") emptied.push(ui.answerTitle, ui.answerBody);
    if (kind === "identify" || ui.resultBody.hidden) emptied.push(ui.resultBody);
    return emptied.some((element) => element === active || element.contains(active));
  }

  // Whether the focus is on nothing, on a Cancel button about to be hidden, or on an element the answer has
  // just replaced or hidden (a browser moves such a focus to the page itself).
  function lostFocus() {
    const active = document.activeElement;
    if (!active || active === document.body || active === ui.resultCancel || active === ui.answerCancel) return true;
    return active.isConnected === false || (typeof active.closest === "function" && active.closest("[hidden]") !== null);
  }

  // After a request, a focus that was lost goes to what the request produced (or to "Try again"); a focus the
  // visitor moved elsewhere in the meantime (the language, the question) stays where it is.
  function settleFocus(kind, lost) {
    if (!lost) return;
    if (kind === "identify") (ui.resultRetry.hidden ? ui.resultTitle : ui.resultRetry).focus();
    else (ui.answerRetry.hidden ? ui.answerTitle : ui.answerRetry).focus();
  }

  function begin(kind) {
    const fromTrigger = focusWillBeLost(kind);
    cancel();
    state.busy = true;
    state.highlighted = null;
    state.controller = new AbortController();
    // A question about a photograph that is already identified leaves that result where it is. What is hidden
    // here is forgotten, so that a change of language during the request does not show it again.
    if (kind === "identify" || ui.resultBody.hidden) {
      state.pending.result = true;
      state.stopped.result = false;
      state.shown.decision = null;
      show(ui.resultPlaceholder, false);
      show(ui.resultError, false);
      show(ui.resultBody, false);
      show(ui.resultLoading, true);
      state.failure.result = null;
      state.failed.result = null;
      ui.result.setAttribute("aria-busy", "true");
    }
    // Identifying again starts the result over: the answer to the previous result goes with it, since its
    // citation buttons would point at evidence that is no longer shown.
    if (kind === "identify") {
      state.shown.answer = null;
      state.failure.answer = null;
      state.failed.answer = null;
      state.stopped.answer = false;
      show(ui.answerBody, false);
      show(ui.answerError, false);
      show(ui.answerPlaceholder, true);
    }
    if (kind === "ask") {
      state.pending.answer = true;
      state.stopped.answer = false;
      state.shown.answer = null;
      show(ui.answerPlaceholder, false);
      show(ui.answerError, false);
      show(ui.answerBody, false);
      show(ui.answerLoading, true);
      state.failure.answer = null;
      state.failed.answer = null;
      ui.answer.setAttribute("aria-busy", "true");
      // The passages and citation labels of the previous answer go: a stopped, failed or timed-out question
      // must not leave cards that cite an answer no longer shown.
      if (state.shown.evidence) {
        const [visual, , , identified] = state.shown.evidence;
        renderEvidence(visual, [], new Map(), identified);
      }
    }
    // A placeholder shown again later (after a failure) says what is true now, not "Stopped".
    renderPlaceholders();
    refreshControls();
    if (fromTrigger) (kind === "ask" ? ui.answerCancel : ui.resultCancel).focus();
    return state.controller;
  }

  // The loading state of the request that just ended goes away.
  function settle() {
    show(ui.resultLoading, false);
    show(ui.answerLoading, false);
    ui.result.setAttribute("aria-busy", "false");
    ui.answer.setAttribute("aria-busy", "false");
  }

  function finish(controller) {
    if (state.controller !== controller) return false;
    if (state.timer !== null) clearTimeout(state.timer);
    state.timer = null;
    state.busy = false;
    state.controller = null;
    state.pending = { result: false, answer: false };
    settle();
    refreshControls();
    return true;
  }

  function fail(error, kind, sent) {
    if (kind === "ask") {
      state.failed.answer = sent || null;
      // The message belongs to the question. What was identified before stays; if nothing was, the result
      // panel goes back to its opening sentence.
      state.failure.answer = error;
      state.shown.answer = null;
      ui.answerError.textContent = errorText(error);
      show(ui.answerBody, false);
      show(ui.answerError, true);
      if (ui.resultBody.hidden) show(ui.resultPlaceholder, true);
      return;
    }
    state.failure.result = error;
    state.failed.result = sent || null;
    state.shown.decision = null;
    ui.resultError.textContent = errorText(error);
    show(ui.resultBody, false);
    show(ui.resultError, true);
  }

  // The visitor stopped the request: nothing it would have shown appears, the photograph stays chosen, and the
  // focus goes back to the control that starts it again. The service may still finish the work it had begun;
  // it keeps nothing of it.
  function stopRequest() {
    if (!state.busy) return;
    const { result, answer } = state.pending;
    cancel();
    settle();
    if (result) {
      state.stopped.result = true;
      show(ui.resultPlaceholder, true);
    }
    if (answer) {
      state.stopped.answer = true;
      show(ui.answerPlaceholder, true);
    }
    renderPlaceholders();
    refreshControls();
    (answer ? ui.questionInput : ui.identifyButton).focus();
  }

  // A connection that stalls is not waited on for ever: the request ends as a time-out that can be tried again.
  function armTimer(controller, kind, sent) {
    state.timer = setTimeout(() => {
      if (state.controller !== controller) return;
      cancel();
      fail(new ServiceError("timeout"), kind, sent);
      refreshControls();
      settleFocus(kind, lostFocus());
    }, CLIENT_TIMEOUT_MS);
  }

  // "Try again" sends the request whose failure the panel shows once more: the same photograph, question and
  // language, whatever was asked since.
  function retry(panel) {
    const sent = state.failed[panel];
    const failure = panel === "result" ? state.failure.result : state.failure.answer;
    if (!sent || !retryable(failure)) return;
    request(sent.kind, sent.kind === "ask" ? "/v1/ask" : "/v1/identify", sent.question, sent.locale);
  }

  async function request(kind, path, question, locale) {
    if (!state.file || state.busy || !state.available) return;
    const sent = { kind, question, locale };
    const controller = begin(kind);
    armTimer(controller, kind, sent);
    let body;
    try {
      body = await call(path, { method: "POST", body: upload(question, kind === "ask" ? locale : null), signal: controller.signal });
    } catch (error) {
      if (error && error.name === "AbortError") return;
      if (finish(controller)) {
        fail(error, kind, sent);
        refreshControls();
        settleFocus(kind, lostFocus());
      }
      return;
    }
    if (!finish(controller)) return;
    try {
      const identified = body.decision.status === "identified";
      if (kind === "ask") {
        const labels = new Map((body.answer.citations || []).map((citation) => [citation.evidence_id, citation.label]));
        renderDecision(body);
        renderAnswer(body, question);
        renderEvidence(body.visual_evidence || [], body.text_evidence || [], labels, identified);
      } else {
        renderDecision(body);
        renderEvidence(body.visual_evidence || [], [], new Map(), identified);
      }
    } catch {
      // An answer this page cannot display is shown as that, never as a half-filled or empty panel. A
      // recognition result already drawn for a question stays, and stays in the page's state, so that a change
      // of language redraws it; the evidence of the answer that could not be shown goes.
      const kept = kind === "ask" && !ui.resultBody.hidden ? state.shown.decision : null;
      state.shown = { decision: kept, answer: null, evidence: null };
      show(ui.answerBody, false);
      show(ui.evidenceBody, false);
      show(ui.evidencePlaceholder, true);
      fail(new ServiceError("page"), kind, sent);
    }
    refreshControls();
    // Measured after drawing: a focus on an element the answer replaced counts as lost.
    settleFocus(kind, lostFocus());
  }

  function identify() {
    return request("identify", "/v1/identify", null, null);
  }

  function ask(rawQuestion) {
    return request("ask", "/v1/ask", String(rawQuestion || "").trim(), i18n.locale);
  }

  // ----- recognition result ----------------------------------------------------------------------------

  function renderDecision(body) {
    const decision = body.decision;
    const flags = new Set(body.coverage_flags || []);
    const parts = [];
    const supported = state.landmarks.size;
    if (decision.status === "identified" && decision.hypotheses.length) {
      const top = decision.hypotheses[0];
      const landmark = state.landmarks.get(top.landmark_id);
      const weak = flags.has("low_confidence_identification");
      parts.push(node("span", { className: `pill ${weak ? "pill-caution" : "pill-identified"}`, text: t(weak ? "result.identified_weak" : "result.identified") }));
      const siteLevel = decision.level === "site";
      const named = landmark && siteLevel ? landmark.site : landmark;
      if (named) {
        parts.push(nameNode("h3", "result-name", named));
        for (const [className, text, lang, dir] of otherNames(named)) parts.push(node("p", { className, text, attrs: { lang, dir } }));
      } else {
        parts.push(node("h3", { className: "result-name", text: siteLevel ? top.site_id : top.landmark_id, attrs: { dir: "ltr" } }));
      }
      if (landmark) {
        const where = siteLevel
          ? [isolate(placeName(landmark.region).text)]
          : tParts("result.where", { site: placeName(landmark.site).text, region: placeName(landmark.region).text });
        parts.push(node("p", { className: "result-where" }, where));
      }
      if (siteLevel) parts.push(callout("info", t("result.site_title"), t("result.site_text")));
      if (weak) parts.push(callout("caution", t("result.weak_title"), t("result.weak_text")));
      parts.push(resultActions(true));
      if (landmark && !siteLevel) parts.push(profileFacts(landmark));
      parts.push(node("h4", { className: "result-subtitle", text: t("result.match_title") }));
      parts.push(scoreBlock(decision, body.versions, false));
      parts.push(callout("info", t("result.coverage_title"), t("result.coverage_text", { count: supported })));
      parts.push(technicalDetails(top, siteLevel));
    } else {
      parts.push(node("span", { className: "pill pill-unknown", text: t("result.not_identified") }));
      parts.push(node("h3", { className: "result-name", text: t("result.unknown") }));
      const reason = `unknown.${decision.reason}`;
      parts.push(node("p", { className: "result-where", text: has(reason) ? t(reason) : t("unknown.default") }));
      // A possible site names landmarks: like the candidates, it is listed only inside the collapsed block, so
      // that an unknown photograph is never given a name outside it (PA-T1.5).
      const names = body.site_hint ? body.site_hint.candidate_landmark_ids.map(landmarkName).join(t("format.list_separator")) : null;
      const hint = names === null ? null : callout("info", t("result.possible_site_title"), node("span", {}, tParts("result.possible_site_text", { names })));
      parts.push(callout("info", t("result.meaning_title"), t("result.meaning_text", { count: supported })));
      parts.push(resultActions(false));
      if (decision.hypotheses.length || hint) {
        const details = node("details", { className: "details" }, [
          node("summary", { text: decision.hypotheses.length ? t("result.candidates") : t("result.possible_site_title") }),
          hint,
          decision.hypotheses.length ? scoreBlock(decision, body.versions, true) : null,
          decision.hypotheses.length
            ? node(
            "ul",
            { className: "candidate-list" },
            decision.hypotheses.slice(0, 4).map((hypothesis) =>
              node("li", {}, [
                node("span", {}, [isolate(landmarkName(hypothesis.landmark_id))]),
                node("span", { text: t("result.candidate_score", { score: fixed(hypothesis.score) }) }),
              ]),
            ),
          )
            : null,
        ]);
        parts.push(details);
      }
    }
    state.shown.decision = body;
    ui.resultBody.replaceChildren(...parts.filter(Boolean));
    show(ui.resultPlaceholder, false);
    show(ui.resultBody, true);
  }

  // What a tourist does next. An identified photograph offers what the sources say about it and a question; an
  // unknown one offers only another photograph (nothing is known to read about).
  function resultActions(identified) {
    const buttons = [];
    if (identified) {
      buttons.push(actionButton("result.read_sources", "button-primary needs-photo", () => ask("")));
      buttons.push(actionButton("result.ask_question", "button-quiet", () => ui.questionInput.focus()));
    }
    buttons.push(actionButton("result.start_over", "button-quiet", () => reset()));
    refreshActions(buttons);
    return node("div", { className: "actions result-actions" }, buttons);
  }

  function actionButton(key, kinds, handler) {
    const button = node("button", { className: `button ${kinds} action-button`, text: t(key), attrs: { type: "button" } });
    button.addEventListener("click", handler);
    return button;
  }

  function refreshActions(buttons) {
    const usable = Boolean(state.file) && state.available && !state.busy;
    for (const button of buttons) if (button.classList.contains("needs-photo")) button.disabled = !usable;
  }

  // What the catalogue of this service holds about the landmark: counts and the state of its labels. Nothing
  // historical: that comes only from the cited sources.
  function profileFacts(landmark) {
    const items = [
      node("li", { text: t("result.profile_images", { count: landmark.reference_images }) }),
      node("li", { text: t("result.profile_sources", { count: landmark.text_sources }) }),
    ];
    if (landmark.validation_status !== "validated") items.push(node("li", { text: t("result.profile_unaudited") }));
    return node("ul", { className: "facts" }, items);
  }

  // The stable identifiers behind the name, for a visitor who wants to report or compare a result.
  function technicalDetails(top, siteLevel) {
    const rows = siteLevel ? [["result.technical_site", top.site_id]] : [["result.technical_landmark", top.landmark_id]];
    return node("details", { className: "details" }, [
      node("summary", { text: t("result.technical") }),
      node(
        "dl",
        { className: "versions" },
        rows.flatMap(([key, value]) => [node("dt", { text: t(key) }), node("dd", {}, [isolate(String(value), "en")])]),
      ),
    ]);
  }

  function scoreBlock(decision, versions, below) {
    const top = decision.hypotheses[0];
    if (!top) return null;
    const nearest = versions && versions.recognizer === "nearest_neighbour";
    const threshold = versions && typeof versions.threshold === "number" ? versions.threshold : null;
    const twoRules = versions && versions.rule === "similarity_and_margin";
    const digits = threshold === null ? 2 : digitsToTellApart(top.score, threshold);
    const block = node("div", { className: "score" });
    block.append(
      node("div", { className: "score-heading" }, [
        node("span", { text: t(nearest ? "score.similarity" : "score.recognizer") }),
        node("span", { className: "score-value", text: fixed(top.score, digits) }),
      ]),
    );
    if (nearest && twoRules && threshold !== null) {
      const meter = node("div", {
        className: "meter",
        attrs: { role: "img", "aria-label": t("score.meter", { score: fixed(top.score, digits), threshold: fixed(threshold, digits) }) },
      });
      const fill = node("div", { className: below ? "meter-fill is-below" : "meter-fill" });
      fill.style.width = `${Math.max(0, Math.min(1, top.score)) * 100}%`;
      const tick = node("div", { className: "meter-threshold" });
      // The marker sits at the threshold measured from the start of the line: the left in English, the
      // right in Arabic, as the bar itself fills.
      tick.style.insetInlineStart = `${Math.max(0, Math.min(1, threshold)) * 100}%`;
      meter.append(fill, tick);
      block.append(meter);
      const second = decision.hypotheses[1];
      const margin = typeof versions.min_margin === "number" ? versions.min_margin : null;
      const sentences = [t("score.scale", { threshold: fixed(threshold, digits) })];
      if (second && margin !== null) {
        const leadDigits = digitsToTellApart(top.score - second.score, margin);
        sentences.push(t("score.lead", { lead: fixed(top.score - second.score, leadDigits), margin: fixed(margin, leadDigits) }));
      }
      sentences.push(t("score.not_probability"));
      block.append(node("p", { className: "score-legend", text: sentences.join(" ") }));
    } else {
      block.append(node("p", { className: "score-legend", text: t("score.recognizer_legend") }));
    }
    return block;
  }

  // ----- answer ----------------------------------------------------------------------------------------

  function renderAnswer(body, question) {
    const answer = body.answer;
    const parts = [];
    const pill = ANSWER_PILL[answer.status] || "pill-neutral";
    const status = has(`answer.status_${answer.status}`) ? t(`answer.status_${answer.status}`) : humanise(answer.status);
    parts.push(
      node("div", { className: "answer-head" }, [
        node("span", { className: `pill ${pill}`, text: status }),
        !question
          ? node("p", { className: "answer-question", text: t("answer.overview") })
          : i18n.locale === SOURCE_LOCALE
            ? node("p", { className: "answer-question", text: t("answer.question", { question }) })
            : node("p", { className: "answer-question" }, tParts("answer.question", { question: node("bdi", { text: question, attrs: questionLanguage(body.question) }) })),
      ]),
    );
    if (i18n.locale !== SOURCE_LOCALE) parts.push(callout("info", t("answer.english_title"), t("answer.english_text")));
    const identified = Boolean(body.decision) && body.decision.status === "identified";
    const reading = readingCallout(body.question, identified);
    if (reading) parts.push(reading);
    const unread = reading && body.question && (body.question.status === "not_understood" || body.question.status === "ambiguous");
    // The reason of an unknown photograph is always given; a refused question replaces only the generic one.
    if (answer.abstained && (!unread || !identified)) {
      const unknown = body.decision.status !== "identified";
      const reason = unknown
        ? t("answer.unknown_photo")
        : i18n.locale === SOURCE_LOCALE && answer.abstain_reason
          ? answer.abstain_reason
          : t("answer.not_safe");
      parts.push(callout("info", t("answer.none_title"), reason));
    }
    const known = new Set((answer.citations || []).map((citation) => citation.label));
    const claims = (answer.claims || []).length === answer.sentences.length ? answer.claims : null;
    if (answer.sentences.length) {
      parts.push(
        node(
          "ol",
          { className: "claim-list" },
          answer.sentences.map((sentence, index) => claimItem(sentence, claims ? claims[index] : null, known)),
        ),
      );
    }
    for (const notice of answer.notices || []) {
      const title = notice.code === "low_confidence_identification" ? t("result.weak_title") : t("answer.note_title");
      parts.push(callout("caution", title, english("span", "", notice.text)));
    }
    const withheld = (answer.verification_issues || []).length;
    if (withheld) parts.push(callout("caution", t("answer.left_out_title"), t("answer.left_out_text", { count: withheld })));
    if (answer.sentences.length) parts.push(node("p", { className: "answer-footnote", text: t("answer.footnote") }));
    state.shown.answer = { body, question };
    ui.answerBody.replaceChildren(...parts);
    show(ui.answerPlaceholder, false);
    show(ui.answerBody, true);
  }

  // ----- how a question in another language was read (tourism product T2) --------------------------------

  const READ_STATUSES = ["interpreted", "english", "not_understood", "ambiguous"];

  // The language the visitor's question is marked with: the language it was read in, when the service says.
  function questionLanguage(reading) {
    if (!reading || typeof reading.locale !== "string") return {};
    if (reading.status === "english") return { lang: "en" };
    return LOCALES.includes(reading.locale) && reading.locale !== SOURCE_LOCALE ? { lang: reading.locale } : {};
  }

  function weekdayNames(days) {
    const names = days
      .filter((day) => Number.isInteger(day) && day >= 0 && day < 7)
      .map((day) => new Intl.DateTimeFormat(i18n.intl, { weekday: "long", timeZone: "UTC" }).format(new Date(Date.UTC(2024, 0, 1 + day))));
    return names.length ? new Intl.ListFormat(i18n.intl, { style: "long", type: "conjunction" }).format(names) : null;
  }

  // The name of the language a question was read in, in the page's language (Intl.DisplayNames).
  function languageName(code) {
    try {
      return new Intl.DisplayNames(i18n.intl, { type: "language" }).of(code) || code;
    } catch {
      return code;
    }
  }

  function questionType(reading) {
    const key = reading.intent === "dimension" ? `question.dimension_${reading.dimension}` : `question.intent_${reading.intent}`;
    const type = has(key) ? t(key) : humanise(reading.intent);
    const days = Array.isArray(reading.weekdays) ? weekdayNames(reading.weekdays) : null;
    return days ? t("question.days", { type, days }) : type;
  }

  // What the page says about the reading. Nothing for English or an overview; the question itself is never
  // translated or rewritten here: the English form the sources were searched with is shown as English.
  function readingCallout(reading, identified) {
    if (!reading || !READ_STATUSES.includes(reading.status)) return null;
    const language = LOCALES.includes(reading.locale) ? languageName(reading.locale) : String(reading.locale || "");
    if (reading.status === "not_understood") return callout("caution", t("question.not_understood_title"), t("question.not_understood_text", { language }));
    if (reading.status === "ambiguous") return callout("caution", t("question.ambiguous_title"), t("question.ambiguous_text"));
    if (reading.status === "english") return callout("info", t("question.understood_title"), t("question.english"));
    const lines = [...tParts("question.understood", { type: questionType(reading) })];
    // Nothing is searched for a photograph that was not identified: the English form is not shown then.
    if (identified && typeof reading.query === "string" && reading.query) lines.push(" ", ...tParts("question.searched", { query: english("bdi", "", reading.query) }));
    if (reading.review !== "reviewed") lines.push(" ", t("question.draft", { language }));
    return callout("info", t("question.understood_title"), node("span", {}, lines));
  }

  function citedText(sentence, known) {
    const fragment = document.createDocumentFragment();
    let rest = String(sentence);
    while (rest.length) {
      const open = rest.indexOf("[");
      if (open === -1) {
        fragment.append(rest);
        break;
      }
      const close = rest.indexOf("]", open);
      const label = close === -1 ? "" : rest.slice(open + 1, close);
      if (close !== -1 && LABEL.test(label) && known.has(label)) {
        if (open) fragment.append(rest.slice(0, open));
        fragment.append(citeButton(label));
        rest = rest.slice(close + 1);
      } else {
        fragment.append(rest.slice(0, open + 1));
        rest = rest.slice(open + 1);
      }
    }
    return fragment;
  }

  function citeButton(label) {
    const button = node("button", { className: "cite", text: label, attrs: { type: "button", "aria-label": t("answer.cite", { label }) } });
    button.addEventListener("click", () => highlight(label));
    return button;
  }

  function highlight(label) {
    const card = byId(`evidence-${label}`);
    if (!card) return;
    state.highlighted = label;
    markHighlighted();
    card.scrollIntoView({ block: "center", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    card.focus({ preventScroll: true });
  }

  // The cited card the visitor last went to stays marked when the evidence is drawn again in another language.
  function markHighlighted() {
    for (const other of document.querySelectorAll(".card.is-highlighted")) other.classList.remove("is-highlighted");
    const card = state.highlighted ? byId(`evidence-${state.highlighted}`) : null;
    if (card) card.classList.add("is-highlighted");
  }

  function checkResult(key, verification, claim) {
    const value = verification[key];
    const result = has(`check.result_${value}`) ? t(`check.result_${value}`) : humanise(value);
    // The service reports this check as passed for a statement that quotes nothing; say that it quotes nothing.
    return key === "verbatim_integrity" && !claim.quote ? t("check.nothing_quoted", { result }) : result;
  }

  function claimItem(sentence, claim, known) {
    const text = english("p", "claim-text", null);
    text.append(citedText(sentence, known));
    const item = node("li", { className: "claim" }, [text]);
    if (!claim) return item;
    const kind = `claim.kind_${claim.kind}`;
    const tags = [node("span", { className: "tag", text: has(kind) ? t(kind) : humanise(claim.kind) })];
    if (claim.as_of) {
      const date = formatDate(claim.as_of);
      tags.push(node("span", { className: claim.time_sensitive ? "tag tag-caution" : "tag", text: t(claim.time_sensitive ? "claim.as_of_changed" : "claim.as_of", { date }) }));
    } else if (claim.time_sensitive) {
      tags.push(node("span", { className: "tag tag-caution", text: t("claim.may_change") }));
    }
    if (claim.disputed) tags.push(node("span", { className: "tag tag-caution", text: t("claim.disputed") }));
    if (claim.scope === "site" || claim.scope === "mention") tags.push(node("span", { className: "tag", text: t(`claim.scope_${claim.scope}`) }));
    const others = (claim.corroborated_by || []).length;
    if (others) tags.push(node("span", { className: "tag", text: t("claim.corroborated", { count: others }) }));
    item.append(node("div", { className: "claim-meta" }, tags));
    if (claim.verification) {
      const verification = claim.verification;
      item.append(
        node("details", { className: "details" }, [
          node("summary", { text: t("claim.checks") }),
          node(
            "ul",
            { className: "check-list" },
            CHECKS.map((key) => node("li", {}, [node("span", { text: t(`check.${key}`) }), node("span", { text: checkResult(key, verification, claim) })])),
          ),
          node("p", { className: "fine-print" }, [english("span", "", verification.reason), " ", t("claim.checks_note")]),
        ]),
      );
    }
    return item;
  }

  // ----- evidence --------------------------------------------------------------------------------------

  function citedFirst(items, idOf, labels) {
    const order = (item) => {
      const label = labels.get(idOf(item));
      return label ? Number(label.slice(1)) : Number.MAX_SAFE_INTEGER;
    };
    return items.map((item, index) => [item, index]).sort((a, b) => order(a[0]) - order(b[0]) || a[1] - b[1]).map(([item]) => item);
  }

  function renderEvidence(visual, text, labels, identified) {
    const answered = labels.size > 0;
    const photographs = citedFirst(visual, (item) => item.image_id, labels);
    const passages = citedFirst(text, (item) => item.chunk_id, labels);
    ui.visualList.replaceChildren(...photographs.map((item, index) => visualCard(item, index, labels, answered)));
    ui.textList.replaceChildren(...passages.map((item) => textCard(item, labels)));
    show(ui.visualGroup, visual.length > 0);
    show(ui.textGroup, text.length > 0);
    const any = visual.length + text.length > 0;
    show(ui.evidenceBody, any);
    show(ui.evidencePlaceholder, !any);
    if (!any) ui.evidencePlaceholder.textContent = t(identified ? "evidence.none_identified" : "evidence.none_unknown");
    state.shown.evidence = [visual, text, labels, identified];
    markHighlighted();
  }

  function cardLabel(label, fallback) {
    return node("span", { className: label ? "card-label" : "card-label card-label-uncited", text: label || fallback });
  }

  function cardShell(label) {
    const attrs = { tabindex: "-1" };
    if (label) attrs.id = `evidence-${label}`;
    return node("li", { className: "card", attrs });
  }

  function viewName(viewType) {
    return has(`view.${viewType}`) ? t(`view.${viewType}`) : humanise(viewType);
  }

  function sourceLink(url, key) {
    const host = hostOf(url);
    return host ? externalLink(url, tParts(key, { host })) : null;
  }

  function visualCard(item, index, labels, answered) {
    const label = labels.get(item.image_id) || null;
    const card = cardShell(label);
    const view = viewName(item.view_type);
    const name = landmarkName(item.landmark_id);
    const missing = node("div", { className: "card-image-missing", text: t("card.no_preview") });
    const reduced = typeof item.thumbnail_url === "string" && item.thumbnail_url.startsWith(THUMBNAIL_PREFIX);
    if (reduced) {
      const image = node("img", {
        className: "card-image",
        attrs: { src: item.thumbnail_url, alt: t("card.image_alt", { name, view: view.toLocaleLowerCase(i18n.intl) }), loading: "lazy" },
      });
      image.addEventListener("error", () => image.replaceWith(missing));
      card.append(image);
    } else {
      card.append(missing);
    }
    const body = node("div", { className: "card-body" }, [
      node("div", { className: "card-head" }, [
        cardLabel(label, answered ? t("card.not_cited") : t("card.photograph", { number: index + 1 })),
        node("span", { className: "card-fact", text: t("card.similarity", { score: fixed(item.similarity) }) }),
      ]),
      node("div", { className: "card-title" }, tParts("card.title", { name, view })),
      item.attribution_text ? english("p", "card-credit", item.attribution_text) : node("p", { className: "card-credit", text: t("card.no_attribution") }),
      node("p", { className: "card-credit" }, tParts(reduced ? "card.license_reduced" : "card.license", { license: item.license })),
    ]);
    const link = sourceLink(item.source_url, "card.source_page");
    if (link) body.append(node("p", { className: "card-credit" }, [link]));
    card.append(body);
    return card;
  }

  function textCard(item, labels) {
    const label = labels.get(item.chunk_id) || null;
    const card = cardShell(label);
    const passage = english("p", "card-passage is-clamped", item.text);
    const toggle = node("button", { className: "text-button", text: t("card.show_full"), attrs: { type: "button", "aria-expanded": "false" } });
    toggle.addEventListener("click", () => {
      const clamped = passage.classList.toggle("is-clamped");
      toggle.textContent = clamped ? t("card.show_full") : t("card.show_less");
      toggle.setAttribute("aria-expanded", String(!clamped));
    });
    const scope = item.scope === "site" || item.scope === "mention" ? t(`claim.scope_${item.scope}`) : null;
    const fact = i18n.locale === SOURCE_LOCALE
      ? [[item.section, scope].filter(Boolean).join(" · ")]
      : [item.section ? isolate(item.section, "en") : null, item.section && scope ? " · " : null, scope].filter(Boolean);
    const body = node("div", { className: "card-body" }, [
      node("div", { className: "card-head" }, [cardLabel(label, t("card.retrieved")), node("span", { className: "card-fact" }, fact)]),
      passage,
      toggle,
      english("p", "card-credit", item.attribution_text),
      node("p", { className: "card-credit" }, tParts("card.license", { license: item.license })),
    ]);
    const link = sourceLink(item.source_url, "card.read_source");
    if (link) body.append(node("p", { className: "card-credit" }, [link]));
    card.append(body);
    return card;
  }

  // ----- discovery (tourism product T4) ----------------------------------------------------------------

  const MAX_QUERY_CHARS = 80;
  const MAX_STOPS = 20;
  const MAX_LANDMARKS = 500;
  const MAX_SOURCES = 50;
  const LANDMARK_ID = /^lm_[a-z0-9_]{1,80}$/;
  const ITEM = /^Q[0-9]{1,12}$/;
  const LANDMARK_PATH = "/v1/landmarks/";
  // A landmark's sources that have not arrived after this long are given up, and can be asked for again.
  const SOURCES_TIMEOUT_MS = 20000;
  // The count is spoken once typing pauses this long, and only when it changed.
  const ANNOUNCE_DELAY_MS = 500;

  // Discovery and the itinerary, drawn after the rest of the page and apart from it: nothing in them can mark
  // the service unavailable or leave the page half drawn; a focus inside the itinerary returns to the control
  // that took its place (a focus inside the discovery list is kept by renderDiscover).
  function drawPlanning() {
    const keep = focusPath(ui.itineraryList);
    try {
      renderDiscover();
      renderItinerary();
      refocus(keep);
    } catch {
      ui.discoverCount.textContent = t("discover.unavailable");
    }
  }

  // A day the page shows: YYYY-MM-DD at the start of the text, and a real day of the calendar (a month 13 or
  // a 30 February is not rolled over into another date).
  function realDay(value) {
    const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(typeof value === "string" ? value : "");
    if (!match) return false;
    const [year, month, day] = match.slice(1).map(Number);
    const date = new Date(Date.UTC(year, month - 1, day));
    return date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
  }

  // The landmarks the page may list: distinct landmark ids, whatever the service sent, at most MAX_LANDMARKS;
  // worked out once per catalogue (every entry already has a site, a region and typed fields).
  function discoverable() {
    const catalogue = state.catalogue;
    if (state.discoverCache.from === catalogue) return state.discoverCache.list;
    const seen = new Set();
    const found = [];
    for (const entry of catalogue ? catalogue.landmarks : []) {
      if (found.length >= MAX_LANDMARKS) break;
      if (!LANDMARK_ID.test(entry.id) || seen.has(entry.id)) continue;
      seen.add(entry.id);
      found.push(entry);
    }
    state.discoverCache = { from: catalogue, list: found };
    return found;
  }

  // A location the page shows: finite, north and east (Egypt), of the monument or of its site, recorded by a
  // named source with an http(s) address, a cited item and a retrieval date, and in the one validation state
  // the page can word (one source, not cross-checked). Anything else is shown as not available.
  function locationOf(entry) {
    const location = entry && entry.location;
    if (!location) return null;
    const { latitude, longitude } = location;
    if (typeof latitude !== "number" || typeof longitude !== "number" || !Number.isFinite(latitude) || !Number.isFinite(longitude)) return null;
    if (latitude < 0 || latitude > 90 || longitude < 0 || longitude > 180) return null;
    if (location.scope !== "landmark" && location.scope !== "site") return null;
    if (location.validation !== "single_source" || typeof location.item !== "string" || !ITEM.test(location.item)) return null;
    if (typeof location.source_publisher !== "string" || !location.source_publisher.trim() || !hostOf(location.source_url)) return null;
    if (!realDay(location.retrieved_at)) return null;
    return location;
  }

  // Text for matching: no case, accents, Arabic short vowels or tatweel, one form of alef, ya and ta marbuta,
  // no punctuation.
  function fold(text) {
    return String(text || "")
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[\u064b-\u065f\u0670\u0640]/g, "")
      .replace(/[\u0622\u0623\u0625\u0671]/g, "\u0627")
      .replace(/\u0649/g, "\u064a")
      .replace(/\u0629/g, "\u0647")
      .toLocaleLowerCase("en")
      .replace(/[^\p{L}\p{N}]+/gu, " ")
      .trim();
  }

  function draftNames(entity) {
    const names = i18n.names && entity && own(i18n.names.names, entity.id) ? i18n.names.names[entity.id] : null;
    return names && typeof names === "object" ? Object.values(names).filter((name) => typeof name === "string") : [];
  }

  // The landmark's own names: English, Arabic, its aliases and the draft French and Spanish names.
  function nameText(entry) {
    return ` ${[entry.name_en, entry.name_ar, ...entry.aliases_en, ...draftNames(entry)].map(fold).join(" ")} `;
  }

  // Everything a visitor may search a landmark by: its names, and those of its site and region.
  function searchText(entry) {
    const places = [entry.site, entry.region].flatMap((place) => [place.name_en, place.name_ar, ...draftNames(place)]);
    return `${nameText(entry)}${places.map(fold).join(" ")} `;
  }

  function kindKey(kind) {
    return `kind.${String(kind || "").toLowerCase().replace(/[^a-z0-9]+/g, "_")}`;
  }

  // The kind of monument in the page's language; a kind the catalogs do not name stays the registry's English.
  function kindText(kind) {
    return has(kindKey(kind)) ? t(kindKey(kind)) : humanise(kind);
  }

  function kindName(kind) {
    return has(kindKey(kind)) ? kindText(kind) : isolate(kindText(kind), "en");
  }

  function queryWords() {
    return fold(state.discover.query).split(" ").filter(Boolean);
  }

  function matching() {
    const words = queryWords();
    return discoverable().filter((entry) => {
      if (state.discover.region && entry.region.id !== state.discover.region) return false;
      if (state.discover.kind && entry.kind !== state.discover.kind) return false;
      if (!words.length) return true;
      const text = searchText(entry);
      return words.every((word) => text.includes(word));
    });
  }

  // The landmarks whose own names the query matches: when there are several, the query names more than one
  // landmark and the visitor is asked which one is meant (a match on a region or site name is not a name).
  function namedBy(found) {
    const words = queryWords();
    if (!words.length) return [];
    return found.filter((entry) => words.every((word) => nameText(entry).includes(word)));
  }

  // The name a control and an announcement give a landmark: its name, and its site when another listed
  // landmark has the same name in this language.
  function labelName(entry) {
    const name = placeName(entry).text;
    const shared = discoverable().some((other) => other !== entry && placeName(other).text === name);
    return shared ? `${name}, ${placeName(entry.site).text}` : name;
  }

  // Regions from north to south by the northernmost recorded latitude of their landmarks, and the landmarks
  // of a region likewise; a landmark without a location comes after those with one, in catalogue order.
  function byRegion(entries) {
    const groups = new Map();
    for (const entry of entries) {
      if (!groups.has(entry.region.id)) groups.set(entry.region.id, { region: entry.region, entries: [], north: -Infinity });
      groups.get(entry.region.id).entries.push(entry);
    }
    const north = (entry) => {
      const location = locationOf(entry);
      return location ? location.latitude : -Infinity;
    };
    const ordered = [...groups.values()];
    for (const group of ordered) {
      group.entries.sort((a, b) => north(b) - north(a));
      group.north = group.entries.reduce((highest, entry) => Math.max(highest, north(entry)), -Infinity);
    }
    ordered.sort((a, b) => b.north - a.north);
    return ordered;
  }

  function fillSelect(select, allKey, options, chosen) {
    const all = node("option", { text: t(allKey), attrs: { value: "" } });
    select.replaceChildren(all, ...options.map(([value, label]) => node("option", { text: label, attrs: { value } })));
    select.value = options.some(([value]) => value === chosen) ? chosen : "";
  }

  // The ids of the focused element and of its ancestors inside a list about to be redrawn, nearest first: the
  // first of them that exists after the redraw takes the focus back (a button, else its block, else its card).
  function focusPath(container) {
    const active = document.activeElement;
    if (!active || active === container || !container.contains(active)) return [];
    const ids = [];
    for (let element = active; element && element !== container; element = element.parentElement) {
      if (element.id) ids.push(element.id);
    }
    return ids;
  }

  function refocus(ids) {
    for (const id of ids) {
      const target = byId(id);
      if (target && !target.disabled) {
        if (document.activeElement !== target) target.focus();
        return;
      }
    }
  }

  // ``reason`` is what the visitor changed ("query" or "filter"): only then is the new count spoken, after
  // typing pauses and only when it differs from the last one. Any other redraw says nothing.
  function renderDiscover(reason) {
    const keep = focusPath(ui.discoverResults);
    const entries = discoverable();
    const regions = [];
    const kinds = [];
    for (const entry of entries) {
      // An option holds text only.
      if (!regions.some(([id]) => id === entry.region.id)) regions.push([entry.region.id, placeName(entry.region).text]);
      if (entry.kind && !kinds.some(([kind]) => kind === entry.kind)) kinds.push([entry.kind, kindText(entry.kind)]);
    }
    if (state.filledFor.catalogue !== state.catalogue || state.filledFor.locale !== i18n.locale) {
      fillSelect(ui.discoverRegion, "discover.region_all", regions, state.discover.region);
      fillSelect(ui.discoverKind, "discover.kind_all", kinds, state.discover.kind);
      state.filledFor = { catalogue: state.catalogue, locale: i18n.locale };
    }
    show(ui.discoverFull, state.itinerary.length >= MAX_STOPS);
    ui.discoverFull.textContent = t("itinerary.full", { count: MAX_STOPS });
    if (!state.catalogue) {
      ui.discoverCount.textContent = state.unavailable ? t("discover.unavailable") : t("about.coverage_loading");
      ui.discoverResults.replaceChildren();
      show(ui.discoverEmpty, false);
      return;
    }
    const found = matching();
    const query = state.discover.query.trim();
    const named = namedBy(found);
    const counted = [t("discover.count", { count: found.length })];
    const ambiguous = named.length > 1 ? tParts("discover.ambiguous", { count: named.length, query: node("bdi", { text: query }) }) : null;
    // the ambiguity says the count itself when every landmark shown is one of those it names
    if (!ambiguous) ui.discoverCount.replaceChildren(...counted);
    else if (named.length === found.length) ui.discoverCount.replaceChildren(...ambiguous);
    else ui.discoverCount.replaceChildren(...counted, " ", ...ambiguous);
    show(ui.discoverEmpty, found.length === 0);
    if (!found.length) {
      ui.discoverEmpty.replaceChildren(...(query ? tParts("discover.none", { query: node("bdi", { text: query }) }) : [t("discover.none_filtered")]));
    }
    ui.discoverResults.replaceChildren(
      ...byRegion(found).map((group) =>
        node("div", { className: "region-group" }, [
          nameNode("h3", "region-name", group.region),
          node("ul", { className: "place-list" }, group.entries.map(placeCard)),
        ]),
      ),
    );
    refocus(keep);
    if (reason) speakCount(found.length ? ui.discoverCount.textContent : ui.discoverEmpty.textContent, reason === "query");
  }

  function speakCount(text, later) {
    clearTimeout(state.countTimer);
    state.countTimer = null;
    const say = () => {
      state.countTimer = null;
      if (text === state.announced) return;
      state.announced = text;
      ui.discoverStatus.textContent = text;
    };
    if (later) state.countTimer = setTimeout(say, ANNOUNCE_DELAY_MS);
    else say();
  }

  // Something about the list that a screen reader should hear now (sources loaded or not).
  function speak(text) {
    state.announced = text;
    ui.discoverStatus.textContent = text;
  }

  function coordinates(location) {
    return t("discover.coordinates", { lat: formatNumber(location.latitude, 2), lon: formatNumber(location.longitude, 2) });
  }

  // Where the landmark is: approximate, as one cited source records it (of the monument or of its site), or
  // said to be unavailable. The date is the day the source was retrieved.
  function locationLines(entry) {
    const location = locationOf(entry);
    if (!location) return [node("p", { className: "place-location is-missing", text: t("discover.location_none") })];
    const where = location.scope === "site"
      ? tParts("discover.location_site", { site: placeName(entry.site).text, coordinates: coordinates(location) })
      : tParts("discover.location", { coordinates: coordinates(location) });
    const lines = [
      node("p", { className: "place-location" }, where),
      node("p", { className: "fine-print place-source" }, tParts("discover.location_source", { source: isolate(location.source_publisher, "en"), date: formatDate(location.retrieved_at.slice(0, 10)) })),
    ];
    const link = sourceLink(location.source_url, "card.read_source");
    link.setAttribute("id", `location-link-${entry.id}`);
    lines.push(node("p", { className: "fine-print place-source" }, [link]));
    return lines;
  }

  function placeCard(entry) {
    const inItinerary = state.itinerary.includes(entry.id);
    const name = labelName(entry);
    // the card itself can hold the focus when the control that had it is gone after a redraw
    const card = node("li", { className: "place", attrs: { id: `place-${entry.id}`, tabindex: "-1" } });
    card.append(nameNode("h4", "place-name", entry));
    for (const [className, text, lang, dir] of otherNames(entry)) card.append(node("p", { className: `place-alt ${className}`, text, attrs: { lang, dir } }));
    card.append(node("p", { className: "place-meta" }, tParts("discover.meta", { site: placeName(entry.site).text, kind: kindName(entry.kind) })));
    card.append(...locationLines(entry));
    card.append(sourcesBlock(entry));
    // never disabled: with a full itinerary, pressing it says why nothing was added
    const add = node("button", {
      className: `button ${inItinerary ? "button-quiet" : "button-primary"} add-stop`,
      text: t(inItinerary ? "discover.remove" : "discover.add"),
      attrs: { type: "button", id: `add-${entry.id}`, "aria-label": t(inItinerary ? "discover.remove_label" : "discover.add_label", { name }) },
    });
    add.addEventListener("click", () => (state.itinerary.includes(entry.id) ? removeStop(entry.id, `add-${entry.id}`) : addStop(entry.id)));
    card.append(node("div", { className: "actions" }, [add]));
    return card;
  }

  // The landmark's sources, from GET /v1/landmarks/{id}, only once the visitor asks for them.
  function sourcesBlock(entry) {
    const name = labelName(entry);
    const box = node("div", { className: "place-sources", attrs: { id: `sources-${entry.id}`, tabindex: "-1", role: "group", "aria-label": t("discover.sources_box_label", { name }) } });
    const loaded = state.details.get(entry.id);
    if (!state.sourcesShown.has(entry.id) || !loaded) {
      const button = node("button", {
        className: "text-button",
        text: t("discover.sources_show"),
        attrs: { type: "button", id: `show-sources-${entry.id}`, "aria-label": t("discover.sources_show_label", { name }) },
      });
      button.addEventListener("click", () => loadSources(entry.id));
      box.append(button);
      return box;
    }
    if (loaded.status === "loading") {
      box.append(node("p", { className: "fine-print", text: t("discover.sources_loading") }));
      return box;
    }
    if (loaded.status === "failed") {
      const retry = node("button", {
        className: "text-button",
        text: t("request.retry"),
        attrs: { type: "button", id: `retry-sources-${entry.id}`, "aria-label": t("discover.sources_retry_label", { name }) },
      });
      retry.addEventListener("click", () => loadSources(entry.id));
      box.append(node("p", { className: "message message-error", text: t("discover.sources_failed") }), retry);
      return box;
    }
    box.append(node("h5", { className: "place-sources-title", text: t("discover.sources_title") }));
    if (!loaded.sources.length) {
      box.append(node("p", { className: "fine-print", text: t("discover.sources_none") }));
      return box;
    }
    box.append(
      node(
        "ul",
        { className: "source-list" },
        loaded.sources.map((source, index) => {
          const parts = [english("span", "source-title", source.title)];
          if (source.publisher) parts.push(" · ", isolate(source.publisher, "en"));
          const item = node("li", {}, [node("p", { className: "source-name" }, parts)]);
          if (source.license) item.append(node("p", { className: "fine-print" }, tParts("card.license", { license: source.license })));
          if (realDay(source.retrieved_at)) item.append(node("p", { className: "fine-print", text: t("discover.retrieved", { date: formatDate(source.retrieved_at.slice(0, 10)) }) }));
          const link = sourceLink(source.url, "card.read_source");
          if (link) {
            link.setAttribute("id", `source-link-${entry.id}-${index}`);
            item.append(node("p", { className: "fine-print" }, [link]));
          }
          return item;
        }),
      ),
    );
    return box;
  }

  // A landmark's sources as the page shows them: the detail must be about the landmark asked for; each
  // source is an object with a title, and the fields shown are text (anything else is left out).
  function readSources(body, landmarkId) {
    if (!body || typeof body !== "object" || body.id !== landmarkId || !Array.isArray(body.sources)) return { status: "failed" };
    const sources = body.sources
      .filter((source) => source !== null && typeof source === "object" && !Array.isArray(source))
      .slice(0, MAX_SOURCES)
      .map((source) => ({
        title: textOf(source.title),
        publisher: textOf(source.publisher),
        license: textOf(source.license),
        url: textOf(source.url),
        retrieved_at: textOf(source.retrieved_at),
      }))
      .filter((source) => source.title);
    return { status: "ready", sources };
  }

  async function loadSources(landmarkId) {
    const entry = entryOf(landmarkId);
    if (!entry) return;
    state.sourcesShown.add(landmarkId);
    const known = state.details.get(landmarkId);
    if (known && known.status !== "failed") return;
    state.details.set(landmarkId, { status: "loading" });
    // the button pressed is replaced by the box that is loading, which keeps the focus (renderDiscover)
    renderDiscover();
    speak(t("discover.sources_loading_named", { name: labelName(entry) }));
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), SOURCES_TIMEOUT_MS);
    let loaded;
    try {
      loaded = readSources(await call(`${LANDMARK_PATH}${landmarkId}`, { signal: controller.signal }), landmarkId);
    } catch {
      loaded = { status: "failed" };
    } finally {
      clearTimeout(timer);
    }
    state.details.set(landmarkId, loaded);
    renderDiscover();
    const name = labelName(entry);
    speak(t(loaded.status === "ready" ? "discover.sources_ready" : "discover.sources_failed_named", { name }));
  }

  // ----- itinerary (tourism product T4) ----------------------------------------------------------------

  function announce(text) {
    ui.itineraryStatus.textContent = text;
  }

  function entryOf(landmarkId) {
    return discoverable().find((entry) => entry.id === landmarkId) || null;
  }

  function addStop(landmarkId) {
    const entry = entryOf(landmarkId);
    if (!entry) return;
    const name = labelName(entry);
    if (state.itinerary.includes(landmarkId)) {
      announce(t("itinerary.duplicate", { name }));
      return;
    }
    if (state.itinerary.length >= MAX_STOPS) {
      announce(t("itinerary.full", { count: MAX_STOPS }));
      return;
    }
    state.itinerary.push(landmarkId);
    state.undo = null;
    redrawPlan(`add-${landmarkId}`);
    announce(t("itinerary.added", { name, number: state.itinerary.length }));
  }

  function removeStop(landmarkId, returnTo) {
    const index = state.itinerary.indexOf(landmarkId);
    if (index === -1) return;
    const entry = entryOf(landmarkId);
    state.itinerary.splice(index, 1);
    state.undo = null;
    // From the itinerary, the focus goes to the stop that took this one's place, else the one before, else
    // the itinerary's heading; from a landmark card, it stays on that card's button.
    const next = state.itinerary[index] || state.itinerary[index - 1] || null;
    redrawPlan(returnTo || (next ? `stop-remove-${next}` : "itinerary-title"));
    announce(t("itinerary.removed", { name: entry ? labelName(entry) : landmarkId }));
  }

  function moveStop(landmarkId, step) {
    const index = state.itinerary.indexOf(landmarkId);
    const target = index + step;
    if (index === -1 || target < 0 || target >= state.itinerary.length) return;
    [state.itinerary[index], state.itinerary[target]] = [state.itinerary[target], state.itinerary[index]];
    state.undo = null;
    const last = target === 0 || target === state.itinerary.length - 1;
    const direction = step < 0 ? "up" : "down";
    const other = step < 0 ? "down" : "up";
    redrawPlan(`stop-${last ? other : direction}-${landmarkId}`);
    const entry = entryOf(landmarkId);
    announce(t("itinerary.moved", { name: entry ? labelName(entry) : landmarkId, number: target + 1 }));
  }

  // Clearing can be undone until the itinerary changes again: the focus goes to the button that does it.
  function clearItinerary() {
    if (!state.itinerary.length) return;
    state.undo = state.itinerary.slice();
    state.itinerary = [];
    redrawPlan("itinerary-undo");
    announce(t("itinerary.cleared"));
  }

  function undoClear() {
    if (!state.undo || state.itinerary.length) return;
    state.itinerary = state.undo.filter((landmarkId) => entryOf(landmarkId)).slice(0, MAX_STOPS);
    state.undo = null;
    redrawPlan("itinerary-title");
    announce(t("itinerary.restored", { count: state.itinerary.length }));
  }

  // Both lists are redrawn (a card says whether its landmark is in the itinerary) and the focus goes to the
  // control that took the place of the one the visitor pressed.
  function redrawPlan(focusId) {
    renderItinerary();
    renderDiscover();
    const target = focusId ? byId(focusId) : null;
    if (target && !target.disabled && !target.hidden) target.focus();
  }

  function renderItinerary() {
    const stops = state.itinerary.map(entryOf).filter(Boolean);
    show(ui.itineraryEmpty, stops.length === 0);
    show(ui.itineraryClear, stops.length > 0);
    show(ui.itineraryUndo, stops.length === 0 && Boolean(state.undo));
    ui.itineraryList.replaceChildren(...stops.map((entry, index) => stopItem(entry, index, stops.length)));
  }

  function stopButton(kind, entry, disabled, handler) {
    const keys = { up: ["itinerary.up", "itinerary.up_label"], down: ["itinerary.down", "itinerary.down_label"], remove: ["itinerary.remove", "itinerary.remove_label"] }[kind];
    const button = node("button", {
      className: "button button-quiet stop-button",
      text: t(keys[0]),
      attrs: { type: "button", id: `stop-${kind}-${entry.id}`, "aria-label": t(keys[1], { name: labelName(entry) }) },
    });
    button.disabled = disabled;
    button.addEventListener("click", handler);
    return button;
  }

  function stopItem(entry, index, count) {
    const location = locationOf(entry);
    const item = node("li", { className: "stop", attrs: { id: `stop-${entry.id}` } });
    item.append(
      node("p", { className: "stop-number", text: t("itinerary.stop", { number: index + 1 }) }),
      nameNode("h3", "stop-name", entry),
      node("p", { className: "stop-meta" }, tParts("result.where", { site: placeName(entry.site).text, region: placeName(entry.region).text })),
      location
        ? node("p", { className: "stop-fact" }, tParts(location.scope === "site" ? "itinerary.location_site" : "itinerary.location", { coordinates: coordinates(location) }))
        : node("p", { className: "stop-fact is-missing", text: t("itinerary.location_none") }),
      node("p", { className: "stop-fact", text: t("itinerary.visiting") }),
      node("div", { className: "stop-actions" }, [
        stopButton("up", entry, index === 0, () => moveStop(entry.id, -1)),
        stopButton("down", entry, index === count - 1, () => moveStop(entry.id, 1)),
        stopButton("remove", entry, false, () => removeStop(entry.id)),
      ]),
    );
    return item;
  }

  start();
})();
