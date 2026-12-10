export interface Bounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

function numbers(value: string | null): number[] {
  return (value ?? "")
    .replace(/,/g, " ")
    .split(/\s+/)
    .map(Number)
    .filter((number) => Number.isFinite(number));
}

function fromNumbers(values: number[]): Bounds | null {
  if (values.length < 2) return null;
  const xs = values.filter((_, index) => index % 2 === 0);
  const ys = values.filter((_, index) => index % 2 === 1);
  if (!xs.length || !ys.length) return null;
  const minX = Math.min(...xs);
  const minY = Math.min(...ys);
  return {
    x: minX,
    y: minY,
    width: Math.max(...xs) - minX,
    height: Math.max(...ys) - minY,
  };
}

/**
 * Bounding box of the first drawable element in a layer SVG.
 *
 * Used for the click/selection rectangle so a click on empty canvas does not
 * select the topmost layer. Path control points overestimate slightly; that
 * is acceptable for a hit area. Returns null when the markup has no geometry.
 */
export function boundsOfSvg(svg: string): Bounds | null {
  const document = new DOMParser().parseFromString(svg, "image/svg+xml");
  const root = document.documentElement;
  const viewBox = numbers(root.getAttribute("viewBox"));
  const canvasWidth = Number(root.getAttribute("width")) || viewBox[2] || 0;
  const canvasHeight = Number(root.getAttribute("height")) || viewBox[3] || 0;
  const element = root.querySelector(
    "path, circle, ellipse, rect, polygon, polyline, line, text",
  );
  if (!element) return null;

  const tag = element.tagName.toLowerCase();
  const number = (name: string) => Number(element.getAttribute(name) ?? NaN);

  if (tag === "circle") {
    const r = number("r");
    if (!Number.isFinite(r)) return null;
    return { x: number("cx") - r, y: number("cy") - r, width: r * 2, height: r * 2 };
  }
  if (tag === "ellipse") {
    const rx = number("rx");
    const ry = number("ry");
    if (!Number.isFinite(rx) || !Number.isFinite(ry)) return null;
    return { x: number("cx") - rx, y: number("cy") - ry, width: rx * 2, height: ry * 2 };
  }
  if (tag === "rect") {
    return {
      x: number("x"),
      y: number("y"),
      width: number("width"),
      height: number("height"),
    };
  }
  if (tag === "line") {
    return fromNumbers([number("x1"), number("y1"), number("x2"), number("y2")]);
  }
  if (tag === "polygon" || tag === "polyline") {
    return fromNumbers(numbers(element.getAttribute("points")));
  }
  if (tag === "path") {
    return fromNumbers(numbers(element.getAttribute("d")));
  }
  if (tag === "text") {
    const fontSize = Number(element.getAttribute("font-size")) || 16;
    const text = element.textContent ?? "";
    const x = number("x") || 0;
    const y = number("y") || 0;
    return { x, y: y - fontSize, width: text.length * fontSize * 0.6, height: fontSize * 1.2 };
  }

  if (canvasWidth && canvasHeight) {
    return { x: 0, y: 0, width: canvasWidth, height: canvasHeight };
  }
  return null;
}
