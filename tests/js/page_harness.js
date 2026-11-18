// Test harness for the demonstration page script (tests/integration/test_demo_page_script.py runs it).
//
// It executes src/eye_of_ra/interfaces/static/app.js, unmodified, in a small stand-in for the browser: the
// elements of index.html that carry an id, a fetch that answers from canned responses, and nodes that record
// what is written into them. There is no HTML parser in it on purpose: the only way text can enter this page
// is as text, and any attempt to write markup (innerHTML and its relatives, an event-handler attribute, a
// style or srcdoc attribute) is recorded as a forbidden write.
//
// Usage: node page_harness.js <spec.json>   →  one JSON report on stdout.
// The spec names the script and the page, and lists scenarios: canned responses per address and steps.
// When it also names the folder of the translation catalogs ("locales"), every scenario is served those
// files at /static/locales/<name>, as the page's own server serves them (tourism product T1), unless the
// scenario says "no_locales". A scenario may give the address ("search": "?lang=ar") and the browser's
// languages ("languages": ["fr-FR"]).
//
// Tourism product T3 adds what a phone needs: timers are recorded and only fire on an "elapse" step (no real
// time passes), the window's online and offline events fire on "offline" and "online" steps (a scenario may
// also open offline), document.activeElement is the element last focused, and steps take a photograph through
// the camera input, cancel or retry a request, press an action of the result, and move the focus ("focus").
// As in a browser, a request's abort signal rejects its fetch, a click on a disabled or hidden control does
// nothing (it is recorded under "blocked"), and a focused element that is removed or hidden leaves
// document.activeElement on the body (the snapshot's "active"; "focused" is the element last focused).
//
// Tourism product T4 adds steps on any element by its id, written by the page or not: "click" (a click that
// focuses, as with a keyboard or a mouse), "input" (text typed into a field, without the browser's maxlength,
// so that the script's own limit is what is tested) and "select" (an option chosen in a list; as in a
// browser, a value the list does not offer selects nothing), and the snapshot's "discover" and "itinerary".
// Every text written into a live region (role="status") is counted per element ("live_writes"), so that a
// test can tell how often a screen reader would be told something.
//
// Tourism product T5 runs the partner portal's page too (spec "snapshot": "portal"): a route may be keyed by
// "METHOD /address" as well as by address; each request records whether it carried an Authorization header,
// its credentials mode and its JSON body; a "submit" step submits a form by id. The fields of a form are inside
// it, and a "tap" step clicks without moving the focus, as Safari does (T5 final security review).
//
// Tourism product T6 adds what the guide page and the portal's guides need: window.confirm, answered by the
// scenario ("confirm": false declines) and recorded; a canvas whose 2D context records every rectangle
// filled, with its colour, so that a test can read a drawn QR code back; downloads (an anchor with a
// download attribute that is clicked); crypto.getRandomValues, deterministic and recorded; and the guide
// page's snapshot (spec "snapshot": "guide").
"use strict";

const fs = require("fs");
const vm = require("vm");

const spec = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const SCRIPT = fs.readFileSync(spec.script, "utf8");
const HTML = fs.readFileSync(spec.html, "utf8");
const FORBIDDEN_ATTRIBUTE = /^(on|style$|srcdoc$)/i;
// The fields of a form are inside it, as in a browser, so that `form.contains(document.activeElement)` is true
// while one of them has the focus (T5 final security review). Only forms are nested; every other element of
// the page stands alone.
const INSIDE_FORM = {};
for (const match of HTML.matchAll(/<form\s[^>]*\bid="([^"]+)"[^>]*>([\s\S]*?)<\/form>/g)) {
  INSIDE_FORM[match[1]] = new Set([...match[2].matchAll(/\bid="([^"]+)"/g)].map((found) => found[1]));
}
const LOCALE_ROUTES = {};
if (spec.locales) {
  for (const name of fs.readdirSync(spec.locales)) {
    if (name.endsWith(".json")) {
      LOCALE_ROUTES[`/static/locales/${name}`] = { status: 200, body: JSON.parse(fs.readFileSync(`${spec.locales}/${name}`, "utf8")) };
    }
  }
}

function attributesOf(text) {
  const attrs = {};
  for (const match of String(text || "").matchAll(/([a-zA-Z0-9:-]+)(?:="([^"]*)")?/g)) attrs[match[1]] = match[2] === undefined ? "" : match[2];
  return attrs;
}

function makeWorld(scenario = {}) {
  const forbidden = [];
  const requests = [];
  const liveWrites = {};
  const history = [];
  const timers = [];
  const windowListeners = {};
  let timerIds = 0;

  class FakeNode {
    constructor(tag) {
      this.tagName = tag;
      this.children = [];
      this.attrs = {};
      this.listeners = {};
      this.dataset = {};
      this.style = {};
      this.own = null;
      this.hidden = false;
      this.disabled = false;
      this.className = "";
      this.value = "";
      this.files = null;
      this.replacedBy = null;
      const node = this;
      if (tag === "canvas") {
        // a 2D context that records each rectangle filled, with the fill colour of the moment (T6)
        this.draws = [];
        this.fill = "#000000";
        this.getContext = (kind) => (kind === "2d" ? {
          set fillStyle(value) { node.fill = String(value); },
          get fillStyle() { return node.fill; },
          fillRect: (x, y, w, h) => node.draws.push([node.fill, x, y, w, h]),
        } : null);
        this.toBlob = (done, type) => done({ type, size: node.draws.length });
      }
      const names = () => node.className.split(" ").filter(Boolean);
      this.classList = {
        add: (name) => { if (!names().includes(name)) node.className = [...names(), name].join(" "); },
        remove: (name) => { node.className = names().filter((item) => item !== name).join(" "); },
        contains: (name) => names().includes(name),
        toggle: (name) => {
          const had = names().includes(name);
          if (had) node.classList.remove(name); else node.classList.add(name);
          return !had;
        },
      };
    }
    set textContent(value) {
      if (this.attrs.role === "status") liveWrites[this.attrs.id || this.className] = (liveWrites[this.attrs.id || this.className] || 0) + 1;
      this.own = String(value);
      this.children = [];
    }
    get textContent() {
      if (this.own !== null && !this.children.length) return this.own;
      return this.children.map((child) => (typeof child === "string" ? child : child.textContent)).join("");
    }
    set innerHTML(value) { forbidden.push(["innerHTML", String(value)]); }
    set outerHTML(value) { forbidden.push(["outerHTML", String(value)]); }
    insertAdjacentHTML(_where, value) { forbidden.push(["insertAdjacentHTML", String(value)]); }
    setAttribute(name, value) {
      if (FORBIDDEN_ATTRIBUTE.test(name)) forbidden.push([name, String(value)]);
      this.attrs[name] = String(value);
    }
    getAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null; }
    removeAttribute(name) { delete this.attrs[name]; }
    set src(value) { this.attrs.src = String(value); }
    get src() { return this.attrs.src; }
    get id() { return this.attrs.id || ""; }
    append(...items) {
      this.own = null;
      for (const item of items) {
        if (item instanceof FakeFragment) this.children.push(...item.children);
        else this.children.push(typeof item === "string" ? item : item);
      }
    }
    replaceChildren(...items) { this.refills = (this.refills || 0) + 1; this.children = []; this.own = null; this.append(...items); }
    replaceWith(other) { this.replacedBy = other; }
    addEventListener(name, handler) { (this.listeners[name] = this.listeners[name] || []).push(handler); }
    fire(name, event = {}) {
      for (const handler of this.listeners[name] || []) handler({ preventDefault() {}, ...event });
    }
    // as in a browser, focus() moves the focus only to an element that can take it: a control, a link with
    // an address, or an element with a tabindex (T6 page review, finding 3)
    focus() {
      const control = ["button", "input", "select", "textarea", "summary"].includes(this.tagName) || (this.tagName === "a" && this.attrs.href !== undefined);
      if (control || this.attrs.tabindex !== undefined) world.focused = this;
    }
    // an anchor with a download attribute, clicked by the script, saves a file (T6): it is recorded
    click() {
      if (this.tagName === "a" && this.attrs.download !== undefined) world.downloads.push({ name: this.attrs.download, href: this.attrs.href });
      this.fire("click");
    }
    contains(other) {
      if (other === this) return true;
      const inside = INSIDE_FORM[this.attrs.id];
      if (inside && other && other.attrs && inside.has(other.attrs.id)) return true;
      let found = false;
      walk(this, (node) => { if (node === other) found = true; });
      return found;
    }
    get isConnected() { return connected(this); }
    // the element this one was written into (null for an element of index.html): T4 walks up from the focus
    get parentElement() { return parents().get(this) || null; }
    scrollIntoView() {}
    querySelectorAll(selector) { return select(this, selector); }
  }
  class FakeFragment extends FakeNode { constructor() { super("#fragment"); } }

  function walk(node, visit) {
    for (const child of node.children) {
      if (typeof child === "string") continue;
      const shown = child.replacedBy || child;
      visit(shown);
      walk(shown, visit);
    }
  }
  function select(root, selector) {
    const found = [];
    const wanted = selector.startsWith(".") ? selector.slice(1).split(".") : null;
    walk(root, (node) => {
      if (wanted ? wanted.every((name) => node.classList.contains(name)) : node.tagName === selector) found.push(node);
    });
    return found;
  }

  // The elements of the page that have an id or a translation key, with their opening text, attributes
  // and state. The chips are children of the suggestions group.
  const byId = {};
  const keyed = [];
  for (const match of HTML.matchAll(/<([a-z0-9]+)(\s[^>]*)?>([^<]*)/g)) {
    const attrs = attributesOf(match[2]);
    if (!("id" in attrs) && !("data-i18n" in attrs) && !("data-i18n-attr" in attrs)) continue;
    if (attrs.class === "chip") continue;
    const node = new FakeNode(match[1]);
    for (const [name, value] of Object.entries(attrs)) if (name !== "hidden" && name !== "disabled") node.attrs[name] = value;
    node.own = match[3];
    node.hidden = "hidden" in attrs;
    node.disabled = "disabled" in attrs;
    if ("id" in attrs) byId[attrs.id] = node;
    else keyed.push(node);
  }
  for (const match of HTML.matchAll(/<button class="chip"([^>]*)>([^<]*)/g)) {
    const attrs = attributesOf(match[1]);
    const chip = new FakeNode("button");
    for (const [name, value] of Object.entries(attrs)) if (name !== "disabled") chip.attrs[name] = value;
    chip.dataset.question = attrs["data-question"];
    chip.disabled = "disabled" in attrs;
    chip.own = match[2];
    byId.suggestions.children.push(chip);
    byId.suggestions.own = null;
  }
  const htmlTag = /<html(\s[^>]*)?>/.exec(HTML);
  const documentElement = new FakeNode("html");
  Object.assign(documentElement.attrs, attributesOf(htmlTag && htmlTag[1]));
  const roots = () => Object.values(byId);
  function everyNode() {
    const found = new Set([...roots(), ...keyed]);
    for (const root of [...roots(), ...keyed]) walk(root, (node) => found.add(node));
    return [...found];
  }
  // The parent of every element written into the page (the elements of index.html are roots of their own).
  function parents() {
    const map = new Map();
    const visit = (node) => {
      for (const child of node.children) {
        if (typeof child === "string") continue;
        const shown = child.replacedBy || child;
        map.set(shown, node);
        visit(shown);
      }
    };
    for (const root of [...roots(), ...keyed]) visit(root);
    return map;
  }
  function connected(node) {
    return roots().includes(node) || keyed.includes(node) || parents().has(node);
  }
  function hiddenChain(node) {
    const map = parents();
    for (let current = node; current; current = map.get(current)) if (current.hidden) return true;
    return false;
  }
  function clickable(node) {
    return Boolean(node) && !node.disabled && connected(node) && !hiddenChain(node);
  }
  function dynamicId(id) {
    let found = null;
    for (const root of roots()) walk(root, (node) => { if (!found && node.attrs.id === id) found = node; });
    return found;
  }

  const world = { byId, keyed, documentElement, forbidden, requests, liveWrites, history, held: {}, focused: null, routes: {}, FakeNode, timers, windowListeners, blocked: [], clickable, confirms: [], downloads: [], randoms: 0 };
  const document = {
    title: (/<title>([^<]*)<\/title>/.exec(HTML) || [null, ""])[1],
    documentElement,
    body: new FakeNode("body"),
    get activeElement() {
      const focused = world.focused;
      // "no_focus_fixup": a browser that keeps the focus on an element that was removed or hidden
      if (scenario.no_focus_fixup) return focused || document.body;
      return focused && connected(focused) && !hiddenChain(focused) ? focused : document.body;
    },
    getElementById: (id) => byId[id] || dynamicId(id),
    createElement: (tag) => new FakeNode(tag),
    createDocumentFragment: () => new FakeFragment(),
    querySelectorAll: (selector) => {
      const attribute = /^\[([a-z0-9-]+)\]$/.exec(selector);
      if (attribute) return everyNode().filter((node) => node.getAttribute(attribute[1]) !== null);
      return roots().flatMap((root) => select(root, selector));
    },
  };
  world.document = document;
  world.context = {
    console, URL, URLSearchParams, FormData, AbortController, Map, Set, Number, String, Boolean, Object, Math, Promise, Error,
    document,
    navigator: { languages: scenario.languages || ["en-GB", "en"], language: (scenario.languages || ["en-GB"])[0], onLine: !scenario.offline },
    location: { search: scenario.search || "", pathname: "/", hash: "" },
    history: { replaceState: (_state, _title, url) => history.push(String(url)) },
    window: {
      addEventListener(name, handler) { (windowListeners[name] = windowListeners[name] || []).push(handler); },
      matchMedia: () => ({ matches: true }),
      // T6: a confirmation the scenario answers ("confirm": false declines), recorded with its text
      confirm: (text) => { world.confirms.push(String(text)); return scenario.confirm !== false; },
    },
    // T6: random bytes, different at every call and the same in every run
    crypto: {
      getRandomValues: (array) => {
        world.randoms += 1;
        for (let index = 0; index < array.length; index += 1) array[index] = (world.randoms * 61 + index * 7) & 255;
        return array;
      },
    },
    // Recorded, never run by the clock: an "elapse" step runs every timer still set.
    setTimeout: (handler, delay) => { timerIds += 1; timers.push({ id: timerIds, handler, delay }); return timerIds; },
    clearTimeout: (id) => { const index = timers.findIndex((timer) => timer.id === id); if (index !== -1) timers.splice(index, 1); },
    fetch: async (address, options = {}) => {
      const sent = { address, method: options.method || "GET" };
      const headers = options.headers || {};
      sent.authorization = typeof headers.Authorization === "string" ? headers.Authorization : null;
      sent.credentials = options.credentials || null;
      if (typeof options.body === "string") {
        try {
          sent.json = JSON.parse(options.body);
        } catch {
          sent.json = "not json";
        }
      }
      if (options.body && typeof options.body.get === "function") {
        const image = options.body.get("image");
        sent.image_name = image && image.name;
        sent.image_bytes = image && image.size;
        sent.question = options.body.get("question");
        sent.locale = options.body.get("locale");
        sent.fields = [...options.body.keys()];
      }
      requests.push(sent);
      const route = world.routes[`${sent.method} ${address}`] || world.routes[address];
      const signal = options.signal;
      const aborted = () => new DOMException("The operation was aborted.", "AbortError");
      if (signal && signal.aborted) throw aborted();
      // A held route answers only when a "release" step names it (or never): a request still in flight. Its
      // abort signal rejects it at once, as a browser does.
      if (route && route.hold) {
        await new Promise((resolve, reject) => {
          world.held[route.hold] = resolve;
          if (signal) signal.addEventListener("abort", () => reject(aborted()));
        });
      }
      if (signal && signal.aborted) throw aborted();
      if (!route || route.unreachable) throw new TypeError("fetch failed");
      return {
        ok: route.status >= 200 && route.status < 300,
        status: route.status,
        json: async () => { if (route.not_json) throw new SyntaxError("not JSON"); return route.body; },
      };
    },
  };
  world.context.URL.createObjectURL = () => "blob:preview";
  world.context.URL.revokeObjectURL = () => {};
  return world;
}

const settle = async () => { for (let turn = 0; turn < 6; turn += 1) await new Promise((resolve) => setTimeout(resolve, 0)); };

// Text nodes that follow one another are one run of text; an element is set off by a space, as a
// reader of the page would see it; runs of white space count as one.
function joined(children, read) {
  const text = children.map((child) => (typeof child === "string" ? child : ` ${read(child)} `)).join("");
  return text.replace(/\s+/g, " ").trim();
}
// What a visitor would see in a node: hidden parts are left out, and so is the inside of a collapsed
// <details> apart from its summary.
function seen(node) {
  const shown = node.replacedBy || node;
  if (shown.hidden) return "";
  if (shown.own !== null && !shown.children.length) return shown.own;
  const parts = shown.tagName === "details"
    ? shown.children.filter((child) => typeof child !== "string" && child.tagName === "summary")
    : shown.children;
  return joined(parts, seen);
}
function everything(node) {
  const shown = node.replacedBy || node;
  return shown.own !== null && !shown.children.length ? shown.own : joined(shown.children, everything);
}
function each(node, visit) {
  for (const child of node.children) {
    if (typeof child === "string") continue;
    const shown = child.replacedBy || child;
    visit(shown);
    each(shown, visit);
  }
}
function find(node, test) { const found = []; each(node, (item) => { if (test(item)) found.push(item); }); return found; }
const has = (name) => (node) => node.classList.contains(name);

function panel(world, prefix) {
  const { byId } = world;
  const body = byId[`${prefix}-body`];
  const text = (id) => (byId[id].hidden ? null : seen(byId[id]));
  return {
    placeholder: text(`${prefix}-placeholder`),
    loading: !byId[`${prefix}-loading`].hidden,
    error: text(`${prefix}-error`),
    body: body.hidden ? null : seen(body),
    everything: body.hidden ? null : everything(body),
    heading: body.hidden ? null : find(body, has("result-name")).map(seen)[0] || null,
    pills: body.hidden ? [] : find(body, has("pill")).map(seen),
    callouts: body.hidden ? [] : find(body, has("callout")).map(seen),
    details: body.hidden ? [] : find(body, (node) => node.tagName === "details").map(everything),
  };
}

function snapshot(world) {
  const { byId } = world;
  const cards = (list) => byId[list].children.map((card) => ({
    id: card.attrs.id || null,
    label: find(card, has("card-label")).map(seen)[0] || null,
    text: seen(card),
    image: find(card, (node) => node.tagName === "img").map((node) => node.attrs.src)[0] || null,
    links: find(card, (node) => node.tagName === "a").map((node) => node.attrs.href),
  }));
  const dynamic = ["result-body", "answer-body", "visual-list", "text-list", "coverage-list", "versions", "preview-caption"].map((id) => byId[id]);
  const all = (test) => dynamic.flatMap((root) => find(root, test));
  const answerBody = byId["answer-body"];
  const translated = {};
  for (const node of [...Object.values(byId), ...world.keyed, ...byId.suggestions.children]) {
    const key = node.getAttribute("data-i18n");
    if (key !== null) translated[key] = node.textContent;
    const attributes = node.getAttribute("data-i18n-attr");
    if (attributes !== null) {
      for (const pair of attributes.split(";")) {
        const [name, value] = pair.split("=").map((part) => part.trim());
        translated[`@${name}:${value}`] = node.getAttribute(name);
      }
    }
  }
  return {
    language: {
      lang: world.documentElement.getAttribute("lang"),
      dir: world.documentElement.getAttribute("dir"),
      title: world.document.title,
      selected: byId["language-select"] ? byId["language-select"].value : null,
      draft: byId["language-draft"] ? (byId["language-draft"].hidden ? null : byId["language-draft"].textContent) : null,
      statuses_note: byId["statuses-note"] ? !byId["statuses-note"].hidden : null,
      measured: byId["measured-note"] ? byId["measured-note"].textContent : null,
      description: byId["meta-description"] ? byId["meta-description"].getAttribute("content") : null,
      question_hint: byId["question-hint"].textContent,
      translated,
      history: world.history.slice(),
      select_disabled: byId["language-select"] ? byId["language-select"].disabled : null,
      notice: byId["research-notice-text"] ? byId["research-notice-text"].textContent : null,
      notice_translations: ["research-notice-translation", "disclosure-translation"].filter((id) => byId[id] && !byId[id].hidden).map((id) => byId[id].textContent),
      placeholders: ["result-placeholder", "answer-placeholder", "evidence-placeholder", "coverage-summary"].map((id) => byId[id].textContent),
      texts_missing: byId["page-texts-missing"] ? !byId["page-texts-missing"].hidden : null,
      file_disabled: byId["file-input"].disabled,
      // Text written into the page with its language or isolated from its surroundings (<bdi>), as a
      // reader of mixed-direction text needs it.
      english: all((node) => node.attrs.lang === "en").map(everything),
      arabic: all((node) => node.attrs.lang === "ar").map(everything),
      isolated: all((node) => node.tagName === "bdi").map(everything),
      directions: all((node) => node.attrs.lang !== undefined).map((node) => [node.attrs.lang, node.attrs.dir || null]),
    },
    service: { state: byId["service-status"].dataset.state, text: byId["service-status"].textContent },
    upload: {
      hint: byId["upload-hint"].textContent,
      error: byId["upload-error"].hidden ? null : byId["upload-error"].textContent,
      preview: !byId.preview.hidden,
      caption: byId["preview-caption"].textContent,
      privacy: byId["privacy-note"].textContent,
      identify_disabled: byId["identify-button"].disabled,
      ask_disabled: byId["ask-button"].disabled,
      question_disabled: byId["question-input"].disabled,
      chips_disabled: byId.suggestions.children.map((chip) => chip.disabled),
    },
    result: panel(world, "result"),
    answer: {
      ...panel(world, "answer"),
      claims: answerBody.hidden ? [] : find(answerBody, has("claim")).map((claim) => ({
        text: find(claim, has("claim-text")).map(seen)[0],
        cites: find(claim, has("cite")).map(seen),
        tags: find(claim, has("tag")).map(seen),
        checks: find(claim, (node) => node.tagName === "li").map(everything),
      })),
    },
    evidence: {
      placeholder: byId["evidence-placeholder"].hidden ? null : byId["evidence-placeholder"].textContent,
      shown: !byId["evidence-body"].hidden,
      visual: byId["visual-group"].hidden ? [] : cards("visual-list"),
      text: byId["text-group"].hidden ? [] : cards("text-list"),
    },
    coverage: { summary: byId["coverage-summary"].textContent, items: byId["coverage-list"].children.map(seen) },
    versions: seen(byId.versions),
    links: all((node) => node.tagName === "a").map((node) => ({ href: node.attrs.href, rel: node.attrs.rel, text: seen(node) })),
    images: all((node) => node.tagName === "img").map((node) => node.attrs.src),
    highlighted: all(has("is-highlighted")).map((node) => node.attrs.id),
    scores: all(has("score-value")).map(seen),
    focused: world.focused ? world.focused.attrs.id || world.focused.tagName : null,
    active: (() => {
      const active = world.document.activeElement;
      return active ? active.attrs.id || active.className || active.tagName : null;
    })(),
    blocked: world.blocked.slice(),
    mobile: {
      offline: byId["offline-note"] ? !byId["offline-note"].hidden : null,
      offline_text: byId["offline-note"] ? byId["offline-note"].textContent : null,
      result_cancel: !byId["result-cancel"].hidden,
      answer_cancel: !byId["answer-cancel"].hidden,
      result_retry: !byId["result-retry"].hidden,
      answer_retry: !byId["answer-retry"].hidden,
      answer_title: !byId["answer-title"].hidden,
      journey: ["journey-photo", "journey-result", "journey-ask"].findIndex((id) => byId[id].getAttribute("aria-current") === "step"),
      actions: find(byId["result-body"], has("action-button")).map((node) => ({ text: seen(node), disabled: node.disabled })),
      timers: world.timers.map((timer) => timer.delay),
      accept: { file: byId["file-input"].getAttribute("accept"), camera: byId["camera-input"].getAttribute("accept") },
      capture: byId["camera-input"].getAttribute("capture"),
      camera_disabled: byId["camera-input"].disabled,
      input_values: [byId["file-input"].value, byId["camera-input"].value],
      busy: [byId.result.getAttribute("aria-busy"), byId.answer.getAttribute("aria-busy")],
    },
    styles: all((node) => Object.keys(node.style).length > 0).map((node) => node.style),
    discover: discoverSnapshot(world),
    itinerary: itinerarySnapshot(world),
    forbidden: world.forbidden.slice(),
    requests: world.requests.slice(),
  };
}

// A button as a visitor and a screen reader meet it.
function control(node) {
  return node ? { id: node.attrs.id || null, text: seen(node), label: node.attrs["aria-label"] || null, disabled: node.disabled } : null;
}

// Tourism product T4: the landmarks listed for discovery, by region, and what the page wrote there.
function discoverSnapshot(world) {
  const { byId } = world;
  const results = byId["discover-results"];
  if (!results) return null;
  const roots = ["discover-count", "discover-empty", "discover-results", "itinerary-list"].map((id) => byId[id]);
  const within = (test) => roots.flatMap((root) => find(root, test));
  const options = (id) => byId[id].children.filter((option) => typeof option !== "string").map((option) => [option.attrs.value, seen(option)]);
  return {
    query: byId["discover-query"].value,
    count: seen(byId["discover-count"]),
    status: byId["discover-status"].textContent,
    full: byId["discover-full"].hidden ? null : byId["discover-full"].textContent,
    live_writes: { ...world.liveWrites },
    empty: byId["discover-empty"].hidden ? null : seen(byId["discover-empty"]),
    regions: options("discover-region"),
    region: byId["discover-region"].value,
    kinds: options("discover-kind"),
    kind: byId["discover-kind"].value,
    // how often each filter list was filled again (refilling closes a list the visitor has open)
    refills: [byId["discover-region"].refills || 0, byId["discover-kind"].refills || 0],
    groups: results.children.map((group) => ({
      region: find(group, has("region-name")).map(seen)[0] || null,
      places: find(group, has("place")).map((place) => ({
        id: place.attrs.id || null,
        name: find(place, has("place-name")).map(seen)[0] || null,
        location: find(place, has("place-location")).map(seen)[0] || null,
        missing: find(place, has("is-missing")).length > 0,
        text: seen(place),
        button: control(find(place, has("add-stop"))[0]),
        sources: find(place, has("place-sources")).map(seen)[0] || null,
        buttons: find(place, (node) => node.tagName === "button").map(control),
        links: find(place, (node) => node.tagName === "a").map((node) => node.attrs.href),
      })),
    })),
    map_note: byId["discover-map-note"].textContent,
    links: within((node) => node.tagName === "a").map((node) => ({ href: node.attrs.href, rel: node.attrs.rel || null, target: node.attrs.target || null })),
    isolated: within((node) => node.tagName === "bdi").map(everything),
    english: within((node) => node.attrs.lang === "en").map(everything),
    directions: within((node) => node.attrs.lang !== undefined).map((node) => [node.attrs.lang, node.attrs.dir || null]),
    images: within((node) => node.tagName === "img").length,
    styles: within((node) => Object.keys(node.style).length > 0).length,
  };
}

// Tourism product T4: the itinerary, in order, with its controls and what was last announced.
function itinerarySnapshot(world) {
  const { byId } = world;
  if (!byId["itinerary-list"]) return null;
  return {
    empty: !byId["itinerary-empty"].hidden,
    clear: !byId["itinerary-clear"].hidden,
    undo: !byId["itinerary-undo"].hidden,
    status: byId["itinerary-status"].textContent,
    stops: byId["itinerary-list"].children.map((stop) => ({
      id: stop.attrs.id || null,
      number: find(stop, has("stop-number")).map(seen)[0] || null,
      name: find(stop, has("stop-name")).map(seen)[0] || null,
      text: seen(stop),
      buttons: find(stop, has("stop-button")).map(control),
    })),
  };
}

// Tourism product T5: what the partner portal's page shows, section by section.
function portalSnapshot(world) {
  const { byId } = world;
  const text = (id) => (byId[id] && !byId[id].hidden ? seen(byId[id]) : null);
  const items = (id) => (byId[id] ? byId[id].children.filter((child) => typeof child !== "string").map((item) => ({
    id: item.attrs.id || null,
    text: seen(item),
    buttons: find(item, (node) => node.tagName === "button").map(control),
  })) : []);
  const roots = ["signin-status", "orgs-who", "org-list", "org-title", "org-role", "org-status", "profile-view", "member-list", "itinerary-list", "itinerary-stops", "preview-body", "link-list", "audit-list", "operator-list", "operator-status"].map((id) => byId[id]).filter(Boolean);
  const within = (test) => roots.flatMap((root) => find(root, test));
  const visible = {};
  for (const id of ["signin", "orgs", "org", "members", "enrol-form", "profile-form", "itinerary-new-row", "itinerary-form", "preview", "link-form", "audit", "operator", "signout-button", "portal-draft", "orgs-empty", "itineraries-empty", "links-empty", "qr", "figures", "figures-empty", "qr-download"]) {
    visible[id] = byId[id] ? !byId[id].hidden : null;
  }
  return {
    lang: world.documentElement.getAttribute("lang"),
    dir: world.documentElement.getAttribute("dir"),
    title: world.document.title,
    token_field: byId["signin-token"] ? byId["signin-token"].value : null,
    visible,
    signin_status: text("signin-status"),
    org_status: text("org-status"),
    operator_status: text("operator-status"),
    orgs_who: text("orgs-who"),
    orgs: items("org-list"),
    org_title: text("org-title"),
    org_role: text("org-role"),
    profile: text("profile-view"),
    members: items("member-list"),
    itineraries: items("itinerary-list"),
    form_title: text("itinerary-form-title"),
    picker: byId["itinerary-picker"] ? byId["itinerary-picker"].children.filter((c) => typeof c !== "string").map((option) => [option.attrs.value, seen(option)]) : [],
    stops: items("itinerary-stops"),
    preview: text("preview-body"),
    links: items("link-list"),
    audit: items("audit-list"),
    operator: items("operator-list"),
    translated: Object.fromEntries([...Object.values(byId), ...world.keyed].filter((node) => node.getAttribute("data-i18n") !== null).map((node) => [node.getAttribute("data-i18n"), node.textContent])),
    links_out: within((node) => node.tagName === "a").map((node) => node.attrs.href),
    images: within((node) => node.tagName === "img").length,
    styles: within((node) => Object.keys(node.style).length > 0).length,
    active: (() => {
      const active = world.document.activeElement;
      return active ? active.attrs.id || active.className || active.tagName : null;
    })(),
    blocked: world.blocked.slice(),
    forbidden: world.forbidden.slice(),
    requests: world.requests.slice(),
    history: world.history.slice(),
    // T6: the guides' QR code as drawn on its canvas, the figures, confirmations and downloads
    qr_title: text("qr-title"),
    qr_url: text("qr-url"),
    qr_canvas: (() => {
      const canvas = byId["qr-image"] ? find(byId["qr-image"], (node) => node.tagName === "canvas")[0] : null;
      return canvas && !byId.qr.hidden ? { width: canvas.attrs.width, height: canvas.attrs.height, label: canvas.attrs["aria-label"], role: canvas.attrs.role, draws: canvas.draws } : null;
    })(),
    figures_status: text("figures-status"),
    figures_summary: text("figures-summary"),
    figures: items("figures-list"),
    confirms: world.confirms.slice(),
    downloads: world.downloads.slice(),
  };
}

// The guide page (tourism product T6): what a guest sees, what the page asked and what it sent.
function guideSnapshot(world) {
  const { byId } = world;
  const text = (id) => (byId[id] && !byId[id].hidden ? seen(byId[id]) : null);
  const visible = {};
  for (const id of ["guide-body", "counting", "guide-problem", "guide-draft", "guide-note", "counting-yes", "counting-no"]) {
    visible[id] = byId[id] ? !byId[id].hidden && !hiddenAncestor(world, byId[id]) : null;
  }
  const stops = byId["guide-stops"] ? byId["guide-stops"].children.filter((child) => typeof child !== "string").map((item) => ({
    id: item.attrs.id || null,
    text: seen(item),
    buttons: find(item, (node) => node.tagName === "button").map(control),
    links: find(item, (node) => node.tagName === "a").map((node) => node.attrs.href),
    link_classes: find(item, (node) => node.tagName === "a").map((node) => node.className),
    names: find(item, (node) => node.tagName === "h3").map((node) => [seen(node), node.attrs.lang || null, node.attrs.dir || null]),
  })) : [];
  return {
    lang: world.documentElement.getAttribute("lang"),
    dir: world.documentElement.getAttribute("dir"),
    title: world.document.title,
    visible,
    status: text("guide-status"),
    problem: text("guide-problem"),
    partner: text("guide-partner"),
    guide_title: text("guide-title"),
    label: text("guide-label"),
    note: text("guide-note"),
    stops,
    counting_ask: text("counting-ask"),
    counting_kept: text("counting-kept"),
    counting_shown: text("counting-shown"),
    counting_status: text("counting-status"),
    yes: text("counting-yes"),
    no: text("counting-no"),
    home: byId["guide-home"] ? byId["guide-home"].attrs.href : null,
    translated: Object.fromEntries([...Object.values(byId), ...world.keyed].filter((node) => node.getAttribute("data-i18n") !== null).map((node) => [node.getAttribute("data-i18n"), node.textContent])),
    isolated: ["guide-partner", "guide-title", "guide-label", "guide-note"].reduce((sum, id) => sum + (byId[id] ? find(byId[id], (node) => node.tagName === "bdi").length : 0), 0),
    active: (() => {
      const active = world.document.activeElement;
      return active ? active.attrs.id || active.className || active.tagName : null;
    })(),
    live_writes: { ...world.liveWrites },
    forbidden: world.forbidden.slice(),
    requests: world.requests.slice(),
    history: world.history.slice(),
    randoms: world.randoms,
  };
}

function hiddenAncestor(world, node) {
  const map = new Map();
  const visit = (parent) => {
    for (const child of parent.children) {
      if (typeof child === "string") continue;
      map.set(child, parent);
      visit(child);
    }
  };
  for (const root of Object.values(world.byId)) visit(root);
  for (let current = map.get(node); current; current = map.get(current)) if (current.hidden) return true;
  return false;
}

function anySnapshot(world) {
  if (spec.snapshot === "portal") return portalSnapshot(world);
  if (spec.snapshot === "guide") return guideSnapshot(world);
  return snapshot(world);
}

async function run(scenario) {
  const world = makeWorld(scenario);
  // A click lands only on an enabled, shown control; with ``focus``, it also focuses it, as a click does in a
  // browser (Safari on a phone does not, which the steps without it stand for).
  const click = (node, focus = false) => {
    if (!world.clickable(node)) {
      world.blocked.push(node ? node.attrs.id || node.className || node.tagName : null);
      return;
    }
    if (focus) world.focused = node;
    node.fire("click");
  };
  world.routes = { ...(scenario.no_locales ? {} : LOCALE_ROUTES), ...scenario.routes };
  const { byId } = world;
  const report = { name: scenario.name, snapshots: {}, error: null };
  try {
    vm.runInNewContext(SCRIPT, world.context, { filename: "app.js" });
    await settle();
    for (const [action, argument, extra] of scenario.steps) {
      if (action === "choose") {
        const file = new File([new Uint8Array(argument.size)], argument.name, { type: argument.type });
        byId["file-input"].files = [file];
        // as in a browser, a chosen file gives the input a value
        byId["file-input"].value = `C:\\fakepath\\${argument.name}`;
        byId["file-input"].fire("change");
      } else if (action === "camera") {
        const file = new File([new Uint8Array(argument.size)], argument.name, { type: argument.type });
        byId["camera-input"].files = [file];
        byId["camera-input"].value = `C:\\fakepath\\${argument.name}`;
        byId["camera-input"].fire("change");
      } else if (action === "cancel" || action === "retry") {
        // a click focuses the button it lands on, as in a browser
        click(byId[`${argument}-${action}`], true);
      } else if (action === "action") {
        click(find(byId["result-body"], has("action-button"))[argument], true);
      } else if (action === "summary") {
        // the focus moves to a collapsible section's toggle in the result (a visitor tabbing there)
        world.focused = find(byId["result-body"], (node) => node.tagName === "summary")[argument];
      } else if (action === "focus") {
        world.focused = byId[argument];
      } else if (action === "elapse") {
        for (const timer of world.timers.splice(0)) timer.handler();
      } else if (action === "offline" || action === "online") {
        for (const handler of world.windowListeners[action] || []) handler({});
      } else if (action === "drop") {
        const file = new File([new Uint8Array(argument.size)], argument.name, { type: argument.type });
        byId.dropzone.fire("drop", { dataTransfer: { files: [file] } });
      } else if (action === "identify") {
        click(byId["identify-button"]);
      } else if (action === "ask") {
        byId["question-input"].value = argument;
        byId["ask-form"].fire("submit");
      } else if (action === "chip") {
        click(byId.suggestions.children[argument]);
      } else if (action === "reset") {
        click(byId["reset-button"]);
      } else if (action === "cite") {
        const button = find(byId["answer-body"], has("cite")).find((node) => seen(node) === argument);
        if (button) button.fire("click");
      } else if (action === "toggle") {
        const button = find(byId["text-list"], has("text-button"))[argument];
        if (button) button.fire("click");
      } else if (action === "break-image") {
        for (const image of find(byId["visual-list"], (node) => node.tagName === "img")) image.fire("error");
      } else if (action === "language") {
        byId["language-select"].value = argument;
        byId["language-select"].fire("change");
      } else if (action === "click") {
        click(world.document.getElementById(argument), true);
      } else if (action === "tap") {
        // a click that leaves the focus where it was, as Safari's does (T5 final security review)
        click(world.document.getElementById(argument), false);
      } else if (action === "input") {
        const field = world.document.getElementById(argument);
        field.value = String(extra);
        field.fire("input");
      } else if (action === "select") {
        const list = world.document.getElementById(argument);
        const offered = list.children.some((option) => typeof option !== "string" && option.attrs.value === extra);
        list.value = offered ? extra : "";
        list.fire("change");
      } else if (action === "change") {
        // a value chosen in a list whose options are not elements of the fake page (the portal's language)
        const list = world.document.getElementById(argument);
        list.value = String(extra);
        list.fire("change");
      } else if (action === "submit") {
        world.document.getElementById(argument).fire("submit");
      } else if (action === "route") {
        world.routes[argument] = extra;
      } else if (action === "release") {
        const resolve = world.held[argument];
        delete world.held[argument];
        if (resolve) resolve();
      } else if (action === "snapshot") {
        report.snapshots[argument] = anySnapshot(world);
        continue;
      } else {
        throw new Error(`unknown step ${action}`);
      }
      await settle();
    }
  } catch (error) {
    report.error = String(error && error.stack ? error.stack : error);
  }
  report.snapshots.end = anySnapshot(world);
  return report;
}

(async () => {
  const reports = [];
  for (const scenario of spec.scenarios) reports.push(await run(scenario));
  process.stdout.write(JSON.stringify(reports));
})();
