/** SVG markup of what the drawing tools make. */
export interface Point {
  x: number;
  y: number;
}

export interface Pen {
  color: string;
  width: number;
  fontSize: number;
}

const n = (value: number) => String(Math.round(value * 100) / 100);

function box(a: Point, b: Point) {
  return {
    x: Math.min(a.x, b.x),
    y: Math.min(a.y, b.y),
    width: Math.abs(a.x - b.x),
    height: Math.abs(a.y - b.y),
  };
}

export function rectangle(a: Point, b: Point, pen: Pen): string {
  const { x, y, width, height } = box(a, b);
  return `<rect x="${n(x)}" y="${n(y)}" width="${n(width)}" height="${n(height)}" fill="${pen.color}"/>`;
}

export function ellipse(a: Point, b: Point, pen: Pen): string {
  const { x, y, width, height } = box(a, b);
  return (
    `<ellipse cx="${n(x + width / 2)}" cy="${n(y + height / 2)}" ` +
    `rx="${n(width / 2)}" ry="${n(height / 2)}" fill="${pen.color}"/>`
  );
}

/** A smooth line: every point is a control point between two midpoints. */
export function brush(points: readonly Point[], pen: Pen): string {
  const [first, ...rest] = points;
  let d = `M${n(first.x)} ${n(first.y)}`;
  rest.forEach((point, index) => {
    const next = rest[index + 1];
    d += next
      ? `Q${n(point.x)} ${n(point.y)} ${n((point.x + next.x) / 2)} ${n((point.y + next.y) / 2)}`
      : `L${n(point.x)} ${n(point.y)}`;
  });
  // A click without a movement leaves a dot.
  if (rest.length === 0) d += "h0.01";
  return (
    `<path d="${d}" fill="none" stroke="${pen.color}" stroke-width="${n(pen.width)}" ` +
    `stroke-linecap="round" stroke-linejoin="round"/>`
  );
}

export function text(at: Point, content: string, pen: Pen): string {
  const escaped = content.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return (
    `<text x="${n(at.x)}" y="${n(at.y)}" fill="${pen.color}" font-size="${n(pen.fontSize)}" ` +
    `font-family="Arial, Helvetica, sans-serif">${escaped}</text>`
  );
}
