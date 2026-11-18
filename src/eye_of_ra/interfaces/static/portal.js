// Blitz: Eye of Ra partner portal (tourism product T5, D-044). Development only.
//
// A separate page from the tourist one: /portal, its own script and its own translation catalogs
// (/static/locales/portal/). It signs in with a development token that a person pastes (made by
// `eye-of-ra portal-dev-token`); the token lives in this page's memory, is sent only in the Authorization
// header of requests to this origin's /v1/portal routes, and is gone when the page is left or the person signs
// out. Nothing is stored on the device; no cookie is used.
//
// Everything the service returns is text: names, notes and labels are written with textContent, never as
// markup, and an identifier enters an address only after it matches its pattern. The service decides what a
// person may see or change; the page only hides what their role cannot use.
//
// Tourism product T6 adds guest guides: an administrator approves a link's guide for guests on this computer
// (after a confirmation) or withdraws it; a guide in the preview has a QR code, drawn here on a canvas from
// the modules the service sends (never markup) and offered as a PNG file; and the organisation's own
// figures, which the service never sends below 10. Nothing is published.
"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  const SOURCE = "en";
  const LOCALES = ["en", "fr", "es", "ar"];
  const PORTAL = "/v1/portal";
  const ID = {
    org: /^org_[0-9a-f]{16}$/,
    user: /^usr_[0-9a-f]{16}$/,
    itinerary: /^iti_[0-9a-f]{16}$/,
    link: /^lnk_[0-9a-f]{16}$/,
    landmark: /^lm_[a-z0-9_]{1,80}$/,
    day: /^\d{4}-\d{2}-\d{2}$/,
  };
  // A guide's address is shown, and drawn as a QR code, only if it is a loopback address of this machine
  const GUIDE_URL = /^http:\/\/(?:127\.0\.0\.1|localhost|\[::1\]):\d{1,5}\/guide\?x=[a-z2-7]{26}$/;
  const GUIDE_STATUSES = ["draft", "preview", "changed", "disabled"];
  const EVENTS = ["opened", "landmark_viewed"];
  const SOURCES = ["synthetic", "local_preview"];
  const GUIDE_TEXT = { draft: "guide.status_draft", preview: "guide.status_preview", changed: "guide.status_changed", disabled: "guide.status_disabled" };
  const SHOWN_FROM = 10;
  const MAX_FIGURES = 2000;
  const QR_SCALE = 8;
  const QR_QUIET = 4;
  const SLUG = /^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$/;
  const MAX_STOPS = 20;
  const MAX_TOKEN = 1024;
  const ROLES = ["admin", "editor", "viewer"];
  const STATUSES = ["active", "suspended"];
  const CAN = {
    admin: new Set(["profile", "members", "manage", "content", "edit", "audit", "guides", "figures"]),
    editor: new Set(["members", "content", "edit", "figures"]),
    viewer: new Set(["content"]),
  };
  const PLACEHOLDER = /\{([a-z_][a-z0-9_]*)\}/g;

  const ui = {
    language: byId("portal-language"),
    draftNotice: byId("portal-draft"),
    signin: byId("signin"),
    signinForm: byId("signin-form"),
    token: byId("signin-token"),
    signinButton: byId("signin-button"),
    signout: byId("signout-button"),
    signinStatus: byId("signin-status"),
    orgs: byId("orgs"),
    orgsTitle: byId("orgs-title"),
    orgsWho: byId("orgs-who"),
    orgsEmpty: byId("orgs-empty"),
    orgList: byId("org-list"),
    org: byId("org"),
    orgTitle: byId("org-title"),
    orgRole: byId("org-role"),
    orgStatus: byId("org-status"),
    profileView: byId("profile-view"),
    profileForm: byId("profile-form"),
    profileName: byId("profile-name"),
    profileDescription: byId("profile-description"),
    profileWebsite: byId("profile-website"),
    members: byId("members"),
    memberList: byId("member-list"),
    itineraryList: byId("itinerary-list"),
    itinerariesEmpty: byId("itineraries-empty"),
    itineraryNewRow: byId("itinerary-new-row"),
    itineraryNew: byId("itinerary-new"),
    itineraryForm: byId("itinerary-form"),
    itineraryFormTitle: byId("itinerary-form-title"),
    itineraryTitle: byId("itinerary-title"),
    itineraryNote: byId("itinerary-note"),
    itineraryPicker: byId("itinerary-picker"),
    itineraryAddStop: byId("itinerary-add-stop"),
    itineraryStops: byId("itinerary-stops"),
    itineraryCancel: byId("itinerary-cancel"),
    preview: byId("preview"),
    previewTitle: byId("preview-title"),
    previewBody: byId("preview-body"),
    linkList: byId("link-list"),
    linksEmpty: byId("links-empty"),
    linkForm: byId("link-form"),
    linkSlug: byId("link-slug"),
    linkLabel: byId("link-label"),
    linkItinerary: byId("link-itinerary"),
    linkCancel: byId("link-cancel"),
    qr: byId("qr"),
    qrTitle: byId("qr-title"),
    qrImage: byId("qr-image"),
    qrUrl: byId("qr-url"),
    qrDownload: byId("qr-download"),
    qrClose: byId("qr-close"),
    figures: byId("figures"),
    figuresTitle: byId("figures-title"),
    figuresForm: byId("figures-form"),
    figuresFrom: byId("figures-from"),
    figuresTo: byId("figures-to"),
    figuresStatus: byId("figures-status"),
    figuresSummary: byId("figures-summary"),
    figuresList: byId("figures-list"),
    figuresEmpty: byId("figures-empty"),
    audit: byId("audit"),
    auditList: byId("audit-list"),
    operator: byId("operator"),
    operatorList: byId("operator-list"),
    operatorForm: byId("operator-form"),
    operatorName: byId("operator-name"),
    operatorAdmin: byId("operator-admin"),
    enrolForm: byId("enrol-form"),
    enrolOrg: byId("enrol-org"),
    enrolUser: byId("enrol-user"),
    enrolRole: byId("enrol-role"),
    operatorStatus: byId("operator-status"),
  };

  const i18n = { locale: SOURCE, intl: SOURCE, catalogs: new Map() };
  const state = {
    token: null,
    session: 0,
    me: null,
    tenantId: null,
    org: null,
    members: [],
    itineraries: [],
    links: [],
    audit: [],
    guides: [],
    qr: null,
    figures: null,
    landmarks: new Map(),
    draft: null,
    linkDraft: null,
    previewId: null,
    operator: [],
    status: { signin: null, org: null, operator: null, figures: null },
    busy: false,
    operatorBusy: false,
    figuresBusy: false,
    load: 0,
    profileFrom: null,
    refillProfile: false,
    profileSent: null,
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

  function t(key, params = {}) {
    const message = lookup(key);
    if (message === null) return key;
    let text = message;
    if (typeof message !== "string") {
      const category = new Intl.PluralRules(i18n.intl).select(typeof params.count === "number" ? params.count : 0);
      text = own(message, category) ? message[category] : message.other;
    }
    return String(text).replace(PLACEHOLDER, (whole, name) => (own(params, name) ? String(params[name]) : whole));
  }

  async function loadCatalog(code) {
    if (i18n.catalogs.has(code)) return true;
    try {
      const response = await fetch(`/static/locales/portal/${code}.json`, { headers: { Accept: "application/json" }, credentials: "omit" });
      const body = response.ok ? await response.json() : null;
      if (!body || body.locale !== code || !own(body, "messages") || (body.direction !== "ltr" && body.direction !== "rtl")) return false;
      i18n.catalogs.set(code, body);
      return true;
    } catch {
      return false;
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

  async function useLocale(code) {
    const wanted = LOCALES.includes(code) ? code : SOURCE;
    const loaded = (await loadCatalog(wanted)) ? wanted : (await loadCatalog(SOURCE)) ? SOURCE : null;
    if (loaded === null) return;
    const catalog = i18n.catalogs.get(loaded);
    i18n.locale = loaded;
    i18n.intl = typeof catalog.intl_locale === "string" ? catalog.intl_locale : loaded;
    document.documentElement.setAttribute("lang", loaded);
    document.documentElement.setAttribute("dir", catalog.direction);
    if (ui.language) ui.language.value = loaded;
    show(ui.draftNotice, catalog.review !== "source");
    try {
      history.replaceState(null, "", `?lang=${loaded}`);
    } catch {
      // the address cannot be changed here; the page is still shown in the chosen language
    }
    applyStatic();
    renderAll();
  }

  function applyStatic() {
    for (const element of document.querySelectorAll("[data-i18n]")) {
      const key = element.getAttribute("data-i18n");
      if (has(key)) element.textContent = t(key);
    }
    const title = lookup("portal.title");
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

  // An identifier or another value written in Latin letters inside a sentence of any direction.
  function code(text) {
    return node("bdi", { className: "portal-code", text, attrs: { dir: "ltr", lang: "en" } });
  }

  function show(element, visible) {
    if (element) element.hidden = !visible;
  }

  function button(text, handler, options = {}) {
    const element = node("button", { className: options.className || "button button-quiet", text, attrs: { type: "button", ...(options.attrs || {}) } });
    element.addEventListener("click", handler);
    return element;
  }

  function textOf(value) {
    return typeof value === "string" ? value : "";
  }

  function role() {
    return state.org && CAN[state.org.role] ? state.org.role : null;
  }

  function can(power) {
    const current = role();
    return current !== null && CAN[current].has(power);
  }

  function setStatus(where, key, params = {}) {
    state.status[where] = key ? { key, params } : null;
    renderStatus();
  }

  function renderStatus() {
    const targets = { signin: ui.signinStatus, org: ui.orgStatus, operator: ui.operatorStatus, figures: ui.figuresStatus };
    for (const [where, element] of Object.entries(targets)) {
      const status = state.status[where];
      if (element) element.textContent = status ? t(status.key, status.params) : "";
    }
  }

  function landmarkName(id) {
    const entry = state.landmarks.get(id);
    return entry ? entry.name : id;
  }

  // ----- talking to the service ------------------------------------------------------------------------

  class Failure extends Error {
    constructor(errorCode, httpStatus, kind) {
      super(errorCode);
      this.code = errorCode;
      this.status = httpStatus;
      this.kind = kind || "";
    }
  }

  // A request belongs to the sign-in it is made for: once that sign-in has ended (signed out, or another one
  // begun), nothing more is sent for it, with any token, and its answer is "stale" (T5 final security review).
  async function api(method, path, body, session) {
    if (session !== state.session || !state.token) throw new Failure("stale", 0);
    const headers = { Accept: "application/json", Authorization: `Bearer ${state.token}` };
    const options = { method, headers, credentials: "omit", cache: "no-store" };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    let response;
    try {
      response = await fetch(path, options);
    } catch {
      throw new Failure("network", 0);
    }
    if (session !== state.session) throw new Failure("stale", 0);
    if (response.status === 204) return null;
    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }
    if (!response.ok) {
      const errorCode = data && typeof data.code === "string" ? data.code : "http_error";
      const first = data && Array.isArray(data.errors) && data.errors[0] && typeof data.errors[0].type === "string" ? data.errors[0].type : "";
      throw new Failure(errorCode, response.status, first);
    }
    if (data === null) throw new Failure("unreadable", response.status);
    return data;
  }

  function failureKey(failure) {
    if (failure && failure.kind && failure.kind.startsWith("conflict_") && has(`error.${failure.kind}`)) return `error.${failure.kind}`;
    if (failure && has(`error.${failure.code}`)) return `error.${failure.code}`;
    return "error.generic";
  }

  // A refused sign-in anywhere ends the session: the token is forgotten.
  function handle(failure, where) {
    if (failure && failure.code === "stale") return; // about a sign-in that has ended: nothing to say
    if (failure && failure.code === "unauthenticated") {
      signOut("signin.expired");
      return;
    }
    setStatus(where, failureKey(failure));
  }

  function orgPath(suffix = "", tenantId = state.tenantId) {
    return ID.org.test(tenantId || "") ? `${PORTAL}/organisations/${tenantId}${suffix}` : null;
  }

  // An open organisation is a view: the organisation, this opening of it, and the sign-in it was opened in.
  // An answer about a view that is no longer the page's is dropped, so that two organisations, two openings
  // of the same one, or two sign-ins never mix on the page, and a change goes to the organisation shown
  // (post-fix review N4; T5 final security review).
  function viewOf(tenantId) {
    return { tenantId, load: state.load, session: state.session };
  }

  function stillOpen(view) {
    return Boolean(view && view.tenantId) && state.tenantId === view.tenantId && state.load === view.load && state.session === view.session;
  }

  // ----- reading what the service sent: only well-formed items are kept --------------------------------

  function readOrganisations(list) {
    return (Array.isArray(list) ? list : []).filter((item) => item && ID.org.test(textOf(item.tenant_id)) && ROLES.includes(item.role));
  }

  function readItinerary(item) {
    if (!item || !ID.itinerary.test(textOf(item.itinerary_id)) || !Array.isArray(item.stops)) return null;
    return {
      id: item.itinerary_id,
      title: textOf(item.title),
      note: textOf(item.note),
      stops: item.stops.filter((stop) => ID.landmark.test(textOf(stop))).slice(0, MAX_STOPS),
      version: Number.isInteger(item.version) ? item.version : 1,
      updatedAt: textOf(item.updated_at),
    };
  }

  function readLink(item) {
    if (!item || !ID.link.test(textOf(item.link_id))) return null;
    const target = ID.itinerary.test(textOf(item.itinerary_id)) ? item.itinerary_id : null;
    return { id: item.link_id, slug: textOf(item.slug), label: textOf(item.label), itinerary: target, version: Number.isInteger(item.version) ? item.version : 1 };
  }

  function readMember(item) {
    if (!item || !ID.user.test(textOf(item.user_id)) || !ROLES.includes(item.role)) return null;
    return { id: item.user_id, name: textOf(item.display_name), role: item.role };
  }

  // T6: a guide's state; its address only when it is a loopback address of this machine.
  function readGuide(item) {
    if (!item || !ID.link.test(textOf(item.link_id)) || !GUIDE_STATUSES.includes(item.status)) return null;
    const url = GUIDE_URL.test(textOf(item.guest_url)) ? item.guest_url : null;
    return { link: item.link_id, status: item.status, url };
  }

  // T6: one figure as the page shows it; anything malformed, or below the threshold, is left out (the service
  // never sends one; the page would not show it either).
  function readFigure(item) {
    if (!item || !ID.day.test(textOf(item.day)) || !ID.link.test(textOf(item.link_id))) return null;
    if (!EVENTS.includes(item.event) || !SOURCES.includes(item.source)) return null;
    if (!Number.isInteger(item.count) || item.count < SHOWN_FROM) return null;
    const landmark = item.event === "landmark_viewed" && ID.landmark.test(textOf(item.landmark_id)) ? item.landmark_id : null;
    if (item.event === "landmark_viewed" && landmark === null) return null;
    return { day: item.day, link: item.link_id, event: item.event, landmark, source: item.source, count: item.count };
  }

  function readAudit(item) {
    if (!item || typeof item.action !== "string") return null;
    return {
      at: textOf(item.at),
      action: item.action,
      object: textOf(item.object_id),
      // null: the platform's command line; anything else that is not a user id is not shown
      actor: ID.user.test(textOf(item.actor_user_id)) ? item.actor_user_id : null,
      value: ROLES.includes(item.value) || STATUSES.includes(item.value) ? item.value : null,
      fields: Array.isArray(item.fields) ? item.fields.filter((field) => typeof field === "string") : [],
    };
  }

  // ----- signing in and out ----------------------------------------------------------------------------

  // Everything of one sign-in: who signed in, what they opened, what they were doing. A new sign-in, or
  // signing out, ends the last one: its organisation leaves the page at once, and its answers still on their
  // way change nothing (T5 final security review).
  function endSession() {
    state.session += 1;
    state.load += 1;
    Object.assign(state, { token: null, me: null, tenantId: null, org: null, members: [], itineraries: [], links: [], audit: [], guides: [], qr: null, figures: null, draft: null, linkDraft: null, previewId: null, profileFrom: null, refillProfile: false, profileSent: null, operator: [], busy: false, operatorBusy: false, figuresBusy: false });
    state.status.org = null;
    state.status.operator = null;
    state.status.figures = null;
  }

  async function signIn(event) {
    if (event) event.preventDefault();
    const token = String(ui.token.value || "").trim();
    // the field is emptied at once: the token is kept only in this page's memory
    ui.token.value = "";
    if (!token || token.length > MAX_TOKEN) {
      setStatus("signin", "signin.missing");
      return;
    }
    endSession();
    const session = state.session;
    state.token = token;
    renderAll();
    try {
      const me = await api("GET", `${PORTAL}/me`, undefined, session);
      if (session !== state.session) return;
      state.me = { id: textOf(me.user_id), name: textOf(me.display_name), operator: me.is_operator === true, organisations: readOrganisations(me.organisations) };
    } catch (failure) {
      if (session !== state.session) return; // an answer to an earlier sign-in changes nothing
      state.token = null;
      state.me = null;
      setStatus("signin", failure && failure.code === "unauthenticated" ? "signin.refused" : failureKey(failure));
      renderAll();
      return;
    }
    setStatus("signin", "signin.done");
    await loadLandmarks(session);
    if (session !== state.session) return;
    if (state.me.operator) await loadOperator(session);
    if (session !== state.session) return;
    renderAll();
    if (ui.orgsTitle) ui.orgsTitle.focus();
  }

  function signOut(reason) {
    endSession();
    setStatus("signin", typeof reason === "string" ? reason : "signin.out");
    renderAll();
    if (ui.token) ui.token.focus();
  }

  // The public catalogue of the tourist service: which landmarks an itinerary may hold, and their names.
  // Read for a sign-in: a late answer of one that has ended changes nothing (post-fix finding PF-3).
  async function loadLandmarks(session) {
    let found = new Map();
    try {
      const response = await fetch("/v1/landmarks", { headers: { Accept: "application/json" }, credentials: "omit" });
      const body = response.ok ? await response.json() : null;
      for (const entry of body && Array.isArray(body.landmarks) ? body.landmarks : []) {
        if (entry && ID.landmark.test(textOf(entry.id))) found.set(entry.id, { name: textOf(entry.name_en) || entry.id });
      }
    } catch {
      found = new Map();
    }
    if (session === state.session) state.landmarks = found;
  }

  // ----- the organisation ------------------------------------------------------------------------------

  async function openOrg(tenantId) {
    if (!ID.org.test(tenantId) || !state.token) return;
    state.load += 1; // this opening: an earlier one's answers are dropped, even for the same organisation
    Object.assign(state, { tenantId, org: null, members: [], itineraries: [], links: [], audit: [], guides: [], qr: null, figures: null, draft: null, linkDraft: null, previewId: null, profileFrom: null, refillProfile: false, profileSent: null });
    state.busy = false; // a change still running belongs to the view it was asked in
    state.figuresBusy = false;
    state.status.org = null;
    state.status.figures = null;
    const view = viewOf(tenantId);
    renderAll(); // nothing of the previous organisation stays on the page, or can be acted on, while this one loads
    try {
      const org = await api("GET", orgPath("", tenantId), undefined, view.session);
      if (!stillOpen(view)) return;
      const opened = {
        id: tenantId,
        name: textOf(org.display_name),
        description: textOf(org.description),
        website: textOf(org.website),
        status: textOf(org.status),
        version: Number.isInteger(org.version) ? org.version : 1,
        role: ROLES.includes(org.role) ? org.role : null,
      };
      const lists = await loadContent(view, opened.role);
      if (!stillOpen(view)) return;
      Object.assign(state, lists, { org: opened }); // the organisation and its lists, together, once all arrived
    } catch (failure) {
      if (!stillOpen(view)) return;
      Object.assign(state, { tenantId: null, org: null }); // no half-loaded organisation stays on the page
      handle(failure, "signin");
      renderAll();
      return;
    }
    renderAll();
    if (ui.orgTitle) ui.orgTitle.focus();
  }

  // The lists of one view that its role may see, fetched together; a list the role may not see is empty, so
  // that a lower role never keeps a higher one's lists (T5 final security review). The caller applies them if
  // the view is still the page's.
  async function loadContent(view, roleName) {
    const allowed = (power) => Boolean(roleName && CAN[roleName] && CAN[roleName].has(power));
    const found = { members: [], itineraries: [], links: [], audit: [], guides: [] };
    const tasks = [];
    const read = (suffix, reader, key) => api("GET", orgPath(suffix, view.tenantId), undefined, view.session).then((list) => { found[key] = (Array.isArray(list) ? list : []).map(reader).filter(Boolean); });
    if (allowed("members")) tasks.push(read("/members", readMember, "members"));
    if (allowed("content")) {
      tasks.push(read("/itineraries", readItinerary, "itineraries"));
      tasks.push(read("/links", readLink, "links"));
      tasks.push(read("/guides", readGuide, "guides"));
    }
    if (allowed("audit")) tasks.push(read("/audit", readAudit, "audit"));
    await Promise.all(tasks);
    return found;
  }

  function profileFields() {
    return [ui.profileName.value, ui.profileDescription.value, ui.profileWebsite.value].map((value) => String(value || ""));
  }

  function sameProfile(sent) {
    return Array.isArray(sent) && profileFields().every((value, index) => value === sent[index]);
  }

  // The open organisation as read again; a role the page does not know grants nothing, as when it is opened.
  function refreshed(org) {
    return { ...state.org, name: textOf(org.display_name), description: textOf(org.description), website: textOf(org.website), version: Number.isInteger(org.version) ? org.version : state.org.version, role: ROLES.includes(org.role) ? org.role : null };
  }

  async function change(method, suffix, body, doneKey, focusTarget) {
    // a change goes to the organisation shown, in the opening and the sign-in it was asked in (post-fix
    // review N4); once that view is gone, nothing more is sent or shown for it (T5 final security review)
    const view = state.org ? viewOf(state.org.id) : null;
    if (state.busy || !stillOpen(view)) return false;
    const ticket = {};
    state.busy = ticket;
    try {
      await api(method, orgPath(suffix, view.tenantId), body, view.session);
      if (!stillOpen(view)) return false;
      const org = await api("GET", orgPath("", view.tenantId), undefined, view.session);
      if (!stillOpen(view)) return false;
      const updated = refreshed(org);
      const lists = await loadContent(view, updated.role);
      if (!stillOpen(view)) return false;
      Object.assign(state, lists, { org: updated });
      setStatus("org", doneKey);
      return true;
    } catch (failure) {
      if (!stillOpen(view)) return false; // about a view the page no longer shows: nothing to say there
      handle(failure, "org");
      if (failure && failure.code === "conflict") {
        // what was edited since is read again, the organisation too: its version, and its profile form
        // refilled, so that trying again, as the message says, can succeed (post-fix finding PF-2)
        try {
          const org = await api("GET", orgPath("", view.tenantId), undefined, view.session);
          if (!stillOpen(view)) return false;
          const updated = refreshed(org);
          const lists = await loadContent(view, updated.role);
          // the profile form is refilled after a conflict of its own only, and only if nothing was typed in
          // it since it was sent (last check N2, N3)
          const untouched = suffix === "/profile" && sameProfile(state.profileSent);
          if (stillOpen(view)) Object.assign(state, lists, { org: updated, refillProfile: untouched });
        } catch (again) {
          // the message already says what happened; a refused sign-in still ends the session (last check N7)
          if (again && again.code === "unauthenticated" && stillOpen(view)) handle(again, "org");
        }
      }
      return false;
    } finally {
      if (state.busy === ticket) state.busy = false;
      renderAll();
      const target = focusTarget && stillOpen(view) ? byId(focusTarget) : null;
      if (target && !target.hidden) target.focus();
    }
  }

  async function saveProfile(event) {
    event.preventDefault();
    if (!state.org) return;
    const values = { display_name: ui.profileName.value, description: ui.profileDescription.value, website: ui.profileWebsite.value };
    const changes = {};
    for (const [name, value] of Object.entries(values)) {
      const current = { display_name: state.org.name, description: state.org.description, website: state.org.website }[name];
      if (String(value) !== current) changes[name] = String(value);
    }
    if (!Object.keys(changes).length) {
      setStatus("org", "profile.unchanged");
      return;
    }
    // the version the form was filled from: a form older than the organisation shown is a conflict, never an
    // overwrite of a newer profile (T5 final security review)
    const version = Number.isInteger(state.profileFrom) ? state.profileFrom : state.org.version;
    // a change still running: this save is not sent, so what the form holds is not "sent" either (last check R1)
    if (state.busy) return;
    state.profileSent = profileFields();
    if (await change("PATCH", "/profile", { ...changes, expected_version: version }, "profile.saved", "profile-save")) {
      // the form now holds what was saved, at the organisation's new version
      ui.profileName.value = state.org.name;
      ui.profileDescription.value = state.org.description;
      ui.profileWebsite.value = state.org.website;
      state.profileFrom = state.org.version;
    }
  }


  // ----- itineraries -----------------------------------------------------------------------------------

  function startDraft(itinerary) {
    state.draft = itinerary
      ? { id: itinerary.id, version: itinerary.version, title: itinerary.title, note: itinerary.note, stops: itinerary.stops.slice() }
      : { id: null, version: null, title: "", note: "", stops: [] };
    ui.itineraryTitle.value = state.draft.title;
    ui.itineraryNote.value = state.draft.note;
    renderAll();
    ui.itineraryFormTitle.focus();
  }

  function keepDraftText() {
    if (!state.draft) return;
    state.draft.title = String(ui.itineraryTitle.value || "");
    state.draft.note = String(ui.itineraryNote.value || "");
  }

  function addStop() {
    keepDraftText();
    const id = ui.itineraryPicker.value;
    if (!state.draft || !ID.landmark.test(id) || state.draft.stops.includes(id) || state.draft.stops.length >= MAX_STOPS) return;
    state.draft.stops.push(id);
    renderAll();
    ui.itineraryAddStop.focus();
  }

  function moveStop(index, step) {
    keepDraftText();
    const stops = state.draft.stops;
    const target = index + step;
    if (target < 0 || target >= stops.length) return;
    [stops[index], stops[target]] = [stops[target], stops[index]];
    renderAll();
    const again = byId(`draft-${step < 0 ? "up" : "down"}-${stops[target]}`);
    if (again && !again.disabled) again.focus();
    else if (byId(`draft-remove-${stops[target]}`)) byId(`draft-remove-${stops[target]}`).focus();
  }

  function removeStop(index) {
    keepDraftText();
    state.draft.stops.splice(index, 1);
    renderAll();
    ui.itineraryAddStop.focus();
  }

  async function saveDraft(event) {
    event.preventDefault();
    keepDraftText();
    const draft = state.draft;
    if (!draft) return;
    if (!draft.title.trim() || !draft.stops.length) {
      setStatus("org", "itineraries.incomplete");
      return;
    }
    const body = { title: draft.title, note: draft.note, stops: draft.stops };
    const saved = draft.id
      ? await change("PUT", `/itineraries/${draft.id}`, { ...body, expected_version: draft.version }, "itineraries.saved", "itinerary-new")
      : await change("POST", "/itineraries", body, "itineraries.saved", "itinerary-new");
    if (saved) {
      state.draft = null;
      renderAll();
      if (!ui.itineraryNew.hidden) ui.itineraryNew.focus();
    }
  }

  function cancelDraft() {
    state.draft = null;
    renderAll();
    ui.itineraryNew.focus();
  }

  async function deleteItinerary(itinerary) {
    if (state.previewId === itinerary.id) state.previewId = null;
    await change("DELETE", `/itineraries/${itinerary.id}`, undefined, "itineraries.deleted", "itinerary-new");
  }

  function showPreview(itinerary) {
    state.previewId = itinerary.id;
    renderAll();
    ui.previewTitle.focus();
  }

  // ----- branded links ---------------------------------------------------------------------------------

  function startLink(link) {
    state.linkDraft = link ? { id: link.id, version: link.version } : null;
    ui.linkSlug.value = link ? link.slug : "";
    ui.linkLabel.value = link ? link.label : "";
    renderAll();
    ui.linkItinerary.value = link && link.itinerary ? link.itinerary : "";
    ui.linkSlug.focus();
  }

  async function saveLink(event) {
    event.preventDefault();
    const slug = String(ui.linkSlug.value || "").trim();
    if (!SLUG.test(slug)) {
      setStatus("org", "links.bad_slug");
      return;
    }
    const target = ID.itinerary.test(ui.linkItinerary.value) ? ui.linkItinerary.value : null;
    const body = { slug, label: String(ui.linkLabel.value || ""), itinerary_id: target };
    const editing = state.linkDraft;
    const saved = editing
      ? await change("PUT", `/links/${editing.id}`, { ...body, expected_version: editing.version }, "links.saved", "link-save")
      : await change("POST", "/links", body, "links.saved", "link-save");
    if (saved) {
      state.linkDraft = null;
      ui.linkSlug.value = "";
      ui.linkLabel.value = "";
      renderAll();
    }
  }

  // ----- guest guides (tourism product T6) -------------------------------------------------------------

  function guideOf(linkId) {
    return state.guides.find((guide) => guide.link === linkId) || { link: linkId, status: "draft", url: null };
  }

  // An administrator's decision, after a confirmation that says what it does: approval names the versions of
  // the link and of its itinerary shown on the page, so that what is approved is what was seen.
  async function approveGuide(link) {
    // while another change runs, nothing is asked and nothing is sent, and the page says so (page review 2)
    if (state.busy) {
      setStatus("org", "guide.busy");
      return;
    }
    const itinerary = state.itineraries.find((item) => item.id === link.itinerary);
    if (!itinerary) {
      setStatus("org", "guide.needs_itinerary");
      return;
    }
    if (!window.confirm(t("guide.confirm_approve", { label: link.label }))) return;
    await change("PUT", `/links/${link.id}/guide`, { status: "preview", link_version: link.version, itinerary_version: itinerary.version }, "guide.approved", `link-${link.id}`);
  }

  async function withdrawGuide(link) {
    if (state.busy) {
      setStatus("org", "guide.busy");
      return;
    }
    if (!window.confirm(t("guide.confirm_withdraw", { label: link.label }))) return;
    await change("PUT", `/links/${link.id}/guide`, { status: "disabled" }, "guide.withdrawn", `link-${link.id}`);
  }

  // The QR code of a guide in the preview, for the view it was asked in. Before anything is drawn, the
  // answer's address must be the guide's own local address and its modules rows of 0 and 1, square, of a QR
  // size; the page does not decode the modules (it trusts its own service for that; page review 10).
  async function showQr(link) {
    const view = state.org ? viewOf(state.org.id) : null;
    const guide = guideOf(link.id);
    if (!stillOpen(view) || guide.status !== "preview") return;
    try {
      const body = await api("GET", orgPath(`/links/${link.id}/qr`, view.tenantId), undefined, view.session);
      if (!stillOpen(view)) return;
      const modules = Array.isArray(body.modules) ? body.modules : [];
      const size = modules.length;
      const square = size >= 21 && size <= 177 && (size - 17) % 4 === 0 && modules.every((row) => typeof row === "string" && row.length === size && /^[01]+$/.test(row));
      if (!square || body.url !== guide.url || !GUIDE_URL.test(textOf(body.url))) throw new Failure("unreadable", 200);
      state.qr = { link: link.id, label: link.label, slug: link.slug, url: body.url, modules };
    } catch (failure) {
      if (!stillOpen(view)) return;
      handle(failure, "org");
      return;
    }
    renderAll();
    if (ui.qrTitle) ui.qrTitle.focus();
  }

  // The QR code drawn on a canvas, dark modules on white with the quiet zone of four modules, eight pixels a
  // module: what is shown is what is saved.
  let qrCanvas = null;

  function drawQr(modules) {
    const side = (modules.length + 2 * QR_QUIET) * QR_SCALE;
    const canvas = node("canvas", { className: "portal-qr-image", attrs: { width: side, height: side, role: "img", "aria-label": t("qr.alt", { url: state.qr.url }) } });
    const context = typeof canvas.getContext === "function" ? canvas.getContext("2d") : null;
    if (!context) return null;
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, side, side);
    context.fillStyle = "#000000";
    modules.forEach((row, y) => {
      for (let x = 0; x < row.length; x += 1) {
        if (row[x] === "1") context.fillRect((x + QR_QUIET) * QR_SCALE, (y + QR_QUIET) * QR_SCALE, QR_SCALE, QR_SCALE);
      }
    });
    return canvas;
  }

  function downloadQr() {
    const qr = state.qr;
    const canvas = qrCanvas;
    if (!qr || !canvas || typeof canvas.toBlob !== "function") return;
    canvas.toBlob((file) => {
      const guide = guideOf(qr.link);
      // nothing is saved if the code was closed, or its guide left the preview, while the file was made
      if (!file || state.qr !== qr || guide.status !== "preview" || guide.url !== qr.url) return;
      const address = URL.createObjectURL(file);
      const anchor = document.createElement("a");
      anchor.setAttribute("href", address);
      anchor.setAttribute("download", `guide-qr-${SLUG.test(qr.slug) ? qr.slug : qr.link}.png`);
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(address), 1000);
    }, "image/png");
  }

  function closeQr() {
    const link = state.qr ? state.qr.link : null;
    state.qr = null;
    renderAll();
    const target = link ? byId(`qr-${link}`) : null;
    if (target && !target.hidden) target.focus();
  }

  // Reports cover days that have ended (UTC): the last day a report may name (post-fix finding 3).
  function lastEndedDay() {
    return new Date(Date.now() - 86400000).toISOString().slice(0, 10);
  }

  // The organisation's own figures for the view they were asked in; a later view, or a sign-in that ended,
  // takes nothing of them.
  async function showFigures(event) {
    if (event) event.preventDefault();
    const view = state.org ? viewOf(state.org.id) : null;
    if (!stillOpen(view) || !can("figures") || state.figuresBusy) return;
    const first = String(ui.figuresFrom.value || "");
    const last = String(ui.figuresTo.value || "");
    if (Boolean(first) !== Boolean(last) || (first && (!ID.day.test(first) || !ID.day.test(last) || last > lastEndedDay()))) {
      setStatus("figures", "figures.bad_period");
      return;
    }
    const ticket = {};
    state.figuresBusy = ticket;
    setStatus("figures", "figures.loading");
    try {
      const query = first ? `?from=${first}&to=${last}` : "";
      const body = await api("GET", orgPath(`/analytics${query}`, view.tenantId), undefined, view.session);
      if (!stillOpen(view)) return;
      const figures = (Array.isArray(body.figures) ? body.figures : []).slice(0, MAX_FIGURES).map(readFigure).filter(Boolean);
      state.figures = {
        first: ID.day.test(textOf(body.first_day)) ? body.first_day : "",
        last: ID.day.test(textOf(body.last_day)) ? body.last_day : "",
        kept: Number.isInteger(body.kept_days) ? body.kept_days : 0,
        complete: body.complete !== false,
        figures,
      };
      setStatus("figures", "figures.loaded");
    } catch (failure) {
      if (!stillOpen(view)) return;
      handle(failure, "figures");
    } finally {
      if (state.figuresBusy === ticket) state.figuresBusy = false;
      if (stillOpen(view)) renderAll();
    }
  }

  // ----- platform operator -----------------------------------------------------------------------------

  async function loadOperator(session) {
    try {
      const list = await api("GET", `${PORTAL}/operator/organisations`, undefined, session);
      if (session !== state.session) return;
      state.operator = (Array.isArray(list) ? list : []).filter((item) => item && ID.org.test(textOf(item.tenant_id)));
    } catch (failure) {
      if (session !== state.session) return;
      handle(failure, "operator");
    }
  }

  // An operator's change belongs to the sign-in it was asked in: its answer, message and busy state never
  // reach the next one (T5 final security review). True when it was made and the list read again.
  async function operatorAct(method, path, body, doneKey) {
    const session = state.session;
    if (state.operatorBusy || !state.me || !state.me.operator) return false;
    const ticket = {};
    state.operatorBusy = ticket;
    try {
      await api(method, path, body, session);
      if (session !== state.session) return false;
      await loadOperator(session);
      if (session !== state.session) return false;
      setStatus("operator", doneKey);
      return true;
    } catch (failure) {
      if (session !== state.session) return false;
      handle(failure, "operator");
      return false;
    } finally {
      if (state.operatorBusy === ticket) state.operatorBusy = false;
      renderAll();
    }
  }

  async function createOrganisation(event) {
    event.preventDefault();
    const admin = String(ui.operatorAdmin.value || "").trim();
    if (!ID.user.test(admin)) {
      setStatus("operator", "members.bad_user");
      return;
    }
    // the fields are emptied only when the organisation was made in this sign-in
    if (await operatorAct("POST", `${PORTAL}/operator/organisations`, { display_name: String(ui.operatorName.value || ""), admin_user_id: admin }, "operator.created")) {
      ui.operatorName.value = "";
      ui.operatorAdmin.value = "";
    }
  }

  // Only the platform adds a member to an organisation (review finding M3).
  async function enrolMember(event) {
    event.preventDefault();
    const tenantId = ui.enrolOrg.value;
    const userId = String(ui.enrolUser.value || "").trim();
    if (!ID.org.test(tenantId) || !ID.user.test(userId) || !ROLES.includes(ui.enrolRole.value)) {
      setStatus("operator", "members.bad_user");
      return;
    }
    if (await operatorAct("PUT", `${PORTAL}/operator/organisations/${tenantId}/members/${userId}`, { role: ui.enrolRole.value }, "operator.enrolled")) {
      ui.enrolUser.value = "";
    }
  }

  // ----- drawing ---------------------------------------------------------------------------------------

  // A section that is closed keeps nothing: after signing out, or for a user without that organisation or
  // the operator's role, no earlier organisation's text stays in the page, even hidden (found in the browser
  // check of tourism product T5).
  function clearOrgView() {
    for (const element of [ui.orgTitle, ui.orgRole, ui.profileView, ui.memberList, ui.itineraryList, ui.itineraryStops, ui.previewBody, ui.linkList, ui.linkItinerary, ui.auditList, ui.qrTitle, ui.qrImage, ui.qrUrl, ui.figuresSummary, ui.figuresList]) element.replaceChildren();
    for (const field of [ui.profileName, ui.profileDescription, ui.profileWebsite, ui.itineraryTitle, ui.itineraryNote, ui.linkSlug, ui.linkLabel, ui.figuresFrom, ui.figuresTo]) field.value = "";
    show(ui.qr, false);
    show(ui.figures, false);
  }

  function clearOperatorView() {
    for (const element of [ui.operatorList, ui.enrolOrg]) element.replaceChildren();
    for (const field of [ui.operatorName, ui.operatorAdmin, ui.enrolUser]) field.value = "";
  }

  function renderAll() {
    const signedIn = Boolean(state.token && state.me);
    show(ui.signout, signedIn);
    show(ui.orgs, signedIn);
    show(ui.org, signedIn && Boolean(state.org));
    show(ui.operator, signedIn && state.me.operator);
    renderStatus();
    if (!signedIn) {
      ui.orgList.replaceChildren();
      ui.orgsWho.replaceChildren();
      clearOrgView();
      clearOperatorView();
      return;
    }
    ui.orgsWho.replaceChildren(t("orgs.who", { name: state.me.name }), " ", code(state.me.id));
    show(ui.orgsEmpty, state.me.organisations.length === 0);
    ui.orgList.replaceChildren(
      ...state.me.organisations.map((item) =>
        node("li", { className: "portal-item" }, [
          node("p", { className: "portal-item-title", text: textOf(item.display_name) }),
          node("p", { className: "fine-print" }, [`${t(`role.${item.role}`)} · ${t(item.status === "active" ? "status.active" : "status.suspended")} · `, code(textOf(item.tenant_id))]),
          button(t("orgs.open"), () => openOrg(item.tenant_id), { attrs: { id: `open-${item.tenant_id}`, "aria-label": t("orgs.open_label", { name: textOf(item.display_name) }) } }),
        ]),
      ),
    );
    if (state.org) renderOrg();
    else clearOrgView();
    if (state.me.operator) renderOperator();
    else clearOperatorView();
  }

  function renderOrg() {
    const org = state.org;
    ui.orgTitle.textContent = org.name;
    ui.orgRole.replaceChildren(t("org.role", { role: t(`role.${org.role}`) }), " ", code(org.id));
    renderProfile();
    show(ui.members, can("members"));
    if (can("members")) renderMembers();
    else ui.memberList.replaceChildren(); // a lower role keeps nothing of a higher one's, even hidden
    renderItineraries();
    renderPreview();
    renderLinks();
    renderQr();
    renderFigures();
    show(ui.audit, can("audit"));
    if (can("audit")) renderAudit();
    else ui.auditList.replaceChildren();
  }

  function renderProfile() {
    const org = state.org;
    const facts = [
      ["profile.name", org.name],
      ["profile.description", org.description || t("profile.none")],
      ["profile.website", org.website || t("profile.none")],
    ];
    ui.profileView.replaceChildren(...facts.flatMap(([key, value]) => [node("dt", { text: t(key) }), node("dd", { text: value })]));
    show(ui.profileForm, can("profile"));
    if (!can("profile")) {
      for (const field of [ui.profileName, ui.profileDescription, ui.profileWebsite]) field.value = "";
      state.profileFrom = null;
      state.refillProfile = false;
    } else if (state.refillProfile || state.profileFrom === null || !ui.profileForm.contains(document.activeElement)) {
      // a form that holds no version of this organisation is always filled, even with the focus in it: a
      // browser may keep the focus in a field while its form is hidden, and an empty form saved would erase
      // the description and website (found in the final Chromium check; last check R4)
      ui.profileName.value = org.name;
      ui.profileDescription.value = org.description;
      ui.profileWebsite.value = org.website;
      state.profileFrom = org.version;
      state.refillProfile = false;
    }
  }

  function renderMembers() {
    ui.memberList.replaceChildren(
      ...state.members.map((member) => {
        const item = node("li", { className: "portal-item", attrs: { id: `member-${member.id}`, tabindex: "-1" } }, [
          node("p", { className: "portal-item-title", text: member.name }),
          node("p", { className: "fine-print" }, [t(`role.${member.role}`), " ", code(member.id)]),
        ]);
        if (can("manage")) {
          const others = ROLES.filter((value) => value !== member.role);
          item.append(
            node(
              "div",
              { className: "actions" },
              [
                ...others.map((value) =>
                  button(t("members.make", { role: t(`role.${value}`) }), () => change("PUT", `/members/${member.id}`, { role: value }, "members.saved", `member-${member.id}`), {
                    attrs: { id: `make-${value}-${member.id}`, "aria-label": t("members.make_label", { role: t(`role.${value}`), name: member.name }) },
                  }),
                ),
                button(t("members.remove"), () => change("DELETE", `/members/${member.id}`, undefined, "members.removed", "members-title"), {
                  attrs: { id: `remove-${member.id}`, "aria-label": t("members.remove_label", { name: member.name }) },
                }),
              ],
            ),
          );
        }
        return item;
      }),
    );
  }

  function renderItineraries() {
    const editing = can("edit");
    show(ui.itineraryNewRow, editing && !state.draft);
    show(ui.itinerariesEmpty, state.itineraries.length === 0);
    ui.itineraryList.replaceChildren(
      ...state.itineraries.map((itinerary) => {
        const actions = [button(t("itineraries.preview"), () => showPreview(itinerary), { attrs: { id: `preview-${itinerary.id}`, "aria-label": t("itineraries.preview_label", { title: itinerary.title }) } })];
        if (editing) {
          actions.push(
            button(t("itineraries.edit"), () => startDraft(itinerary), { attrs: { id: `edit-${itinerary.id}`, "aria-label": t("itineraries.edit_label", { title: itinerary.title }) } }),
            button(t("itineraries.delete"), () => deleteItinerary(itinerary), { attrs: { id: `delete-${itinerary.id}`, "aria-label": t("itineraries.delete_label", { title: itinerary.title }) } }),
          );
        }
        return node("li", { className: "portal-item", attrs: { id: `itinerary-${itinerary.id}` } }, [
          node("p", { className: "portal-item-title", text: itinerary.title }),
          node("p", { className: "fine-print", text: t("itineraries.summary", { count: itinerary.stops.length }) }),
          node("div", { className: "actions" }, actions),
        ]);
      }),
    );
    const draft = state.draft;
    show(ui.itineraryForm, editing && Boolean(draft));
    if (!draft) return;
    ui.itineraryFormTitle.textContent = t(draft.id ? "itineraries.editing" : "itineraries.creating");
    const options = [...state.landmarks.entries()].filter(([id]) => !draft.stops.includes(id));
    ui.itineraryPicker.replaceChildren(...options.map(([id, entry]) => node("option", { text: entry.name, attrs: { value: id } })));
    ui.itineraryAddStop.disabled = options.length === 0 || draft.stops.length >= MAX_STOPS;
    ui.itineraryStops.replaceChildren(
      ...draft.stops.map((id, index) =>
        node("li", { className: "portal-item" }, [
          node("p", { className: "portal-item-title", text: t("itineraries.stop", { number: index + 1, name: landmarkName(id) }) }),
          node("div", { className: "actions" }, [
            Object.assign(button(t("itineraries.up"), () => moveStop(index, -1), { attrs: { id: `draft-up-${id}`, "aria-label": t("itineraries.up_label", { name: landmarkName(id) }) } }), { disabled: index === 0 }),
            Object.assign(button(t("itineraries.down"), () => moveStop(index, 1), { attrs: { id: `draft-down-${id}`, "aria-label": t("itineraries.down_label", { name: landmarkName(id) }) } }), { disabled: index === draft.stops.length - 1 }),
            button(t("itineraries.remove"), () => removeStop(index), { attrs: { id: `draft-remove-${id}`, "aria-label": t("itineraries.remove_label", { name: landmarkName(id) }) } }),
          ]),
        ]),
      ),
    );
  }

  // What a guest would see, once distribution exists: the organisation's own words, labelled as such, and
  // the landmarks by name. Nothing here is a cited source, a route or visiting information.
  function renderPreview() {
    const itinerary = state.itineraries.find((item) => item.id === state.previewId) || null;
    show(ui.preview, Boolean(itinerary));
    if (!itinerary) {
      ui.previewBody.replaceChildren();
      return;
    }
    const parts = [
      node("p", { className: "portal-item-title", text: itinerary.title }),
      node("p", { className: "portal-business", text: t("preview.business", { name: state.org.name }) }),
    ];
    if (itinerary.note) parts.push(node("p", { className: "portal-note", text: itinerary.note }));
    parts.push(node("ol", { className: "portal-stops" }, itinerary.stops.map((id) => node("li", { text: landmarkName(id) }))));
    parts.push(node("p", { className: "fine-print", text: t("preview.not_route") }));
    ui.previewBody.replaceChildren(...parts);
  }

  function renderLinks() {
    const editing = can("edit");
    show(ui.linksEmpty, state.links.length === 0);
    show(ui.linkForm, editing);
    show(ui.linkCancel, Boolean(state.linkDraft));
    const titles = new Map(state.itineraries.map((item) => [item.id, item.title]));
    const chosen = ui.linkItinerary.value;
    ui.linkItinerary.replaceChildren(
      node("option", { text: t("links.no_itinerary"), attrs: { value: "" } }),
      ...state.itineraries.map((item) => node("option", { text: item.title, attrs: { value: item.id } })),
    );
    ui.linkItinerary.value = titles.has(chosen) ? chosen : "";
    ui.linkList.replaceChildren(
      ...state.links.map((link) => {
        const actions = [];
        if (editing) {
          actions.push(
            button(t("links.edit"), () => startLink(link), { attrs: { id: `edit-${link.id}`, "aria-label": t("links.edit_label", { label: link.label }) } }),
            button(t("links.delete"), () => change("DELETE", `/links/${link.id}`, undefined, "links.deleted", "link-save"), { attrs: { id: `delete-${link.id}`, "aria-label": t("links.delete_label", { label: link.label }) } }),
          );
        }
        const guide = guideOf(link.id);
        const lines = [node("p", { className: "fine-print portal-guide", text: t(GUIDE_TEXT[guide.status]) })];
        if (guide.status === "preview" && guide.url) lines.push(node("p", { className: "fine-print" }, [t("guide.address"), " ", code(guide.url)]));
        if (!link.itinerary && guide.status !== "preview") lines.push(node("p", { className: "fine-print", text: t("guide.needs_itinerary") }));
        if (can("guides")) {
          if (link.itinerary && guide.status !== "preview") {
            actions.push(button(t("guide.approve"), () => approveGuide(link), { attrs: { id: `approve-${link.id}`, "aria-label": t("guide.approve_label", { label: link.label }) } }));
          }
          if (guide.status === "preview" || guide.status === "changed") {
            actions.push(button(t("guide.withdraw"), () => withdrawGuide(link), { attrs: { id: `withdraw-${link.id}`, "aria-label": t("guide.withdraw_label", { label: link.label }) } }));
          }
        } else {
          lines.push(node("p", { className: "fine-print", text: t("guide.admin_only") }));
        }
        if (guide.status === "preview" && guide.url) {
          actions.push(button(t("guide.qr_show"), () => showQr(link), { attrs: { id: `qr-${link.id}`, "aria-label": t("guide.qr_show_label", { label: link.label }) } }));
        }
        return node("li", { className: "portal-item", attrs: { id: `link-${link.id}`, tabindex: "-1" } }, [
          node("p", { className: "portal-item-title", text: link.label }),
          node("p", { className: "fine-print" }, [code(link.slug), " · ", t("links.opens", { title: link.itinerary && titles.has(link.itinerary) ? titles.get(link.itinerary) : t("links.no_itinerary") })]),
          ...lines,
          node("div", { className: "actions" }, actions),
        ]);
      }),
    );
  }

  // A QR code is shown only while its guide is still in the preview, in this view.
  function renderQr() {
    const qr = state.qr;
    const guide = qr ? guideOf(qr.link) : null;
    const showing = Boolean(qr && guide && guide.status === "preview" && guide.url === qr.url);
    show(ui.qr, showing);
    if (!showing) {
      state.qr = null; // a code whose guide left the preview is not kept to come back later (page review 9)
      qrCanvas = null;
      for (const element of [ui.qrTitle, ui.qrImage, ui.qrUrl]) element.replaceChildren();
      return;
    }
    ui.qrTitle.textContent = t("qr.title", { label: qr.label });
    qrCanvas = drawQr(qr.modules);
    ui.qrImage.replaceChildren(qrCanvas || node("p", { className: "fine-print", text: t("qr.unavailable") }));
    ui.qrUrl.replaceChildren(code(qr.url));
    show(ui.qrDownload, Boolean(qrCanvas) && typeof qrCanvas.toBlob === "function");
  }

  function renderFigures() {
    show(ui.figures, can("figures"));
    for (const field of [ui.figuresFrom, ui.figuresTo]) field.setAttribute("max", lastEndedDay());
    if (!can("figures")) {
      state.figures = null; // a role that lost the figures keeps none of them, even in memory (page review 12)
      ui.figuresSummary.replaceChildren();
      ui.figuresList.replaceChildren();
      show(ui.figuresEmpty, false);
      return;
    }
    const shown = state.figures;
    show(ui.figuresEmpty, Boolean(shown) && shown.figures.length === 0);
    if (!shown) {
      ui.figuresSummary.replaceChildren();
      ui.figuresList.replaceChildren();
      return;
    }
    const labels = new Map(state.links.map((link) => [link.id, link.label]));
    const openings = shown.figures.filter((item) => item.event === "opened");
    const lines = [
      node("span", { text: t("figures.period", { first: shown.first, last: shown.last }) }),
      " ",
      node("span", { text: t("figures.totals", { openings: openings.reduce((sum, item) => sum + item.count, 0), guides: new Set(openings.map((item) => item.link)).size }) }),
      " ",
      node("span", { text: t("figures.kept", { count: shown.kept }) }),
    ];
    if (!shown.complete) lines.push(" ", node("span", { text: t("figures.incomplete") }));
    ui.figuresSummary.replaceChildren(...lines);
    ui.figuresList.replaceChildren(
      ...shown.figures.map((item) =>
        node("li", { className: "portal-item" }, [
          node("p", { className: "portal-item-title" }, [labels.has(item.link) ? labels.get(item.link) : code(item.link), " · ", node("strong", { text: String(item.count) })]),
          node("p", { className: "fine-print" }, [
            code(item.day),
            " · ",
            item.event === "opened" ? t("figures.opened") : t("figures.viewed", { name: landmarkName(item.landmark) }),
            " · ",
            t(item.source === "synthetic" ? "figures.synthetic" : "figures.local_preview"),
          ]),
        ]),
      ),
    );
  }

  function renderAudit() {
    ui.auditList.replaceChildren(
      ...state.audit.map((record) => {
        const key = `action.${record.action.replace(/[^a-z0-9]+/g, "_")}`;
        const fields = record.fields.length ? record.fields.join(", ") : "—";
        return node("li", { className: "portal-item" }, [
          node("p", { className: "portal-item-title", text: has(key) ? t(key) : record.action }),
          node("p", { className: "fine-print" }, [code(record.at), " · ", code(record.object)]),
          node("p", { className: "fine-print" }, [t("audit.fields"), " ", code(fields), " · ", t("audit.by"), " ", record.actor ? code(record.actor) : t("audit.platform")]),
          ...(record.value ? [node("p", { className: "fine-print", text: `${t("audit.value")} ${t(ROLES.includes(record.value) ? `role.${record.value}` : `status.${record.value}`)}` })] : []),
        ]);
      }),
    );
  }

  function renderOperator() {
    const chosenOrg = ui.enrolOrg.value;
    const chosenRole = ui.enrolRole.value || "viewer";
    ui.enrolOrg.replaceChildren(...state.operator.map((org) => node("option", { text: `${textOf(org.display_name)} · ${org.tenant_id}`, attrs: { value: org.tenant_id } })));
    if (state.operator.some((org) => org.tenant_id === chosenOrg)) ui.enrolOrg.value = chosenOrg;
    ui.enrolRole.replaceChildren(...ROLES.map((value) => node("option", { text: t(`role.${value}`), attrs: { value } })));
    ui.enrolRole.value = chosenRole;
    ui.operatorList.replaceChildren(
      ...state.operator.map((org) => {
        const suspended = org.status === "suspended";
        const next = suspended ? "active" : "suspended";
        return node("li", { className: "portal-item" }, [
          node("p", { className: "portal-item-title", text: textOf(org.display_name) }),
          node("p", { className: "fine-print" }, [t(suspended ? "status.suspended" : "status.active"), " ", code(org.tenant_id)]),
          button(t(suspended ? "operator.reactivate" : "operator.suspend"), () => operatorAct("PUT", `${PORTAL}/operator/organisations/${org.tenant_id}/status`, { status: next }, suspended ? "operator.reactivated" : "operator.suspended"), {
            attrs: { id: `status-${org.tenant_id}`, "aria-label": t(suspended ? "operator.reactivate_label" : "operator.suspend_label", { name: textOf(org.display_name) }) },
          }),
        ]);
      }),
    );
  }

  // ----- start -----------------------------------------------------------------------------------------

  function wire() {
    ui.signinForm.addEventListener("submit", signIn);
    ui.signout.addEventListener("click", () => signOut("signin.out"));
    ui.language.addEventListener("change", () => useLocale(ui.language.value));
    ui.profileForm.addEventListener("submit", saveProfile);
    ui.itineraryNew.addEventListener("click", () => startDraft(null));
    ui.itineraryAddStop.addEventListener("click", addStop);
    ui.itineraryForm.addEventListener("submit", saveDraft);
    ui.itineraryCancel.addEventListener("click", cancelDraft);
    ui.linkForm.addEventListener("submit", saveLink);
    ui.linkCancel.addEventListener("click", () => {
      state.linkDraft = null;
      ui.linkSlug.value = "";
      ui.linkLabel.value = "";
      renderAll();
      ui.linkSlug.focus();
    });
    ui.qrDownload.addEventListener("click", downloadQr);
    ui.qrClose.addEventListener("click", closeQr);
    ui.figuresForm.addEventListener("submit", showFigures);
    ui.operatorForm.addEventListener("submit", createOrganisation);
    ui.enrolForm.addEventListener("submit", enrolMember);
  }

  wire();
  useLocale(requestedLocale());
})();
