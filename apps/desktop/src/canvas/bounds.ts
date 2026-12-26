import { sanitizeSvgMarkup } from "./svgImport";

export interface Bounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

const cache = new Map<string, Bounds | null>();

/** Box of everything drawn in a layer, measured by the browser. */
export function boundsOfSvg(svg: string): Bounds | null {
  const known = cache.get(svg);
  if (known !== undefined) return known;
  if (cache.size > 2000) cache.clear();
  const bounds = measure(svg);
  cache.set(svg, bounds);
  return bounds;
}

function measure(source: string): Bounds | null {
  let safe: string;
  try {
    // This is the only place where a layer enters the page itself.
    safe = sanitizeSvgMarkup(source);
  } catch {
    return null;
  }
  const parsed = new DOMParser().parseFromString(safe, "image/svg+xml").documentElement;
  const node = document.importNode(parsed, true) as unknown as SVGSVGElement;
  if (typeof node.getBBox !== "function") return null; // no layout engine in tests
  node.style.cssText = "position:absolute;visibility:hidden;pointer-events:none";
  document.body.append(node);
  try {
    const { x, y, width, height } = node.getBBox();
    return width || height ? { x, y, width, height } : null;
  } catch {
    return null;
  } finally {
    node.remove();
  }
}

export interface Snap {
  dx: number;
  dy: number;
  /** Lines to show, in canvas units. */
  x: number | null;
  y: number | null;
}

/**
 * Correct a movement so that an edge or the middle of `moving` meets an edge or
 * the middle of one of `others`, when it is closer than `tolerance`.
 */
export function snap(moving: Bounds, others: readonly Bounds[], tolerance: number): Snap {
  const result: Snap = { dx: 0, dy: 0, x: null, y: null };
  if (tolerance <= 0) return result;
  const lines = (start: number, size: number) => [start, start + size / 2, start + size];
  const nearest = (own: number[], targets: number[]) => {
    let best: { shift: number; line: number } | null = null;
    for (const from of own) {
      for (const line of targets) {
        const shift = line - from;
        if (Math.abs(shift) <= tolerance && (!best || Math.abs(shift) < Math.abs(best.shift))) {
          best = { shift, line };
        }
      }
    }
    return best;
  };
  const horizontal = nearest(
    lines(moving.x, moving.width),
    others.flatMap((box) => lines(box.x, box.width)),
  );
  const vertical = nearest(
    lines(moving.y, moving.height),
    others.flatMap((box) => lines(box.y, box.height)),
  );
  if (horizontal) Object.assign(result, { dx: horizontal.shift, x: horizontal.line });
  if (vertical) Object.assign(result, { dy: vertical.shift, y: vertical.line });
  return result;
}
