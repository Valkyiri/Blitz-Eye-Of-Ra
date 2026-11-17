// Layout probe of the demonstration page (tourism product T3). It is run in a browser, not by the test suite:
// open the page, inject this file (for example from the developer tools) and call layoutProbe(). It reports,
// for the width, language and state the page is in, what the T3 criteria measure (PRODUCT_SPEC.md, T3):
//
// - overflow: how many CSS pixels the page is wider than the viewport (0 means no horizontal scrolling);
// - clipped: controls that reach outside the viewport or outside an ancestor that hides its overflow;
// - small: controls smaller than 44 × 44 CSS pixels (a visually hidden file input is measured by its label);
// - lowContrast: text under WCAG 2.2 AA contrast with its background (4.5:1, or 3:1 for large text).
//   The background is composed from the element's ancestors, colours and gradient stops alike; with a
//   gradient the worst stop counts. Text of a disabled control is exempt (WCAG 1.4.3) and counted apart.
//
// Chromium lays out the content of a closed <details> (its boxes have a size), so that content is measured
// as if it were open: the counts are conservative. It reads the page only; it changes nothing and sends
// nothing.
"use strict";

function layoutProbe() {
  const root = document.documentElement;
  const width = root.clientWidth;
  const TARGET = 44;
  const EPSILON = 0.5;

  function shown(element) {
    for (let node = element; node && node.nodeType === 1; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.display === "none" || style.visibility === "hidden") return false;
    }
    const rect = element.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  function hiddenVisually(element) {
    return element.closest(".visually-hidden") !== null;
  }

  function describe(element) {
    const id = element.id ? `#${element.id}` : "";
    const classes = element.classList.length ? `.${[...element.classList].join(".")}` : "";
    const text = (element.textContent || element.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim().slice(0, 40);
    return `${element.tagName.toLowerCase()}${id}${classes} "${text}"`;
  }

  // ----- controls -------------------------------------------------------------------------------------
  const selector = "a[href], button, select, textarea, input:not([type=hidden]), summary, label.button, label.dropzone";
  const controls = [...document.querySelectorAll(selector)].filter((element) => shown(element) && !hiddenVisually(element));
  const small = [];
  const clipped = [];
  for (const element of controls) {
    const rect = element.getBoundingClientRect();
    if (rect.width + EPSILON < TARGET || rect.height + EPSILON < TARGET) {
      small.push({ control: describe(element), width: Math.round(rect.width * 10) / 10, height: Math.round(rect.height * 10) / 10 });
    }
    let outside = rect.left < -EPSILON || rect.right > width + EPSILON;
    for (let node = element.parentElement; node && node !== document.body && !outside; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.overflowX === "visible" && style.overflowY === "visible") continue;
      const box = node.getBoundingClientRect();
      outside = rect.left < box.left - EPSILON || rect.right > box.right + EPSILON || rect.top < box.top - EPSILON || rect.bottom > box.bottom + EPSILON;
    }
    if (outside) clipped.push({ control: describe(element), left: Math.round(rect.left), right: Math.round(rect.right) });
  }

  // ----- contrast -------------------------------------------------------------------------------------
  function parse(value) {
    const match = /rgba?\(([^)]+)\)/.exec(value || "");
    if (!match) return null;
    const parts = match[1].split(/[\s,/]+/).filter(Boolean).map(Number);
    return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 };
  }
  function over(top, bottom) {
    const a = top.a + bottom.a * (1 - top.a);
    if (a === 0) return { r: 0, g: 0, b: 0, a: 0 };
    const mix = (x, y) => (x * top.a + y * bottom.a * (1 - top.a)) / a;
    return { r: mix(top.r, bottom.r), g: mix(top.g, bottom.g), b: mix(top.b, bottom.b), a };
  }
  function luminance(color) {
    const channel = (value) => {
      const c = value / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * channel(color.r) + 0.7152 * channel(color.g) + 0.0722 * channel(color.b);
  }
  function ratio(first, second) {
    const [light, dark] = [luminance(first), luminance(second)].sort((x, y) => y - x);
    return (light + 0.05) / (dark + 0.05);
  }
  function stops(image) {
    if (!image || image === "none") return [];
    return [...image.matchAll(/rgba?\([^)]+\)/g)].map((match) => parse(match[0])).filter(Boolean);
  }
  // Every background the element may stand on: one per combination of gradient stops, worst case kept.
  function backgrounds(element) {
    const chain = [];
    for (let node = element; node && node.nodeType === 1; node = node.parentElement) chain.unshift(node);
    let candidates = [{ r: 0, g: 0, b: 0, a: 1 }];
    for (const node of chain) {
      const style = getComputedStyle(node);
      const color = parse(style.backgroundColor);
      if (color && color.a > 0) candidates = candidates.map((base) => over(color, base));
      const gradient = stops(style.backgroundImage);
      if (gradient.length) {
        const next = [];
        for (const base of candidates) for (const stop of gradient) next.push(over(stop, base));
        // keep the extremes: the lightest and the darkest
        next.sort((x, y) => luminance(x) - luminance(y));
        candidates = next.length > 2 ? [next[0], next[next.length - 1]] : next;
      }
    }
    return candidates;
  }
  function disabled(element) {
    return element.closest(":disabled") !== null || element.closest("[aria-disabled=true]") !== null;
  }
  const lowContrast = [];
  let checked = 0;
  let exempt = 0;
  for (const element of document.querySelectorAll("body *")) {
    const own = [...element.childNodes].some((child) => child.nodeType === 3 && child.textContent.trim());
    if (!own || !shown(element) || hiddenVisually(element)) continue;
    if (disabled(element)) {
      exempt += 1;
      continue;
    }
    checked += 1;
    const style = getComputedStyle(element);
    const text = parse(style.color);
    if (!text) continue;
    const size = parseFloat(style.fontSize);
    const bold = Number(style.fontWeight) >= 700;
    const large = size >= 24 || (size >= 18.66 && bold);
    const needed = large ? 3 : 4.5;
    const worst = Math.min(...backgrounds(element).map((background) => ratio(over(text, background), background)));
    if (worst + 0.005 < needed) lowContrast.push({ text: describe(element), ratio: Math.round(worst * 100) / 100, needed });
  }

  return {
    width,
    lang: root.getAttribute("lang"),
    dir: root.getAttribute("dir"),
    overflow: Math.max(root.scrollWidth, document.body.scrollWidth) - width,
    controls: controls.length,
    small,
    clipped,
    textChecked: checked,
    textExempt: exempt,
    lowContrast,
  };
}
