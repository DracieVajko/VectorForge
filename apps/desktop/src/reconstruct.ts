/** Between the settings, the engine and the layers on the canvas. */
import { t, tn } from "./i18n";
import type { Reconstruction, TraceOptions } from "./services/api";
import type { SettingsValues } from "./settings/schema";
import { layerDocument } from "./canvas/svgImport";
import type { Artwork, Shape } from "./stores/workspace";

const OUTLINE = ' fill="none" stroke="#111111" stroke-width="1.5"';

/** Options of the engine for the chosen settings (backend `ReconstructRequest`). */
export function traceOptions(values: SettingsValues): TraceOptions {
  const minArea = values["trace.min_region"];
  const shared: TraceOptions = {
    max_side: 2048,
    smoothing: values["trace.smoothing"] / 100,
    ...(minArea > 0 ? { min_area: minArea } : {}),
  };
  const style = values["trace.style"];
  if (style !== "color") {
    return {
      ...shared,
      mode: "mono",
      fill: style === "filled",
      // Without the wish to invert, the engine finds the background itself.
      ...(values["trace.invert"] ? { invert: true } : {}),
    };
  }
  const font = values["ocr.font"].trim();
  return {
    ...shared,
    mode: "color",
    colors: values["trace.colors"],
    transparent_background: values["trace.transparent"],
    gradients: values["trace.gradients"],
    centerline: values["trace.centerline"],
    centerline_max_width: 0.04,
    ocr_text: values["ocr.enabled"],
    ...(font ? { font_family: font } : {}),
  };
}

export function artworkFromResult(result: Reconstruction): Artwork {
  const { width, height } = result;
  const layer = (part: Pick<Shape, "id" | "name" | "method" | "points" | "svg" | "color">): Shape => ({
    ...part,
    visible: true,
    locked: false,
    dx: 0,
    dy: 0,
  });

  const shapes: Shape[] = [];
  if (result.mode === "color") {
    if (result.background) {
      shapes.push({
        ...layer({
          id: "background",
          name: t("layer.background"),
          method: "background",
          points: 0,
          svg: layerDocument(result.background, width, height),
          color: "#000000",
        }),
        locked: true,
      });
    }
    result.layers.forEach((part, index) => {
      const paint =
        part.element ||
        `<path d="${part.path_data}" fill="${part.fill || part.color}" fill-rule="evenodd"/>`;
      shapes.push(
        layer({
          id: `color-${index}`,
          name: `${part.color} · ${tn("count.shapes", part.shapes)}`,
          method: "color",
          points: part.rings,
          svg: layerDocument(part.defs ? `<defs>${part.defs}</defs>${paint}` : paint, width, height),
          color: part.color,
        }),
      );
    });
    if (result.text) {
      shapes.push(
        layer({
          id: "text",
          name: t("layer.text"),
          method: "text",
          points: 0,
          svg: layerDocument(result.text, width, height),
          color: "#000000",
        }),
      );
    }
  } else if (result.shapes.length > 0 && /fill-rule="evenodd"/.test(result.svg)) {
    // One path whose holes would be lost if it were split.
    shapes.push(
      layer({
        id: "filled",
        name: t("layer.filled"),
        method: "compound",
        points: result.shapes.reduce((sum, shape) => sum + shape.points, 0),
        svg: result.svg,
        color: "#111111",
      }),
    );
  } else {
    result.shapes.forEach((shape, index) => {
      shapes.push(
        layer({
          id: `shape-${index}`,
          name: t("layer.shape", { number: index + 1 }),
          method: shape.method,
          points: shape.points,
          svg: layerDocument(shape.svg, width, height, OUTLINE),
          color: "#111111",
        }),
      );
    });
  }
  return { width, height, shapes, notes: [] };
}
