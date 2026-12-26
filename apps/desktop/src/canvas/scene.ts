import type { Artwork } from "../stores/workspace";
import { AppError } from "../services/errors";

const ROOT_PAINT = ["fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin"];

/**
 * The visible layers as one SVG document.
 *
 * Export, saving and the colour picker all use this, so a file always shows
 * exactly what is on the canvas.
 */
export function composeScene({ shapes, width, height }: Artwork): string {
  const parser = new DOMParser();
  const serializer = new XMLSerializer();
  const groups = shapes
    .filter((shape) => shape.visible)
    .map((shape) => {
      const root = parser.parseFromString(shape.svg, "image/svg+xml").documentElement;
      const inner = Array.from(root.childNodes, (node) =>
        serializer.serializeToString(node).replace(/ xmlns(:xlink)?="[^"]*"/g, ""),
      ).join("");
      // Outline layers carry their paint on the root element.
      const paint = ROOT_PAINT.map((name) => {
        const value = root.getAttribute(name);
        return value === null ? "" : ` ${name}="${value}"`;
      }).join("");
      const move = shape.dx || shape.dy ? ` transform="translate(${shape.dx} ${shape.dy})"` : "";
      return `<g${move}${paint}>${inner}</g>`;
    })
    .join("");
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" ` +
    `width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">${groups}</svg>`
  );
}

export function svgUrl(svg: string): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

export function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new AppError("image_unreadable"));
    image.src = url;
  });
}

async function draw(artwork: Artwork, scale: number): Promise<HTMLCanvasElement> {
  const image = await loadImage(svgUrl(composeScene(artwork)));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(artwork.width * scale));
  canvas.height = Math.max(1, Math.round(artwork.height * scale));
  const context = canvas.getContext("2d");
  if (!context) throw new AppError("export_failed");
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas;
}

/** PNG at twice the size (at most 4096 px) with real transparency. */
export async function artworkToPng(artwork: Artwork): Promise<Blob> {
  const scale = Math.min(2, 4096 / Math.max(artwork.width, artwork.height));
  const canvas = await draw(artwork, scale);
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new AppError("export_failed"))),
      "image/png",
    ),
  );
}

/** Colour of one point of the artwork as #rrggbb; null where it is empty. */
export async function colorAt(artwork: Artwork, x: number, y: number): Promise<string | null> {
  if (x < 0 || y < 0 || x >= artwork.width || y >= artwork.height) return null;
  const canvas = await draw(artwork, 1);
  const pixel = canvas.getContext("2d")?.getImageData(Math.floor(x), Math.floor(y), 1, 1).data;
  if (!pixel || pixel[3] === 0) return null;
  return `#${[pixel[0], pixel[1], pixel[2]].map((c) => c.toString(16).padStart(2, "0")).join("")}`;
}
