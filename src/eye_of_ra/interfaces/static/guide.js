// Blitz: Eye of Ra guest guide (tourism product T6, D-045). Development preview on this computer only.
//
// A separate page, /guide?x=<code>, with its own script and translation catalogs (/static/locales/guide/).
// It shows one organisation's guide to a guest without any account: the organisation's own words, labelled
// as such, and its places by name, with their cited sources on request. It counts nothing unless the guest
// agrees: no counting request is made before the guest chooses, and none after the guest declines or stops
// it. Nothing is stored on the device (no cookie, storage or identifier); an event carries a random key made
// for that event alone. Everything the service returns is written as text, never as markup.
"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  const SOURCE = "en";
  const LOCALES = ["en", "fr", "es", "ar"];
  const CODE = /^[a-z2-7]{26}$/;
  const LANDMARK = /^lm_[a-z0-9_]{1,80}$/;
  const MAX_STOPS = 20;
  const MAX_SOURCES = 20;
  const PLACEHOLDER = /\{([a-z_][a-z0-9_]*)\}/g;

  const ui = {
    language: byId("guide-language"),
    draftNotice: byId("guide-draft"),
    status: byId("guide-status"),
    body: byId("guide-body"),
    partner: byId("guide-partner"),
    title: byId("guide-title"),
    label: byId("guide-label"),
    note: byId("guide-note"),
    stops: byId("guide-stops"),
    problem: byId("guide-problem"),
    home: byId("guide-home"),
    counting: byId("counting"),
    countingAsk: byId("counting-ask"),
    countingKept: byId("counting-kept"),
    countingShown: byId("counting-shown"),
    countingYes: byId("counting-yes"),
    countingNo: byId("counting-no"),
    countingStatus: byId("counting-status"),
  };

  const i18n = { locale: SOURCE, intl: SOURCE, catalogs: new Map(), names: null };
  const state = {
    code: null,
    status: "loading", // loading, ready, invalid, unavailable or failed
    guide: null,
    landmarks: new Map(),
    details: new Map(),
    consent: "ask", // ask, granted or declined: only "granted" ever sends a counting request
    counted: { opened: false, viewed: new Set() },
    message: null,
  };

  // ----- words -----------------------------------------------------------------------------------------

  function own(object, key) {
    return object !== null && typeof object === "object" && Object.prototype.hasOwnProperty.call(object, key);
  }

  function lookup(key) {
    for (const code of [i18n.locale, SOURCE]) {
      const catalog = i18n.catalogs.get(code);
      if (catalog && own(catalog.messages, key)) return catalog.messages[key];
    }
    return null;
  }

  function has(key) {
    return lookup(key) !== null;
  }

  function form(key, params) {
    const message = lookup(key);
    if (message === null) return key;
    if (typeof message === "string") return message;
    const category = new Intl.PluralRules(i18n.intl).select(typeof params.count === "number" ? params.count : 0);
    return String(own(message, category) ? message[category] : message.other);
  }

  function number(value) {
    return new Intl.NumberFormat(i18n.intl, { useGrouping: false }).format(value);
  }

  function shown(value) {
    return typeof value === "number" ? number(value) : String(value);
  }

  function t(key, params = {}) {
    return form(key, params).replace(PLACEHOLDER, (whole, name) => (own(params, name) ? shown(params[name]) : whole));
  }

  // A message as text and elements: a value that is an element (the organisation's words, isolated) is put
  // in its place as it is, never as text that could be read as markup.
  function parts(key, params = {}) {
    const text = form(key, params);
    const found = [];
    let last = 0;
    for (const match of text.matchAll(PLACEHOLDER)) {
      if (match.index > last) found.push(text.slice(last, match.index));
      const value = own(params, match[1]) ? params[match[1]] : match[0];
      found.push(value !== null && typeof value === "object" ? value : shown(value));
      last = match.index + match[0].length;
    }
    if (last < text.length) found.push(text.slice(last));
    return found;
  }

  async function getJson(path) {
    const response = await fetch(path, { headers: { Accept: "application/json" }, credentials: "omit", cache: "no-store" });
    let body = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }
    if (!response.ok) return { failed: body && typeof body.code === "string" ? body.code : "http_error" };
    return body === null ? { failed: "unreadable" } : { body };
  }

  async function loadCatalog(code) {
    if (i18n.catalogs.has(code)) return true;
    try {
      const { body } = await getJson(`/static/locales/guide/${code}.json`);
      if (!body || body.locale !== code || !own(body, "messages") || (body.direction !== "ltr" && body.direction !== "rtl")) return false;
      i18n.catalogs.set(code, body);
      return true;
    } catch {
      return false;
    }
  }

  // The French and Spanish draft names of the landmarks, sites and regions (tourism product T1).
  async function loadNames() {
    if (i18n.names) return;
    try {
      const { body } = await getJson("/static/locales/landmarks.json");
      i18n.names = body && own(body, "names") ? body.names : null;
    } catch {
      i18n.names = null;
    }
  }

  function requestedLocale() {
    let asked = null;
    try {
      asked = new URLSearchParams(location.search).get("lang");
    } catch {
      asked = null;
    }
    if (LOCALES.includes(asked)) return asked;
    for (const tag of (navigator && navigator.languages) || []) {
      const base = String(tag || "").toLowerCase().split("-")[0];
      if (LOCALES.includes(base)) return base;
    }
    return SOURCE;
  }

  function requestedCode() {
    try {
      const value = new URLSearchParams(location.search).get("x");
      return CODE.test(value || "") ? value : null;
    } catch {
      return null;
    }
  }

  async function useLocale(code) {
    const wanted = LOCALES.includes(code) ? code : SOURCE;
    const loaded = (await loadCatalog(wanted)) ? wanted : (await loadCatalog(SOURCE)) ? SOURCE : null;
    if (loaded === null) return;
    if (loaded === "fr" || loaded === "es") await loadNames();
    const catalog = i18n.catalogs.get(loaded);
    i18n.locale = loaded;
    i18n.intl = typeof catalog.intl_locale === "string" ? catalog.intl_locale : loaded;
    document.documentElement.setAttribute("lang", loaded);
    document.documentElement.setAttribute("dir", catalog.direction);
    if (ui.language) ui.language.value = loaded;
    show(ui.draftNotice, catalog.review !== "source");
    try {
      // the guide's code stays in the address with the language: reloading opens the same guide
      history.replaceState(null, "", state.code ? `?x=${state.code}&lang=${loaded}` : `?lang=${loaded}`);
    } catch {
      // the address cannot be changed here; the page is still shown in the chosen language
    }
    if (ui.home) ui.home.setAttribute("href", `/?lang=${loaded}`);
    applyStatic();
    render();
    if (state.message && ui.countingStatus) ui.countingStatus.textContent = t(state.message);
  }

  function applyStatic() {
    for (const element of document.querySelectorAll("[data-i18n]")) {
      const key = element.getAttribute("data-i18n");
      if (has(key)) element.textContent = t(key);
    }
    const title = lookup("guide.page_title");
    if (typeof title === "string") document.title = title;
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

  function show(element, visible) {
    if (element) element.hidden = !visible;
  }

  function textOf(value) {
    return typeof value === "string" ? value : "";
  }

  // A name in the page's language with the language it is written in: Arabic from the catalogue, French and
  // Spanish from the draft names, English otherwise.
  function nameOf(entity) {
    if (!entity) return { text: "", lang: SOURCE };
    if (i18n.locale === "ar" && textOf(entity.name_ar)) return { text: entity.name_ar, lang: "ar" };
    const drafts = i18n.names && own(i18n.names, entity.id) ? i18n.names[entity.id] : null;
    if (drafts && own(drafts, i18n.locale) && typeof drafts[i18n.locale] === "string") return { text: drafts[i18n.locale], lang: i18n.locale };
    return { text: textOf(entity.name_en) || textOf(entity.id), lang: SOURCE };
  }

  function named(tag, className, entity) {
    const name = nameOf(entity);
    return node(tag, { className, text: name.text, attrs: { lang: name.lang, dir: name.lang === "ar" ? "rtl" : "ltr" } });
  }

  // An http(s) address of a cited source as the browser reads it, or null: nothing else becomes a link.
  function webAddress(value) {
    try {
      const url = new URL(textOf(value));
      return url.protocol === "https:" || url.protocol === "http:" ? url.href : null;
    } catch {
      return null;
    }
  }

  // Text of the organisation's or of a source, in its own direction inside a sentence of any direction.
  function isolated(text, lang) {
    return node("bdi", { text, attrs: lang ? { lang, dir: "auto" } : { dir: "auto" } });
  }

  // ----- the guide ---------------------------------------------------------------------------------------

  function readGuide(body) {
    if (!body || typeof body !== "object" || !Array.isArray(body.stops)) return null;
    const counting = body.counting && typeof body.counting === "object" ? body.counting : {};
    const kept = Number.isInteger(counting.kept_days) && counting.kept_days > 0 ? counting.kept_days : null;
    const shown = Number.isInteger(counting.shown_from) && counting.shown_from > 0 ? counting.shown_from : null;
    if (kept === null || shown === null) return null;
    const stops = [];
    for (const stop of body.stops) if (LANDMARK.test(textOf(stop)) && !stops.includes(stop) && stops.length < MAX_STOPS) stops.push(stop);
    return { partner: textOf(body.partner_name), label: textOf(body.label), title: textOf(body.title), note: textOf(body.note), stops, kept, shown };
  }

  async function loadLandmarks() {
    try {
      const { body } = await getJson("/v1/landmarks");
      for (const entry of body && Array.isArray(body.landmarks) ? body.landmarks : []) {
        if (entry && LANDMARK.test(textOf(entry.id))) state.landmarks.set(entry.id, entry);
      }
    } catch {
      state.landmarks = new Map();
    }
  }

  async function open() {
    state.code = requestedCode();
    if (!state.code) {
      state.status = "invalid";
      render();
      return;
    }
    let answer;
    try {
      answer = await getJson(`/v1/guest/guides/${state.code}`);
    } catch {
      answer = { failed: "network" };
    }
    const guide = answer.body ? readGuide(answer.body) : null;
    if (!guide) {
      state.status = answer.failed === "not_found" ? "invalid" : answer.failed === "guide_unavailable" ? "unavailable" : "failed";
      render();
      return;
    }
    await loadLandmarks();
    state.guide = guide;
    state.status = "ready";
    render();
    if (ui.title) ui.title.focus();
  }

  // A place's cited sources, from GET /v1/landmarks/{id}, only when the guest asks for them; opening them is
  // the one place view that may be counted, once per place, and only with the guest's agreement.
  async function showSources(landmarkId) {
    if (!state.guide || !state.guide.stops.includes(landmarkId)) return;
    const known = state.details.get(landmarkId);
    if (known && known.status !== "failed") return;
    state.details.set(landmarkId, { status: "loading" });
    render();
    sendEvent("landmark_viewed", landmarkId);
    let loaded = { status: "failed" };
    try {
      const { body } = await getJson(`/v1/landmarks/${landmarkId}`);
      if (body && body.id === landmarkId && Array.isArray(body.sources)) {
        const sources = body.sources
          .filter((source) => source && typeof source === "object" && typeof source.title === "string" && source.title)
          .slice(0, MAX_SOURCES)
          .map((source) => ({ title: source.title, publisher: textOf(source.publisher), license: textOf(source.license), url: textOf(source.url) }));
        loaded = { status: "ready", sources };
      }
    } catch {
      loaded = { status: "failed" };
    }
    state.details.set(landmarkId, loaded);
    render();
    const box = byId(`sources-${landmarkId}`);
    if (box) box.focus();
  }

  // ----- counting, only with the guest's agreement --------------------------------------------------------

  function newKey() {
    const cryptoApi = typeof crypto !== "undefined" ? crypto : null;
    if (!cryptoApi || typeof cryptoApi.getRandomValues !== "function") return null;
    const bytes = cryptoApi.getRandomValues(new Uint8Array(16));
    const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let bits = 0;
    let value = 0;
    let key = "";
    for (const byte of bytes) {
      value = (value << 8) | byte;
      bits += 8;
      while (bits >= 6) {
        bits -= 6;
        key += alphabet[(value >> bits) & 63];
      }
    }
    if (bits > 0) key += alphabet[(value << (6 - bits)) & 63];
    return key.length === 22 ? key : null;
  }

  // One opening per opening of the page, and one view per place: sent only while the guest's agreement
  // stands, never retried, and nothing the page shows waits for it.
  function sendEvent(kind, landmarkId) {
    if (state.consent !== "granted" || state.status !== "ready" || !state.code) return;
    if (kind === "opened" ? state.counted.opened : state.counted.viewed.has(landmarkId)) return;
    const key = newKey();
    if (key === null) return;
    if (kind === "opened") state.counted.opened = true;
    else state.counted.viewed.add(landmarkId);
    const body = { event: kind, landmark_id: kind === "opened" ? null : landmarkId, key, consent: "granted" };
    fetch(`/v1/guest/guides/${state.code}/events`, {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify(body),
      credentials: "omit",
      cache: "no-store",
    }).catch(() => {});
  }

  // Counting is asked for only when the page can say what it would keep: without its texts (a catalog that
  // did not load), the question is not asked and nothing can be agreed to (T6 page review, finding 1).
  const CONSENT_TEXTS = ["counting.ask", "counting.what", "counting.never", "counting.kept", "counting.shown", "counting.allow", "counting.decline", "counting.stop"];

  function worded() {
    return CONSENT_TEXTS.every(has);
  }

  function decide(granted) {
    if (state.status !== "ready" || !worded()) return;
    state.consent = granted ? "granted" : "declined";
    state.message = granted ? "counting.granted" : "counting.declined";
    render();
    // said once, when the guest chooses (and again only in another language): not at every redraw
    ui.countingStatus.textContent = t(state.message);
    if (granted) sendEvent("opened");
    const next = granted ? ui.countingNo : ui.countingYes;
    if (next && !next.hidden) next.focus();
  }

  // ----- drawing ---------------------------------------------------------------------------------------

  function sourcesBlock(landmarkId, name) {
    const box = node("div", { className: "guide-sources", attrs: { id: `sources-${landmarkId}`, tabindex: "-1" } });
    const loaded = state.details.get(landmarkId);
    if (!loaded || loaded.status === "failed") {
      if (loaded) box.append(node("p", { className: "message message-error", text: t("stop.sources_failed") }));
      // the accessible name starts with the visible words (WCAG 2.5.3; T6 page review, finding 4)
      const button = node("button", { className: "button button-quiet", text: t(loaded ? "stop.sources_retry" : "stop.sources_show"), attrs: { type: "button", id: `show-${landmarkId}`, "aria-label": t(loaded ? "stop.retry_label" : "stop.sources_label", { name }) } });
      button.addEventListener("click", () => showSources(landmarkId));
      box.append(button);
      return box;
    }
    if (loaded.status === "loading") {
      box.append(node("p", { className: "fine-print", text: t("stop.sources_loading") }));
      return box;
    }
    box.append(node("h4", { className: "guide-sources-title", text: t("stop.sources_title") }));
    if (!loaded.sources.length) {
      box.append(node("p", { className: "fine-print", text: t("stop.sources_none") }));
      return box;
    }
    box.append(
      node(
        "ul",
        { className: "guide-source-list" },
        loaded.sources.map((source) => {
          const item = node("li", {}, [node("p", { className: "guide-source-name" }, [isolated(source.title, "en"), source.publisher ? " · " : "", source.publisher ? isolated(source.publisher, "en") : ""])]);
          if (source.license) item.append(node("p", { className: "fine-print" }, parts("stop.license", { license: isolated(source.license, "en") })));
          const address = webAddress(source.url);
          if (address) {
            item.append(node("p", { className: "fine-print" }, [node("a", { text: t("stop.read_source"), className: "inline-target", attrs: { href: address, rel: "noopener noreferrer", target: "_blank" } })]));
          }
          return item;
        }),
      ),
    );
    return box;
  }

  function stopItem(landmarkId, index) {
    const entry = state.landmarks.get(landmarkId) || { id: landmarkId, name_en: landmarkId };
    const name = nameOf(entry).text;
    const item = node("li", { className: "guide-stop", attrs: { id: `stop-${landmarkId}` } });
    item.append(node("p", { className: "guide-stop-number", text: t("stop.number", { number: index + 1 }) }), named("h3", "guide-stop-name", entry));
    if (entry.site && entry.region) {
      item.append(node("p", { className: "fine-print" }, [named("span", "", entry.site), ", ", named("span", "", entry.region)]));
    }
    item.append(sourcesBlock(landmarkId, name));
    return item;
  }

  function renderGuide() {
    const guide = state.guide;
    ui.partner.replaceChildren(...parts("guide.partner", { partner: isolated(guide.partner) }));
    ui.title.replaceChildren(isolated(guide.title));
    ui.label.replaceChildren(...parts("guide.label", { label: isolated(guide.label) }));
    show(ui.note, Boolean(guide.note));
    ui.note.replaceChildren(guide.note ? isolated(guide.note) : "");
    ui.stops.replaceChildren(...guide.stops.map(stopItem));
  }

  function renderCounting() {
    const guide = state.guide;
    ui.countingAsk.replaceChildren(...parts("counting.ask", { partner: isolated(guide.partner) }));
    ui.countingKept.textContent = t("counting.kept", { count: guide.kept });
    ui.countingShown.textContent = t("counting.shown", { count: guide.shown });
    show(ui.countingYes, state.consent !== "granted");
    show(ui.countingNo, state.consent !== "declined");
    ui.countingYes.textContent = t(state.consent === "declined" ? "counting.allow_again" : "counting.allow");
    ui.countingNo.textContent = t(state.consent === "granted" ? "counting.stop" : "counting.decline");
  }

  function render() {
    const ready = state.status === "ready" && Boolean(state.guide);
    show(ui.body, ready);
    show(ui.counting, ready && worded());
    show(ui.problem, state.status !== "ready" && state.status !== "loading");
    ui.status.textContent = state.status === "loading" ? t("guide.loading") : "";
    if (state.status !== "ready" && state.status !== "loading") {
      ui.problem.textContent = t(state.status === "invalid" ? "guide.invalid" : state.status === "unavailable" ? "guide.unavailable" : "guide.failed");
    }
    if (!ready) {
      for (const element of [ui.partner, ui.title, ui.label, ui.note, ui.stops]) element.replaceChildren();
      return;
    }
    renderGuide();
    renderCounting();
  }

  function wire() {
    ui.language.addEventListener("change", () => useLocale(ui.language.value));
    ui.countingYes.addEventListener("click", () => decide(true));
    ui.countingNo.addEventListener("click", () => decide(false));
  }

  wire();
  state.code = requestedCode();
  useLocale(requestedLocale()).then(open);
})();
