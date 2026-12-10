import type { Shape } from "../stores/workspace";

/**
 * Compose the current layers into one SVG document.
 *
 * This is the single export source: it includes exactly the layers the user
 * sees, with their offsets, visibility, colour edits and the detected
 * background. Never export a stale reconstruction snapshot instead.
 */
export function composeScene(shapes: Shape[], width: number, height: number): string {
  const parser = new DOMParser();
  const serializer = new XMLSerializer();
  const groups = shapes
    .filter((shape) => shape.visible)
    .map((shape) => {
      const parsed = parser.parseFromString(shape.svg, "image/svg+xml");
      const root = parsed.documentElement;
      const inner = Array.from(root.childNodes)
        .map((node) => serializer.serializeToString(node))
        .join("");
      // Layer SVGs carry their paint on the root element (mono outlines), so
      // copy it onto the group or the extracted paths lose their stroke.
      const paint = ["fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin"]
        .map((name) => {
          const value = root.getAttribute(name);
          return value === null ? "" : ` ${name}="${value}"`;
        })
        .join("");
      return `<g transform="translate(${shape.dx} ${shape.dy})"${paint}>${inner}</g>`;
    })
    .join("");
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" ` +
    `viewBox="0 0 ${width} ${height}">${groups}</svg>`
  );
}
