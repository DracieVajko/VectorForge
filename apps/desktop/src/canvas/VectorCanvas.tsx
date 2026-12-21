import { useCallback, useEffect, useRef, useState } from "react";
import { reconstructImage } from "../services/api";
import { useWorkspace, type Shape } from "../stores/workspace";
import { boundsOfSvg } from "./bounds";
import { composeScene } from "./scene";
import { sanitizeSvgMarkup } from "./svgImport";

const RASTER_TYPES = ["image/png", "image/jpeg", "image/webp"];

function readAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("Could not read the file."));
    reader.readAsDataURL(file);
  });
}

function toDataUrl(svg: string): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** Rasterise an SVG at up to 2x (capped at 4096 px) with real alpha. */
async function svgToPng(
  svg: string,
  fallbackWidth: number,
  fallbackHeight: number,
): Promise<Blob> {
  const parsed = new DOMParser().parseFromString(svg, "image/svg+xml");
  const width = Number(parsed.documentElement.getAttribute("width")) || fallbackWidth;
  const height = Number(parsed.documentElement.getAttribute("height")) || fallbackHeight;
  const scale = Math.min(2, 4096 / Math.max(width, height, 1));
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml;charset=utf-8" }));
  try {
    const image = new Image();
    await new Promise<void>((resolve, reject) => {
      image.onload = () => resolve();
      image.onerror = () => reject(new Error("The SVG could not be rendered for PNG export."));
      image.src = url;
    });
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Canvas is not available for PNG export.");
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    return await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob(
        (blob) => (blob ? resolve(blob) : reject(new Error("PNG encoding failed."))),
        "image/png",
      );
    });
  } finally {
    URL.revokeObjectURL(url);
  }
}

interface DragState {
  kind: "pan" | "move" | null;
  startX: number;
  startY: number;
  shapeId?: string;
}

/**
 * Vector canvas with zoom, pan and move, modelled on a desktop vector editor.
 *
 * Layers are real: each row in the Layers panel is one shape here, so
 * visibility and lock toggles change what is drawn.
 */
export default function VectorCanvas() {
  const shapes = useWorkspace((s) => s.shapes);
  const selectedId = useWorkspace((s) => s.selectedId);
  const select = useWorkspace((s) => s.select);
  const tool = useWorkspace((s) => s.tool);
  const setTool = useWorkspace((s) => s.setTool);
  const viewport = useWorkspace((s) => s.viewport);
  const setViewport = useWorkspace((s) => s.setViewport);
  const zoomBy = useWorkspace((s) => s.zoomBy);
  const resetView = useWorkspace((s) => s.resetView);
  const moveShape = useWorkspace((s) => s.moveShape);
  const canvas = useWorkspace((s) => s.canvas);
  const setShapes = useWorkspace((s) => s.setShapes);
  const setSourceImage = useWorkspace((s) => s.setSourceImage);
  const setReconstructing = useWorkspace((s) => s.setReconstructing);
  const reconstructing = useWorkspace((s) => s.reconstructing);
  const setStats = useWorkspace((s) => s.setStats);
  const stats = useWorkspace((s) => s.stats);
  const clear = useWorkspace((s) => s.clear);

  const vectorInput = useRef<HTMLInputElement>(null);
  const rasterInput = useRef<HTMLInputElement>(null);
  const surface = useRef<HTMLDivElement>(null);
  const drag = useRef<DragState>({ kind: null, startX: 0, startY: 0 });

  const [error, setError] = useState<string | null>(null);
  const [invert, setInvert] = useState(false);
  const [renderMode, setRenderMode] = useState<"outline" | "filled" | "color">("color");
  const [colorCount, setColorCount] = useState(16);
  const [transparent, setTransparent] = useState(false);
  const [gradients, setGradients] = useState(true);
  const [centerline, setCenterline] = useState(false);
  const [ocrText, setOcrText] = useState(false);
  const [fontFamily, setFontFamily] = useState("");
  const [smoothing, setSmoothing] = useState(50);
  const [exporting, setExporting] = useState(false);
  const [cursor, setCursor] = useState<{ x: number; y: number }>({ x: 0, y: 0 });

  const width = canvas?.width ?? 400;
  const height = canvas?.height ?? 400;

  const canExport = shapes.length > 0;
  const exportSource = () => composeScene(shapes, width, height);

  function downloadSvg() {
    downloadBlob(new Blob([exportSource()], { type: "image/svg+xml" }), "vectorforge.svg");
  }

  async function downloadPng() {
    setExporting(true);
    setError(null);
    try {
      const blob = await svgToPng(exportSource(), width, height);
      downloadBlob(blob, "vectorforge.png");
    } catch (err) {
      setError(err instanceof Error ? err.message : "PNG export failed.");
    } finally {
      setExporting(false);
    }
  }

  // Wheel = zoom at the cursor (like every editor).
  useEffect(() => {
    const node = surface.current;
    if (!node) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const rect = node.getBoundingClientRect();
      const point = { x: event.clientX - rect.left, y: event.clientY - rect.top };
      zoomBy(event.deltaY < 0 ? 1.12 : 1 / 1.12, point);
    };
    node.addEventListener("wheel", onWheel, { passive: false });
    return () => node.removeEventListener("wheel", onWheel);
  }, [zoomBy]);

  const pointerDown = useCallback(
    (event: React.PointerEvent, shapeId?: string) => {
      const isPan = tool === "pan" || event.button === 1 || event.altKey;
      if (isPan) {
        drag.current = { kind: "pan", startX: event.clientX, startY: event.clientY };
        setTool("pan");
      } else if (shapeId && tool === "move") {
        const shape = shapes.find((s) => s.id === shapeId);
        if (shape?.locked) return;
        drag.current = { kind: "move", startX: event.clientX, startY: event.clientY, shapeId };
        select(shapeId);
      } else if (shapeId) {
        select(shapeId);
      }
      (event.target as Element).setPointerCapture?.(event.pointerId);
    },
    [tool, shapes, select, setTool],
  );

  const pointerMove = useCallback(
    (event: React.PointerEvent) => {
      const rect = surface.current?.getBoundingClientRect();
      if (rect) setCursor({ x: event.clientX - rect.left, y: event.clientY - rect.top });

      const state = drag.current;
      if (!state.kind) return;
      const dx = event.clientX - state.startX;
      const dy = event.clientY - state.startY;
      state.startX = event.clientX;
      state.startY = event.clientY;

      if (state.kind === "pan") {
        setViewport({ x: viewport.x + dx, y: viewport.y + dy });
      } else if (state.kind === "move" && state.shapeId) {
        moveShape(state.shapeId, dx / viewport.zoom, dy / viewport.zoom);
      }
    },
    [viewport, setViewport, moveShape],
  );

  const pointerUp = useCallback(() => {
    const wasPanning = drag.current.kind === "pan";
    drag.current = { kind: null, startX: 0, startY: 0 };
    if (wasPanning && tool === "pan") setTool("select");
  }, [tool, setTool]);

  async function onSvgChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    await handleSvgFile(file);
  }

  async function handleSvgFile(file: File) {
    try {
      const markup = sanitizeSvgMarkup(await file.text());
      const parsed = new DOMParser().parseFromString(markup, "image/svg+xml").documentElement;
      const viewBox = parsed.getAttribute("viewBox")?.split(/\s+/).map(Number);
      const w = Number(parsed.getAttribute("width")) || viewBox?.[2] || 512;
      const h = Number(parsed.getAttribute("height")) || viewBox?.[3] || 512;
      const layers: Shape[] = Array.from(parsed.children).map((child, index) => ({
        id: `svg-${index}`,
        name: child.getAttribute("id") || `${child.tagName.toLowerCase()} ${index + 1}`,
        method: child.tagName.toLowerCase(),
        points: 0,
        svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}">${new XMLSerializer().serializeToString(child)}</svg>`,
        visible: true,
        locked: false,
        dx: 0,
        dy: 0,
        color: "#111111",
      }));
      setShapes(layers, w, h);
      setStats(`Imported SVG · ${layers.length} layers`);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not import the SVG file.");
    }
  }

  async function onRasterChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    await handleRasterFile(file);
  }

  async function handleRasterFile(file: File) {
    if (!RASTER_TYPES.includes(file.type)) {
      setError("Supported raster formats: PNG, JPEG, WEBP.");
      return;
    }
    setReconstructing(true);
    setError(null);
    try {
      const dataUrl = await readAsDataUrl(file);
      setSourceImage(dataUrl);
      // Each mode only accepts its own option group (the API rejects the
      // other one with 422), so build the request for the selected mode.
      const result =
        renderMode === "color"
          ? await reconstructImage(dataUrl, {
              mode: "color",
              colors: colorCount,
              max_side: 2048,
              transparent_background: transparent,
              gradients,
              centerline,
              centerline_max_width: 0.04,
              smoothing: smoothing / 100,
              ocr_text: ocrText,
              font_family: fontFamily || undefined,
            })
          : await reconstructImage(dataUrl, {
              mode: "mono",
              invert,
              fill: renderMode === "filled",
              max_side: 2048,
              smoothing: smoothing / 100,
            });

      let layers: Shape[];
      if (renderMode === "color") {
        const background: Shape | null = result.background
          ? {
              id: "background",
              name: "Background",
              method: "background",
              points: 0,
              svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${result.width} ${result.height}">${result.background}</svg>`,
              visible: true,
              locked: true,
              dx: 0,
              dy: 0,
              color: "#000000",
            }
          : null;
        const colourLayers: Shape[] = (result.layers ?? []).map((layer, index) => {
          const defs = layer.defs ? `<defs>${layer.defs}</defs>` : "";
          const paint =
            layer.element ||
            `<path d="${layer.path_data}" fill="${layer.fill || layer.color}" fill-rule="evenodd"/>`;
          return {
            id: `color-${index}`,
            name: `${layer.color} · ${layer.shapes} shapes`,
            method: "colour",
            points: layer.rings,
            svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${result.width} ${result.height}">${defs}${paint}</svg>`,
            visible: true,
            locked: false,
            dx: 0,
            dy: 0,
            color: layer.color,
          };
        });
        layers = background ? [background, ...colourLayers] : colourLayers;
      } else if (renderMode === "filled") {
        layers = [
          {
            // The backend returns one compound path with even-odd holes;
            // keep it whole, otherwise the holes would be lost.
            id: "layer-filled",
            name: `filled artwork (${result.shapes.length} shapes)`,
            method: "compound",
            points: result.shapes.reduce((sum, s) => sum + s.points, 0),
            svg: result.svg,
            visible: true,
            locked: false,
            dx: 0,
            dy: 0,
            color: "#111111",
          },
        ];
      } else {
        layers = result.shapes.map((shape, index) => ({
          id: `layer-${index}`,
          name: `${shape.method} ${index + 1}`,
          method: shape.method,
          points: shape.points,
          svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${result.width} ${result.height}" fill="none" stroke="#111111" stroke-width="1.5">${shape.svg}</svg>`,
          visible: true,
          locked: false,
          dx: 0,
          dy: 0,
          color: "#111111",
        }));
      }

      setShapes(layers, result.width, result.height);
      const summary = Object.entries(result.summary)
        .filter(([key]) => key !== "total")
        .map(([key, value]) => `${key} ${value}`)
        .join(", ");
      setStats(`${result.contour_count} contours · ${result.width}×${result.height} · ${summary}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reconstruction failed.");
    } finally {
      setReconstructing(false);
    }
  }

  const fit = () => {
    const rect = surface.current?.getBoundingClientRect();
    if (!rect) return;
    const zoom = Math.min(rect.width / width, rect.height / height) * 0.9;
    setViewport({ zoom, x: (rect.width - width * zoom) / 2, y: (rect.height - height * zoom) / 2 });
  };

  const zoomPercent = Math.round(viewport.zoom * 100);
  const visible = shapes.filter((s) => s.visible);
  const bounds = new Map(shapes.map((shape) => [shape.id, boundsOfSvg(shape.svg)]));

  return (
    <main className="relative flex min-w-0 flex-1 flex-col bg-[#0b0e13]">
      <input ref={vectorInput} type="file" accept=".svg,image/svg+xml" className="hidden" onChange={onSvgChange} />
      <input
        ref={rasterInput}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        className="hidden"
        onChange={onRasterChange}
      />

      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-2 border-b border-[var(--vf-border)] bg-[var(--vf-panel)] px-3 py-1.5">
        <div className="flex items-center gap-0.5 rounded border border-[var(--vf-border)] p-0.5">
          {(["select", "move", "pan"] as const).map((name) => (
            <button
              key={name}
              onClick={() => setTool(name)}
              aria-pressed={tool === name}
              className={`rounded px-2 py-1 text-xs capitalize ${
                tool === name ? "bg-[var(--vf-accent)] text-white" : "text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
              }`}
              title={`${name} tool`}
            >
              {name}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-0.5 rounded border border-[var(--vf-border)] p-0.5">
          <button onClick={() => zoomBy(1 / 1.25)} className="rounded px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]" title="Zoom out" aria-label="Zoom out">
            −
          </button>
          <span className="w-12 text-center text-xs tabular-nums text-[var(--vf-muted)]">{zoomPercent}%</span>
          <button onClick={() => zoomBy(1.25)} className="rounded px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]" title="Zoom in" aria-label="Zoom in">
            +
          </button>
          <button onClick={fit} className="rounded px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]" title="Fit to view">
            Fit
          </button>
          <button onClick={resetView} className="rounded px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]" title="Reset zoom and pan" aria-label="Reset zoom and pan">
            1:1
          </button>
        </div>

        <div className="flex items-center gap-0.5 rounded border border-[var(--vf-border)] p-0.5">
          {(
            [
              ["outline", "outline"],
              ["filled", "filled"],
              ["color", "color"],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              onClick={() => setRenderMode(value)}
              aria-pressed={renderMode === value}
              className={`rounded px-2 py-1 text-xs capitalize ${
                renderMode === value
                  ? "bg-[var(--vf-accent)] text-white"
                  : "text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
              }`}
              title={
                value === "outline"
                  ? "Stroke every contour"
                  : value === "filled"
                    ? "Fill the contours with even-odd holes"
                    : "Quantize into colour layers and fill them"
              }
            >
              {label}
            </button>
          ))}
        </div>

        {renderMode === "color" && (
          <label
            className="flex items-center gap-1 rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)]"
            title="0 chooses the palette size from image complexity"
          >
            colours
            <input
              type="number"
              min={0}
              max={64}
              value={colorCount}
              onChange={(e) =>
                setColorCount(Math.min(64, Math.max(0, Number(e.target.value) || 0)))
              }
              className="w-12 rounded border border-[var(--vf-border)] bg-[var(--vf-bg)] px-1 py-0.5 text-center"
            />
            {colorCount === 0 && <span>auto</span>}
          </label>
        )}

        {renderMode === "color" && (
          <>
            <label className="flex items-center gap-1 rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)]" title="Cut the detected background out; PNG keeps real alpha">
              <input type="checkbox" checked={transparent} onChange={(e) => setTransparent(e.target.checked)} className="accent-[var(--vf-accent)]" />
              transparent
            </label>
            <label className="flex items-center gap-1 rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)]" title="Fit a real linear/radial gradient for the background">
              <input type="checkbox" checked={gradients} onChange={(e) => setGradients(e.target.checked)} className="accent-[var(--vf-accent)]" />
              gradients
            </label>
            <label className="flex items-center gap-1 rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)]" title="Trace thin strokes as stroked centerlines instead of fat filled ribbons">
              <input type="checkbox" checked={centerline} onChange={(e) => setCenterline(e.target.checked)} className="accent-[var(--vf-accent)]" />
              centerline
            </label>
            <label className="flex items-center gap-1 rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)]" title="Replace small ordinary text with the closest installed font instead of tracing it">
              <input type="checkbox" checked={ocrText} onChange={(e) => setOcrText(e.target.checked)} className="accent-[var(--vf-accent)]" />
              text → font
            </label>
            {ocrText && (
              <input
                value={fontFamily}
                onChange={(e) => setFontFamily(e.target.value)}
                placeholder="font family (auto)"
                title="Override the font matcher with an exact installed family name"
                className="w-32 rounded border border-[var(--vf-border)] bg-[var(--vf-bg)] px-2 py-1 text-xs"
              />
            )}
          </>
        )}

        <label
          className="flex items-center gap-1 rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)]"
          title="0 keeps every detail; 100 merges colours and smooths curves into fewer shapes"
        >
          smoothing
          <input
            type="range"
            min={0}
            max={100}
            step={5}
            value={smoothing}
            onChange={(e) => setSmoothing(Number(e.target.value))}
            className="w-20 accent-[var(--vf-accent)]"
          />
          <span className="w-6 text-center">{smoothing}</span>
        </label>

        <label className="flex items-center gap-1 rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)]">
          <input type="checkbox" checked={invert} onChange={(e) => setInvert(e.target.checked)} className="accent-[var(--vf-accent)]" />
          invert
        </label>

        <button
          onClick={() => rasterInput.current?.click()}
          disabled={reconstructing}
          className="rounded border border-[var(--vf-accent)] bg-[var(--vf-accent)]/20 px-2 py-1 text-xs text-[var(--vf-text)] disabled:opacity-40"
        >
          {reconstructing ? "Reconstructing…" : "Import image"}
        </button>
        <button
          onClick={() => vectorInput.current?.click()}
          className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
        >
          Import SVG
        </button>
        <button
          onClick={downloadSvg}
          disabled={!canExport}
          className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)] disabled:opacity-40"
          title="Download the current artwork as SVG"
        >
          Export SVG
        </button>
        <button
          onClick={downloadPng}
          disabled={!canExport || exporting}
          className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)] disabled:opacity-40"
          title="Download a 2x PNG with real transparency"
        >
          {exporting ? "PNG…" : "Export PNG"}
        </button>
        <button
          onClick={() => {
            clear();
          }}
          className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
        >
          Clear
        </button>

        {error && (
          <span className="rounded border border-red-500/40 bg-red-500/10 px-2 py-1 text-xs text-red-300">{error}</span>
        )}
        {stats && !error && (
          <span className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)]">{stats}</span>
        )}
      </div>

      {/* Viewport */}
      <div
        ref={surface}
        className="relative flex-1 overflow-hidden"
        style={{ cursor: tool === "pan" ? "grab" : tool === "move" ? "move" : "default" }}
        onPointerDown={(e) => pointerDown(e)}
        onPointerMove={pointerMove}
        onPointerUp={pointerUp}
        onPointerLeave={pointerUp}
        onDragOver={(e) => {
          if (e.dataTransfer.types.includes("Files")) e.preventDefault();
        }}
        onDrop={(e) => {
          e.preventDefault();
          const file = e.dataTransfer.files?.[0];
          if (!file) return;
          if (file.type === "image/svg+xml" || file.name.toLowerCase().endsWith(".svg")) void handleSvgFile(file);
          else void handleRasterFile(file);
        }}
      >
        <svg width="100%" height="100%" className="block select-none">
          <defs>
            <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">
              <path d="M 24 0 L 0 0 0 24" fill="none" stroke="#1b212b" strokeWidth="1" />
            </pattern>
          </defs>
          <rect width="100%" height="100%" fill="url(#grid)" />

          <g transform={`translate(${viewport.x} ${viewport.y}) scale(${viewport.zoom})`}>
            {/* Artwork sheet: dark strokes need a light background. */}
            <rect x={0} y={0} width={width} height={height} fill="#ffffff" />

            {visible.map((shape) => {
              const box = bounds.get(shape.id);
              const hit = box ?? { x: 0, y: 0, width, height };
              return (
                <g key={shape.id} transform={`translate(${shape.dx} ${shape.dy})`}>
                  <image
                    href={toDataUrl(shape.svg)}
                    x={0}
                    y={0}
                    width={width}
                    height={height}
                    style={{ pointerEvents: "none" }}
                  />
                  {/* Selection outline follows the layer geometry, not the canvas. */}
                  <rect
                    x={hit.x}
                    y={hit.y}
                    width={Math.max(hit.width, 2 / viewport.zoom)}
                    height={Math.max(hit.height, 2 / viewport.zoom)}
                    fill="transparent"
                    stroke={selectedId === shape.id ? "#5b8cff" : "transparent"}
                    strokeWidth={selectedId === shape.id ? 2 / viewport.zoom : 0}
                    style={{ pointerEvents: "all", cursor: tool === "move" ? "move" : "pointer" }}
                    onPointerDown={(e) => pointerDown(e, shape.id)}
                  />
                </g>
              );
            })}
          </g>
        </svg>

        {shapes.length === 0 && (
          <div className="pointer-events-none absolute inset-0 grid place-items-center p-4">
            <div className="rounded-lg border border-dashed border-[var(--vf-border)] bg-[var(--vf-panel)]/85 px-8 py-6 text-center text-sm text-[var(--vf-muted)]">
              <div className="mb-1 text-base text-[var(--vf-text)]">Drop an image or SVG anywhere on the canvas</div>
              <div>
                or use <strong>Import image</strong> in the toolbar - it traces the artwork into
                editable geometry you can refine.
              </div>
            </div>
          </div>
        )}
        <div className="pointer-events-none absolute bottom-2 left-2 rounded border border-[var(--vf-border)] bg-[var(--vf-panel)]/90 px-2 py-1 text-xs text-[var(--vf-muted)]">
          {width} × {height} · {Math.round(cursor.x)} , {Math.round(cursor.y)} · {visible.length}/{shapes.length} layers
        </div>
      </div>
    </main>
  );
}
