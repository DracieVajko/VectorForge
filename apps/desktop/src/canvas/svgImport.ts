/**
 * Reading SVG files.
 *
 * The engine sanitizes everything it stores or exports
 * (backend/app/formats/svg.py). This pass keeps the window itself safe, because
 * an SVG file is untrusted: scripts, event handlers and outside links go away.
 */
import { AppError } from "../services/errors";
import type { Artwork, Shape } from "../stores/workspace";

const ALLOWED_ELEMENTS = new Set([
  "svg", "g", "defs", "symbol", "use", "path", "circle", "ellipse", "rect",
  "line", "polyline", "polygon", "text", "tspan", "title", "desc", "clipPath",
  "mask", "pattern", "linearGradient", "radialGradient", "stop",
]);

const FORBIDDEN_ATTRIBUTES = new Set(["href", "src", "action", "formaction"]);

/** CSS properties that mean the same as an SVG attribute. */
const PAINT = [
  "fill", "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-opacity",
  "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "opacity",
  "stop-color", "stop-opacity", "font-family", "font-size", "font-weight", "text-anchor",
];

const NOT_DRAWN = new Set(["defs", "title", "desc", "symbol", "clipPath", "mask", "pattern"]);

function copyPaint(element: Element, style: CSSStyleDeclaration): void {
  for (const name of PAINT) {
    const value = style.getPropertyValue(name);
    if (value) element.setAttribute(name, value.replace(/px$/, ""));
  }
}

/**
 * Turn `<style>` rules and `style=""` into plain attributes. Illustrator and
 * Inkscape write colours that way, and both are removed by the sanitizer.
 */
function inlineStyles(root: Element): void {
  const css = Array.from(root.querySelectorAll("style"), (node) => node.textContent ?? "").join("\n");
  if (css && typeof CSSStyleSheet === "function" && "replaceSync" in CSSStyleSheet.prototype) {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(css.replace(/@import[^;]*;/g, ""));
    for (const rule of Array.from(sheet.cssRules)) {
      if (!(rule instanceof CSSStyleRule)) continue;
      for (const element of Array.from(root.querySelectorAll(rule.selectorText))) {
        copyPaint(element, rule.style);
      }
    }
  }
  for (const element of Array.from(root.querySelectorAll("[style]"))) {
    for (const part of (element.getAttribute("style") ?? "").split(";")) {
      const [name, value] = part.split(/:(.*)/s);
      if (value && PAINT.includes(name.trim())) {
        element.setAttribute(name.trim(), value.trim().replace(/px$/, ""));
      }
    }
    element.removeAttribute("style");
  }
}

function sanitizeElement(element: Element): void {
  for (const attribute of Array.from(element.attributes)) {
    const name = attribute.name.toLowerCase();
    const value = attribute.value.replace(/\s/g, "").toLowerCase();
    const external =
      FORBIDDEN_ATTRIBUTES.has(name.split(":").pop() ?? "") && !value.startsWith("#");
    if (
      name.startsWith("on") ||
      name === "style" ||
      external ||
      value.includes("javascript:") ||
      /url\((?!['"]?#)/.test(value)
    ) {
      element.removeAttribute(attribute.name);
    }
  }
  for (const child of Array.from(element.children)) {
    if (ALLOWED_ELEMENTS.has(child.localName)) sanitizeElement(child);
    else child.remove();
  }
}

function parse(source: string): Element {
  const parsed = new DOMParser().parseFromString(source, "image/svg+xml");
  const root = parsed.documentElement;
  if (parsed.querySelector("parsererror") || root.localName !== "svg") {
    throw new AppError("svg_invalid");
  }
  return root;
}

/** Safe markup, or an error when the text is not SVG. */
export function sanitizeSvgMarkup(source: string): string {
  const root = parse(source);
  inlineStyles(root);
  sanitizeElement(root);
  return new XMLSerializer().serializeToString(root);
}

function firstColor(element: Element): string {
  for (const node of [element, ...Array.from(element.querySelectorAll("*"))]) {
    for (const name of ["fill", "stroke"]) {
      const value = node.getAttribute(name) ?? "";
      if (/^#[0-9a-f]{6}$/i.test(value)) return value.toLowerCase();
    }
  }
  return "#000000";
}

/** Split an SVG file into layers: one for each top-level element. */
export function artworkFromSvg(source: string, layerName: (tag: string, n: number) => string): Artwork {
  const root = parse(sanitizeSvgMarkup(source));
  const box = (root.getAttribute("viewBox") ?? "").split(/[\s,]+/).map(Number);
  const [left, top, boxWidth, boxHeight] = box.length === 4 && box.every(Number.isFinite) ? box : [0, 0, 0, 0];
  const width = boxWidth || parseFloat(root.getAttribute("width") ?? "") || 512;
  const height = boxHeight || parseFloat(root.getAttribute("height") ?? "") || 512;

  // A single wrapping group says nothing; its children are the real layers.
  const drawn = (parent: Element) =>
    Array.from(parent.children).filter((child) => !NOT_DRAWN.has(child.localName));
  const paint = [root];
  let children = drawn(root);
  while (children.length === 1 && children[0].localName === "g" && drawn(children[0]).length > 0) {
    paint.push(children[0]);
    children = drawn(children[0]);
  }

  const serializer = new XMLSerializer();
  const inner = (element: Element) =>
    Array.from(element.childNodes, (node) => serializer.serializeToString(node)).join("");
  const shared = Array.from(root.querySelectorAll("defs, symbol, clipPath, mask"))
    .filter((node) => !children.some((child) => child.contains(node)))
    .map((node) => (node.localName === "defs" ? inner(node) : serializer.serializeToString(node)))
    .join("");

  const shapes: Shape[] = children.map((child, index) => {
    let markup = serializer.serializeToString(child);
    if (shared && /(url\(['"]?#|href="#)/.test(markup)) markup = `<defs>${shared}</defs>${markup}`;
    for (const parent of [...paint].reverse()) {
      const attributes = Array.from(parent.attributes)
        .filter(({ name }) => PAINT.includes(name) || (name === "transform" && parent !== root))
        .map(({ name, value }) => ` ${name}="${value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;")}"`)
        .join("");
      if (attributes) markup = `<g${attributes}>${markup}</g>`;
    }
    if (left || top) markup = `<g transform="translate(${-left} ${-top})">${markup}</g>`;
    return {
      id: `svg-${index}`,
      name: child.getAttribute("id") || layerName(child.localName, index + 1),
      method: child.localName,
      points: 0,
      svg: layerDocument(markup, width, height),
      visible: true,
      locked: false,
      dx: 0,
      dy: 0,
      color: firstColor(child),
    };
  });
  if (shapes.length === 0) throw new AppError("svg_empty");
  return { width, height, shapes, notes: [] };
}

/** One layer as a whole document, which is how the canvas draws it. */
export function layerDocument(markup: string, width: number, height: number, paint = ""): string {
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" ` +
    `width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"${paint}>${markup}</svg>`
  );
}
