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
"use strict";

const fs = require("fs");
const vm = require("vm");

const spec = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const SCRIPT = fs.readFileSync(spec.script, "utf8");
const HTML = fs.readFileSync(spec.html, "utf8");
const FORBIDDEN_ATTRIBUTE = /^(on|style$|srcdoc$)/i;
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
  const history = [];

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
    set textContent(value) { this.own = String(value); this.children = []; }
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
    replaceChildren(...items) { this.children = []; this.own = null; this.append(...items); }
    replaceWith(other) { this.replacedBy = other; }
    addEventListener(name, handler) { (this.listeners[name] = this.listeners[name] || []).push(handler); }
    fire(name, event = {}) {
      for (const handler of this.listeners[name] || []) handler({ preventDefault() {}, ...event });
    }
    focus() { world.focused = this; }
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
  function dynamicId(id) {
    let found = null;
    for (const root of roots()) walk(root, (node) => { if (!found && node.attrs.id === id) found = node; });
    return found;
  }

  const world = { byId, keyed, documentElement, forbidden, requests, history, held: {}, focused: null, routes: {}, FakeNode };
  const document = {
    title: (/<title>([^<]*)<\/title>/.exec(HTML) || [null, ""])[1],
    documentElement,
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
    navigator: { languages: scenario.languages || ["en-GB", "en"], language: (scenario.languages || ["en-GB"])[0] },
    location: { search: scenario.search || "", pathname: "/", hash: "" },
    history: { replaceState: (_state, _title, url) => history.push(String(url)) },
    window: { addEventListener() {}, matchMedia: () => ({ matches: true }) },
    fetch: async (address, options = {}) => {
      const sent = { address, method: options.method || "GET" };
      if (options.body && typeof options.body.get === "function") {
        const image = options.body.get("image");
        sent.image_name = image && image.name;
        sent.image_bytes = image && image.size;
        sent.question = options.body.get("question");
        sent.fields = [...options.body.keys()];
      }
      requests.push(sent);
      const route = world.routes[address];
      // A held route answers only when a "release" step names it (or never): a request still in flight.
      if (route && route.hold) await new Promise((resolve) => { world.held[route.hold] = resolve; });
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
    styles: all((node) => Object.keys(node.style).length > 0).map((node) => node.style),
    forbidden: world.forbidden.slice(),
    requests: world.requests.slice(),
  };
}

async function run(scenario) {
  const world = makeWorld(scenario);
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
        byId["file-input"].fire("change");
      } else if (action === "drop") {
        const file = new File([new Uint8Array(argument.size)], argument.name, { type: argument.type });
        byId.dropzone.fire("drop", { dataTransfer: { files: [file] } });
      } else if (action === "identify") {
        byId["identify-button"].fire("click");
      } else if (action === "ask") {
        byId["question-input"].value = argument;
        byId["ask-form"].fire("submit");
      } else if (action === "chip") {
        byId.suggestions.children[argument].fire("click");
      } else if (action === "reset") {
        byId["reset-button"].fire("click");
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
      } else if (action === "route") {
        world.routes[argument] = extra;
      } else if (action === "release") {
        const resolve = world.held[argument];
        delete world.held[argument];
        if (resolve) resolve();
      } else if (action === "snapshot") {
        report.snapshots[argument] = snapshot(world);
        continue;
      } else {
        throw new Error(`unknown step ${action}`);
      }
      await settle();
    }
  } catch (error) {
    report.error = String(error && error.stack ? error.stack : error);
  }
  report.snapshots.end = snapshot(world);
  return report;
}

(async () => {
  const reports = [];
  for (const scenario of spec.scenarios) reports.push(await run(scenario));
  process.stdout.write(JSON.stringify(reports));
})();
