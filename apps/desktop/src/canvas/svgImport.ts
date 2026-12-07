/**
 * Client-side SVG import safety net for the render spike.
 *
 * The authoritative sanitizer lives in the backend
 * (backend/app/formats/svg.py). This client-side pass keeps the UI safe
 * while previewing before a document is sent to the sidecar.
 */

const ALLOWED_ELEMENTS = new Set([
  "svg", "g", "defs", "symbol", "use", "path", "circle", "ellipse", "rect",
  "line", "polyline", "polygon", "text", "tspan", "title", "desc", "clipPath",
  "mask", "pattern", "linearGradient", "radialGradient", "stop",
]);

const FORBIDDEN_ATTRIBUTES = new Set(["href", "src", "action", "formaction"]);

function isExternal(value: string): boolean {
  return !value.trim().toLowerCase().startsWith("#");
}

function sanitizeElement(element: Element): void {
  for (const attr of Array.from(element.attributes)) {
    const name = attr.name.toLowerCase();
    const value = attr.value;
    const lowered = value.replace(/\s/g, "").toLowerCase();
    const unsafe =
      name.startsWith("on") ||
      (FORBIDDEN_ATTRIBUTES.has(name.split(":").pop() ?? "") && isExternal(value)) ||
      lowered.includes("javascript:") ||
      lowered.includes("url(http") ||
      lowered.includes("url(//") ||
      lowered.includes("url(file");
    if (unsafe) element.removeAttribute(attr.name);
  }

  for (const child of Array.from(element.children)) {
    if (ALLOWED_ELEMENTS.has(child.localName)) {
      sanitizeElement(child);
    } else {
      element.removeChild(child);
    }
  }
}

/** Parse SVG text and return sanitized markup, or throw on invalid input. */
export function sanitizeSvgMarkup(source: string): string {
  const doc = new DOMParser().parseFromString(source, "image/svg+xml");
  if (doc.querySelector("parsererror")) {
    throw new Error("Invalid SVG: could not parse the file.");
  }
  const root = doc.documentElement;
  if (root.localName !== "svg") {
    throw new Error("Invalid SVG: root element is not <svg>.");
  }
  sanitizeElement(root);
  return new XMLSerializer().serializeToString(root);
}
