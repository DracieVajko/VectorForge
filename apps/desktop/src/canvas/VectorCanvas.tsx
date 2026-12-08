import { useCallback, useEffect, useRef, useState } from "react";
import { reconstructImage } from "../services/api";
import { useWorkspace, type Shape } from "../stores/workspace";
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
  const [colorCount, setColorCount] = useState(12);
  const [cursor, setCursor] = useState<{ x: number; y: number }>({ x: 0, y: 0 });

  const width = canvas?.width ?? 400;
  const height = canvas?.height ?? 400;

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
    if (!RASTER_TYPES.includes(file.type)) {
      setError("Supported raster formats: PNG, JPEG, WEBP.");
      return;
    }
    setReconstructing(true);
    setError(null);
    try {
      const dataUrl = await readAsDataUrl(file);
      setSourceImage(dataUrl);
      const result = await reconstructImage(dataUrl, {
        invert,
        fill: renderMode === "filled",
        mode: renderMode === "color" ? "color" : "mono",
        colors: colorCount,
        max_side: 768,
      });

      let layers: Shape[];
      if (renderMode === "color") {
        layers = (result.layers ?? []).map((layer, index) => ({
          id: `color-${index}`,
          name: `${layer.color} · ${layer.shapes} shapes`,
          method: "colour",
          points: layer.rings,
          svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${result.width} ${result.height}"><path d="${layer.path_data}" fill="${layer.color}" fill-rule="evenodd"/></svg>`,
          visible: true,
          locked: false,
          dx: 0,
          dy: 0,
          color: layer.color,
        }));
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
          <button onClick={() => zoomBy(1 / 1.25)} className="rounded px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]" title="Zoom out">
            −
          </button>
          <span className="w-12 text-center text-xs tabular-nums text-[var(--vf-muted)]">{zoomPercent}%</span>
          <button onClick={() => zoomBy(1.25)} className="rounded px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]" title="Zoom in">
            +
          </button>
          <button onClick={fit} className="rounded px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]" title="Fit to view">
            Fit
          </button>
          <button onClick={resetView} className="rounded px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]" title="Reset zoom and pan">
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
          <label className="flex items-center gap-1 rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)]">
            colours
            <input
              type="number"
              min={2}
              max={64}
              value={colorCount}
              onChange={(e) => setColorCount(Math.min(64, Math.max(2, Number(e.target.value) || 12)))}
              className="w-12 rounded border border-[var(--vf-border)] bg-[var(--vf-bg)] px-1 py-0.5 text-center"
            />
          </label>
        )}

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
          onClick={clear}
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

            {visible.map((shape) => (
              <g key={shape.id} transform={`translate(${shape.dx} ${shape.dy})`}>
                <image
                  href={toDataUrl(shape.svg)}
                  x={0}
                  y={0}
                  width={width}
                  height={height}
                  style={{ pointerEvents: "none" }}
                />
                {/* Selection outline: clickable hit area. */}
                <rect
                  x={0}
                  y={0}
                  width={width}
                  height={height}
                  fill="transparent"
                  stroke={selectedId === shape.id ? "#5b8cff" : "transparent"}
                  strokeWidth={selectedId === shape.id ? 2 / viewport.zoom : 0}
                  style={{ pointerEvents: "all", cursor: tool === "move" ? "move" : "pointer" }}
                  onPointerDown={(e) => pointerDown(e, shape.id)}
                />
              </g>
            ))}
          </g>
        </svg>

        <div className="pointer-events-none absolute bottom-2 left-2 rounded border border-[var(--vf-border)] bg-[var(--vf-panel)]/90 px-2 py-1 text-xs text-[var(--vf-muted)]">
          {width} × {height} · {Math.round(cursor.x)} , {Math.round(cursor.y)} · {visible.length}/{shapes.length} layers
        </div>
      </div>
    </main>
  );
}
