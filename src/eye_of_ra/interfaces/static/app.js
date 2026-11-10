// Blitz: Eye of Ra demonstration page.
//
// Everything shown comes from the v1 API of the same origin: /v1/limits, /v1/version, /v1/landmarks,
// /v1/identify and /v1/ask. Text from the service (names, passages, attributions, notices) is untrusted data:
// it is only ever placed in the page as text, never as markup, and only http(s) addresses become links.
"use strict";

(() => {
  const byId = (id) => document.getElementById(id);

  const ui = {
    service: byId("service-status"),
    dropzone: byId("dropzone"),
    fileInput: byId("file-input"),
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
  };

  const state = {
    file: null,
    previewUrl: null,
    limits: null,
    versions: null,
    landmarks: new Map(),
    available: false,
    busy: false,
    controller: null,
  };

  const DEFAULT_TYPES = ["image/jpeg", "image/png", "image/webp"];
  const TYPE_NAMES = { "image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WebP" };
  const THUMBNAIL_PREFIX = "/v1/evidence/images/";
  const LABEL = /^[VT][0-9]{1,3}$/;
  const EVIDENCE_PLACEHOLDER = ui.evidencePlaceholder.textContent;
  const RESULT_PLACEHOLDER = ui.resultPlaceholder.textContent;
  const ANSWER_PLACEHOLDER = ui.answerPlaceholder.textContent;
  const PAGE_ERROR = "This page could not display the service's answer, so nothing is shown for it.";

  const UNKNOWN_REASONS = {
    low_similarity:
      "The photograph does not match the reference photographs of any supported landmark closely enough, so no landmark is named.",
    low_margin:
      "The photograph resembles two supported landmarks about equally, so no single landmark is named.",
    no_gallery: "This server has no reference photographs to compare with.",
    input_rejected: "The photograph could not be used for recognition.",
  };
  const VIEW_TYPES = {
    exterior_wide: "Wide exterior view",
    facade: "Facade",
    detail: "Detail",
    interior: "Interior",
    night: "Night view",
    aerial: "Aerial view",
    unknown: "View not classified",
  };
  const CLAIM_KINDS = {
    identification: "Identification from the photograph",
    recognition_confidence: "Match strength",
    source_statement: "Quoted from a source",
  };
  const ANSWER_STATUS = {
    answered: ["Answered from the sources", "pill-identified"],
    qualified: ["Answered with a caveat", "pill-caution"],
    unanswered: ["The sources do not answer this", "pill-neutral"],
    abstained: ["Not answered", "pill-neutral"],
  };
  const CHECKS = [
    ["citation_validity", "Citation points to listed evidence"],
    ["verbatim_integrity", "Quotation is word for word, nothing added"],
    ["entity_scope", "About this landmark"],
    ["question_relevance", "Relevant to the question"],
    ["temporal_support", "Date of the information"],
    ["factual_support", "Support among the retrieved sources"],
  ];
  const SCOPES = { site: "about the wider site", mention: "from a page that mentions the landmark" };

  class ServiceError extends Error {
    constructor(code, message) {
      super(message);
      this.code = code;
    }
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
    element.hidden = !visible;
  }

  function humanise(value) {
    return String(value || "").replaceAll("_", " ");
  }

  function fixed(value, digits = 2) {
    return typeof value === "number" && Number.isFinite(value) ? value.toFixed(digits) : "n/a";
  }

  function digitsToTellApart(first, second) {
    if (first === second) return 2;
    for (let digits = 2; digits < 7; digits += 1) if (first.toFixed(digits) !== second.toFixed(digits)) return digits;
    return 7;
  }

  function formatBytes(bytes) {
    if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(bytes % (1024 * 1024) ? 1 : 0)} MB`;
    if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
    return `${bytes} bytes`;
  }

  function typeNames(types) {
    const names = types.map((type) => TYPE_NAMES[type] || type);
    return names.length > 1 ? `${names.slice(0, -1).join(", ")} or ${names[names.length - 1]}` : names.join("");
  }

  function hostOf(url) {
    try {
      const parsed = new URL(url);
      return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.host : null;
    } catch {
      return null;
    }
  }

  function externalLink(url, text) {
    if (!hostOf(url)) return null;
    return node("a", { text, attrs: { href: new URL(url).href, target: "_blank", rel: "noopener noreferrer" } });
  }

  function landmarkName(landmarkId) {
    const landmark = state.landmarks.get(landmarkId);
    return landmark ? landmark.name_en : landmarkId;
  }

  function callout(kind, title, text) {
    return node("div", { className: `callout callout-${kind}` }, [
      node("span", { className: "callout-title", text: title }),
      node("span", { text }),
    ]);
  }

  // ----- talking to the service ------------------------------------------------------------------------

  async function call(path, options = {}) {
    let response;
    try {
      response = await fetch(path, { ...options, headers: { Accept: "application/json" } });
    } catch (error) {
      if (error && error.name === "AbortError") throw error;
      throw new ServiceError("network", "The server could not be reached. Check that it is running, then try again.");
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
      throw new ServiceError(code, detail || `The service answered with an error (${response.status}).`);
    }
    if (body === null) throw new ServiceError("http_error", "The service sent an answer this page could not read.");
    return body;
  }

  // ----- start-up --------------------------------------------------------------------------------------

  async function start() {
    wire();
    try {
      state.limits = await call("/v1/limits");
      applyLimits();
    } catch {
      state.limits = null;
    }
    try {
      const [versions, catalogue] = await Promise.all([call("/v1/version"), call("/v1/landmarks")]);
      state.versions = versions;
      state.available = true;
      setCatalogue(catalogue);
      renderVersions(versions);
      setService("ready", `Ready · ${catalogue.count} landmark${catalogue.count === 1 ? "" : "s"} supported`);
    } catch (error) {
      state.available = false;
      const text = error instanceof ServiceError ? error.message : "The service could not be reached.";
      setService("unavailable", error && error.code === "pipeline_unavailable" ? "Recognition is not set up" : "Service unavailable");
      ui.coverageSummary.textContent = text;
      ui.resultPlaceholder.textContent = `${text} The README of the project lists the setup steps.`;
    }
    refreshControls();
  }

  function setService(stateName, text) {
    ui.service.dataset.state = stateName;
    ui.service.textContent = text;
  }

  function applyLimits() {
    const limits = state.limits;
    if (!limits) return;
    ui.uploadHint.textContent = `${typeNames(limits.allowed_image_types)} · up to ${formatBytes(limits.max_image_bytes)}`;
    ui.fileInput.setAttribute("accept", limits.allowed_image_types.join(","));
    ui.questionInput.setAttribute("maxlength", String(limits.max_question_chars));
    ui.questionHint.textContent = `Leave the question empty for a short overview. Up to ${limits.max_question_chars} characters.`;
    if (limits.images_persisted) {
      ui.privacyNote.textContent = "Your photograph is sent only to this server, which is set up to keep uploaded photographs.";
    }
  }

  function setCatalogue(catalogue) {
    state.landmarks = new Map(catalogue.landmarks.map((landmark) => [landmark.id, landmark]));
    const unaudited = catalogue.landmarks.filter((landmark) => landmark.validation_status !== "validated").length;
    const version = catalogue.dataset_version ? ` (dataset version ${catalogue.dataset_version})` : "";
    const audit = unaudited ? " The labels of their reference photographs have not been audited by a person." : "";
    ui.coverageSummary.textContent = `This server recognises ${catalogue.count} landmark${catalogue.count === 1 ? "" : "s"}${version}.${audit}`;
    ui.coverageList.replaceChildren(
      ...catalogue.landmarks.map((landmark) =>
        node("li", {}, [
          node("span", { className: "coverage-name", text: landmark.name_en }),
          node("span", { className: "coverage-name-ar", text: landmark.name_ar, attrs: { lang: "ar", dir: "rtl" } }),
          node("span", {
            className: "coverage-meta",
            text: `${landmark.site.name_en} · ${landmark.reference_images} reference photographs · ${landmark.text_sources} text sources`,
          }),
        ]),
      ),
    );
  }

  function renderVersions(versions) {
    const rows = [
      ["Image model", versions.model_id],
      ["Recognizer", [versions.recognizer, versions.rule].filter(Boolean).map(humanise).join(", ")],
      ["Acceptance threshold", typeof versions.threshold === "number" ? fixed(versions.threshold, 3) : null],
      ["Minimum lead", typeof versions.min_margin === "number" ? fixed(versions.min_margin, 3) : null],
      ["Reference photographs", versions.gallery_size],
      ["Dataset version", versions.dataset_version],
      ["Text retriever", versions.text_retriever],
      ["Evidence selection", versions.fusion_policy],
      ["Answer policy", versions.answer_policy],
      ["Interface contract", versions.contract ? `v1 (${versions.contract})` : versions.api],
      ["Software version", versions.package],
    ];
    ui.versions.replaceChildren(
      ...rows
        .filter(([, value]) => value !== null && value !== undefined && value !== "")
        .flatMap(([name, value]) => [node("dt", { text: name }), node("dd", { text: value })]),
    );
  }

  // ----- choosing a photograph -------------------------------------------------------------------------

  function wire() {
    ui.fileInput.addEventListener("change", () => selectFile(ui.fileInput.files && ui.fileInput.files[0]));
    ui.identifyButton.addEventListener("click", () => identify());
    ui.resetButton.addEventListener("click", () => reset());
    ui.askForm.addEventListener("submit", (event) => {
      event.preventDefault();
      ask(ui.questionInput.value);
    });
    for (const chip of ui.suggestions.querySelectorAll("button")) {
      chip.addEventListener("click", () => {
        ui.questionInput.value = chip.dataset.question || "";
        ask(ui.questionInput.value);
      });
    }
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
    if (!file) return "No file was chosen.";
    if (file.size === 0) return "That file is empty.";
    const allowed = state.limits ? state.limits.allowed_image_types : DEFAULT_TYPES;
    const type = (file.type || "").toLowerCase();
    if (type === "image/heic" || type === "image/heif" || /[.]hei[cf]$/i.test(file.name || "")) {
      return `HEIC photographs are not accepted yet. Export the photograph as ${typeNames(allowed)} and try again.`;
    }
    if (type && !allowed.includes(type)) {
      return `That file type is not accepted. Choose a ${typeNames(allowed)} photograph.`;
    }
    if (state.limits && file.size > state.limits.max_image_bytes) {
      return `That photograph is ${formatBytes(file.size)}. The limit is ${formatBytes(state.limits.max_image_bytes)}.`;
    }
    return null;
  }

  function selectFile(file) {
    cancel();
    clearResults();
    releasePreview();
    const problem = fileProblem(file);
    if (problem) {
      state.file = null;
      ui.fileInput.value = "";
      ui.uploadError.textContent = problem;
      show(ui.uploadError, true);
      show(ui.preview, false);
      refreshControls();
      return;
    }
    show(ui.uploadError, false);
    state.file = file;
    state.previewUrl = URL.createObjectURL(file);
    show(ui.previewImage, true);
    ui.previewImage.src = state.previewUrl;
    ui.previewCaption.textContent = `${file.name || "Photograph"} · ${formatBytes(file.size)}`;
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
    ui.fileInput.value = "";
    ui.questionInput.value = "";
    show(ui.preview, false);
    show(ui.uploadError, false);
    refreshControls();
    ui.fileInput.focus();
  }

  function cancel() {
    if (state.controller) state.controller.abort();
    state.controller = null;
    state.busy = false;
  }

  function refreshControls() {
    const usable = Boolean(state.file) && state.available && !state.busy;
    ui.identifyButton.disabled = !usable;
    ui.askButton.disabled = !usable;
    ui.questionInput.disabled = !(Boolean(state.file) && state.available);
    for (const chip of ui.suggestions.querySelectorAll("button")) chip.disabled = !usable;
    show(ui.resetButton, Boolean(state.file));
  }

  function clearResults() {
    ui.resultBody.replaceChildren();
    ui.answerBody.replaceChildren();
    ui.visualList.replaceChildren();
    ui.textList.replaceChildren();
    for (const element of [ui.resultBody, ui.resultError, ui.resultLoading, ui.answerBody, ui.answerError, ui.answerLoading, ui.evidenceBody]) {
      show(element, false);
    }
    ui.evidencePlaceholder.textContent = EVIDENCE_PLACEHOLDER;
    if (state.available) ui.resultPlaceholder.textContent = RESULT_PLACEHOLDER;
    ui.answerPlaceholder.textContent = ANSWER_PLACEHOLDER;
    for (const element of [ui.resultPlaceholder, ui.answerPlaceholder, ui.evidencePlaceholder]) show(element, true);
  }

  // ----- identify and ask ------------------------------------------------------------------------------

  function upload(question) {
    const form = new FormData();
    // The file name stays on this device: the service decides the type from the bytes.
    form.append("image", state.file, "photograph");
    if (question) form.append("question", question);
    return form;
  }

  function begin(kind) {
    cancel();
    state.busy = true;
    state.controller = new AbortController();
    // A question about a photograph that is already identified leaves that result where it is.
    if (kind === "identify" || ui.resultBody.hidden) {
      show(ui.resultPlaceholder, false);
      show(ui.resultError, false);
      show(ui.resultBody, false);
      show(ui.resultLoading, true);
      ui.result.setAttribute("aria-busy", "true");
    }
    if (kind === "ask") {
      show(ui.answerPlaceholder, false);
      show(ui.answerError, false);
      show(ui.answerBody, false);
      show(ui.answerLoading, true);
      ui.answer.setAttribute("aria-busy", "true");
    }
    refreshControls();
    return state.controller;
  }

  function finish(controller) {
    if (state.controller !== controller) return false;
    state.busy = false;
    state.controller = null;
    show(ui.resultLoading, false);
    show(ui.answerLoading, false);
    ui.result.setAttribute("aria-busy", "false");
    ui.answer.setAttribute("aria-busy", "false");
    refreshControls();
    return true;
  }

  function fail(error, kind) {
    const text = error instanceof ServiceError ? error.message : PAGE_ERROR;
    if (kind === "ask") {
      // The message belongs to the question. What was identified before stays; if nothing was, the result
      // panel goes back to its opening sentence.
      ui.answerError.textContent = text;
      show(ui.answerBody, false);
      show(ui.answerError, true);
      if (ui.resultBody.hidden) show(ui.resultPlaceholder, true);
      return;
    }
    ui.resultError.textContent = text;
    show(ui.resultBody, false);
    show(ui.resultError, true);
  }

  async function request(kind, path, question) {
    if (!state.file || state.busy || !state.available) return;
    const controller = begin(kind);
    let body;
    try {
      body = await call(path, { method: "POST", body: upload(question), signal: controller.signal });
    } catch (error) {
      if (error && error.name === "AbortError") return;
      if (finish(controller)) fail(error, kind);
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
      // An answer this page cannot display is shown as that, never as a half-filled or empty panel.
      fail(new ServiceError("page", PAGE_ERROR), kind);
    }
  }

  function identify() {
    return request("identify", "/v1/identify", null);
  }

  function ask(rawQuestion) {
    return request("ask", "/v1/ask", String(rawQuestion || "").trim());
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
      parts.push(node("span", { className: `pill ${weak ? "pill-caution" : "pill-identified"}`, text: weak ? "Identified · weak match" : "Identified" }));
      const siteLevel = decision.level === "site";
      const named = landmark && siteLevel ? landmark.site : landmark;
      parts.push(node("h3", { className: "result-name", text: named ? named.name_en : siteLevel ? top.site_id : top.landmark_id }));
      if (named) parts.push(node("p", { className: "result-name-ar", text: named.name_ar, attrs: { lang: "ar", dir: "rtl" } }));
      if (landmark) {
        const where = siteLevel ? landmark.region.name_en : `${landmark.site.name_en} · ${landmark.region.name_en}`;
        parts.push(node("p", { className: "result-where", text: where }));
      }
      if (siteLevel) {
        parts.push(callout("info", "Site-level match", "The photograph is matched to this site, not to one monument within it."));
      }
      if (weak) {
        parts.push(
          callout(
            "caution",
            "Weak match",
            "This photograph is only just above the acceptance threshold. Treat the identification as uncertain: a similar monument that is not in the supported list can score like this.",
          ),
        );
      }
      parts.push(scoreBlock(decision, body.versions, false));
      parts.push(
        callout(
          "info",
          "Limited coverage",
          `Eye of Ra knows ${supported} landmark${supported === 1 ? "" : "s"}. A lookalike monument outside that list can be mistaken for one of them, and unknown-landmark detection has not met its target.`,
        ),
      );
    } else {
      parts.push(node("span", { className: "pill pill-unknown", text: "Not identified" }));
      parts.push(node("h3", { className: "result-name", text: "Unknown" }));
      parts.push(node("p", { className: "result-where", text: UNKNOWN_REASONS[decision.reason] || "No supported landmark is named for this photograph." }));
      if (body.site_hint) {
        const names = body.site_hint.candidate_landmark_ids.map(landmarkName).join(", ");
        parts.push(callout("info", "Possible site", `The photograph may show a place where these supported landmarks stand: ${names}. None of them is named.`));
      }
      parts.push(
        callout(
          "info",
          "What this means",
          `Unknown is the correct result for anything outside the ${supported} supported landmark${supported === 1 ? "" : "s"}. For a supported landmark, a closer, front-on photograph in daylight may be recognised.`,
        ),
      );
      if (decision.hypotheses.length) {
        const details = node("details", { className: "details" }, [
          node("summary", { text: "Closest candidates (diagnostic, not an identification)" }),
          scoreBlock(decision, body.versions, true),
          node(
            "ul",
            { className: "candidate-list" },
            decision.hypotheses.slice(0, 4).map((hypothesis) =>
              node("li", {}, [
                node("span", { text: landmarkName(hypothesis.landmark_id) }),
                node("span", { text: `score ${fixed(hypothesis.score)}` }),
              ]),
            ),
          ),
        ]);
        parts.push(details);
      }
    }
    ui.resultBody.replaceChildren(...parts.filter(Boolean));
    show(ui.resultPlaceholder, false);
    show(ui.resultBody, true);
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
        node("span", { text: nearest ? "Similarity to the closest reference photograph" : "Recognizer score" }),
        node("span", { className: "score-value", text: fixed(top.score, digits) }),
      ]),
    );
    if (nearest && twoRules && threshold !== null) {
      const meter = node("div", {
        className: "meter",
        attrs: { role: "img", "aria-label": `Similarity ${fixed(top.score, digits)}; a landmark is named at ${fixed(threshold, digits)} or more` },
      });
      const fill = node("div", { className: below ? "meter-fill is-below" : "meter-fill" });
      fill.style.width = `${Math.max(0, Math.min(1, top.score)) * 100}%`;
      const tick = node("div", { className: "meter-threshold" });
      tick.style.left = `${Math.max(0, Math.min(1, threshold)) * 100}%`;
      meter.append(fill, tick);
      block.append(meter);
      const second = decision.hypotheses[1];
      const margin = typeof versions.min_margin === "number" ? versions.min_margin : null;
      const lead = second && margin !== null
        ? ` Its lead over the next landmark is ${fixed(top.score - second.score, digitsToTellApart(top.score - second.score, margin))}; at least ${fixed(margin, digitsToTellApart(top.score - second.score, margin))} is required.`
        : "";
      block.append(
        node("p", {
          className: "score-legend",
          text: `Scale 0 to 1. A landmark is named at ${fixed(threshold, digits)} or more (the marker).${lead} This is a similarity score, not a probability.`,
        }),
      );
    } else {
      block.append(node("p", { className: "score-legend", text: "A score of the recognizer, not a probability." }));
    }
    return block;
  }

  // ----- answer ----------------------------------------------------------------------------------------

  function renderAnswer(body, question) {
    const answer = body.answer;
    const parts = [];
    const [statusText, statusClass] = ANSWER_STATUS[answer.status] || [humanise(answer.status), "pill-neutral"];
    parts.push(
      node("div", { className: "answer-head" }, [
        node("span", { className: `pill ${statusClass}`, text: statusText }),
        node("p", { className: "answer-question", text: question ? `“${question}”` : "Overview" }),
      ]),
    );
    if (answer.abstained) {
      const unknown = body.decision.status !== "identified";
      parts.push(
        callout(
          "info",
          "No answer",
          unknown
            ? "Eye of Ra does not answer questions about a photograph it could not identify."
            : answer.abstain_reason || "No answer could be given safely from the evidence.",
        ),
      );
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
      parts.push(callout("caution", notice.code === "low_confidence_identification" ? "Weak match" : "Note", notice.text));
    }
    const withheld = (answer.verification_issues || []).length;
    if (withheld) {
      parts.push(callout("caution", "Left out", `${withheld} statement${withheld === 1 ? "" : "s"} did not pass a rule check and ${withheld === 1 ? "is" : "are"} not shown.`));
    }
    if (answer.sentences.length) {
      parts.push(
        node("p", {
          className: "answer-footnote",
          text: "Statements are quoted from the listed sources and checked by rules. No person has reviewed this answer, and a rule check does not establish that a statement is true.",
        }),
      );
    }
    ui.answerBody.replaceChildren(...parts);
    show(ui.answerPlaceholder, false);
    show(ui.answerBody, true);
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
    const button = node("button", { className: "cite", text: label, attrs: { type: "button", "aria-label": `Show evidence ${label}` } });
    button.addEventListener("click", () => highlight(label));
    return button;
  }

  function highlight(label) {
    const card = byId(`evidence-${label}`);
    if (!card) return;
    for (const other of document.querySelectorAll(".card.is-highlighted")) other.classList.remove("is-highlighted");
    card.classList.add("is-highlighted");
    card.scrollIntoView({ block: "center", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    card.focus({ preventScroll: true });
  }

  function checkResult(key, verification, claim) {
    const result = humanise(verification[key]);
    // The service reports this check as passed for a statement that quotes nothing; say that it quotes nothing.
    return key === "verbatim_integrity" && !claim.quote ? `${result} (nothing is quoted)` : result;
  }

  function claimItem(sentence, claim, known) {
    const text = node("p", { className: "claim-text" });
    text.append(citedText(sentence, known));
    const item = node("li", { className: "claim" }, [text]);
    if (!claim) return item;
    const tags = [node("span", { className: "tag", text: CLAIM_KINDS[claim.kind] || humanise(claim.kind) })];
    if (claim.as_of) {
      const dated = `source as of ${claim.as_of}`;
      tags.push(node("span", { className: claim.time_sensitive ? "tag tag-caution" : "tag", text: claim.time_sensitive ? `${dated}; may have changed` : dated }));
    } else if (claim.time_sensitive) {
      tags.push(node("span", { className: "tag tag-caution", text: "may have changed" }));
    }
    if (claim.disputed) tags.push(node("span", { className: "tag tag-caution", text: "sources disagree" }));
    if (SCOPES[claim.scope]) tags.push(node("span", { className: "tag", text: SCOPES[claim.scope] }));
    const others = (claim.corroborated_by || []).length;
    if (others) tags.push(node("span", { className: "tag", text: `also stated by ${others} other source${others === 1 ? "" : "s"}` }));
    item.append(node("div", { className: "claim-meta" }, tags));
    if (claim.verification) {
      const verification = claim.verification;
      item.append(
        node("details", { className: "details" }, [
          node("summary", { text: "Rule checks for this statement" }),
          node(
            "ul",
            { className: "check-list" },
            CHECKS.map(([key, name]) => node("li", {}, [node("span", { text: name }), node("span", { text: checkResult(key, verification, claim) })])),
          ),
          node("p", { className: "fine-print", text: `${verification.reason} These are rule checks on the retrieved evidence; they do not establish that the statement is true.` }),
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
    if (!any) {
      ui.evidencePlaceholder.textContent = identified
        ? "No evidence was returned for this result."
        : "No evidence is shown for a photograph that was not identified.";
    }
  }

  function cardLabel(label, fallback) {
    return node("span", { className: label ? "card-label" : "card-label card-label-uncited", text: label || fallback });
  }

  function cardShell(label) {
    const attrs = { tabindex: "-1" };
    if (label) attrs.id = `evidence-${label}`;
    return node("li", { className: "card", attrs });
  }

  function visualCard(item, index, labels, answered) {
    const label = labels.get(item.image_id) || null;
    const card = cardShell(label);
    const view = VIEW_TYPES[item.view_type] || humanise(item.view_type);
    const name = landmarkName(item.landmark_id);
    const missing = node("div", { className: "card-image-missing", text: "No preview is served for this photograph. Use the source link." });
    const reduced = typeof item.thumbnail_url === "string" && item.thumbnail_url.startsWith(THUMBNAIL_PREFIX);
    if (reduced) {
      const image = node("img", {
        className: "card-image",
        attrs: { src: item.thumbnail_url, alt: `Reference photograph of ${name}: ${view.toLowerCase()}`, loading: "lazy" },
      });
      image.addEventListener("error", () => image.replaceWith(missing));
      card.append(image);
    } else {
      card.append(missing);
    }
    const body = node("div", { className: "card-body" }, [
      node("div", { className: "card-head" }, [
        cardLabel(label, answered ? "Not cited" : `Photograph ${index + 1}`),
        node("span", { className: "card-fact", text: `similarity ${fixed(item.similarity)}` }),
      ]),
      node("div", { className: "card-title", text: `${name} · ${view}` }),
      node("p", { className: "card-credit", text: item.attribution_text || "No attribution is required for this photograph." }),
      node("p", { className: "card-credit", text: reduced ? `License: ${item.license}. Shown reduced in size.` : `License: ${item.license}.` }),
    ]);
    const host = hostOf(item.source_url);
    const link = host ? externalLink(item.source_url, `Source page on ${host}`) : null;
    if (link) body.append(node("p", { className: "card-credit" }, [link]));
    card.append(body);
    return card;
  }

  function textCard(item, labels) {
    const label = labels.get(item.chunk_id) || null;
    const card = cardShell(label);
    const passage = node("p", { className: "card-passage is-clamped", text: item.text });
    const toggle = node("button", { className: "text-button", text: "Show the full passage", attrs: { type: "button", "aria-expanded": "false" } });
    toggle.addEventListener("click", () => {
      const clamped = passage.classList.toggle("is-clamped");
      toggle.textContent = clamped ? "Show the full passage" : "Show less";
      toggle.setAttribute("aria-expanded", String(!clamped));
    });
    const body = node("div", { className: "card-body" }, [
      node("div", { className: "card-head" }, [
        cardLabel(label, "Retrieved, not quoted"),
        node("span", { className: "card-fact", text: [item.section, SCOPES[item.scope]].filter(Boolean).join(" · ") }),
      ]),
      passage,
      toggle,
      node("p", { className: "card-credit", text: item.attribution_text }),
      node("p", { className: "card-credit", text: `License: ${item.license}.` }),
    ]);
    const host = hostOf(item.source_url);
    const link = host ? externalLink(item.source_url, `Read the source on ${host}`) : null;
    if (link) body.append(node("p", { className: "card-credit" }, [link]));
    card.append(body);
    return card;
  }

  start();
})();
