import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent } from "react";

import { useT } from "../i18n";
import { useSetting } from "../stores/settings";
import { showError, showToast } from "../stores/toast";
import { useWorkspace, type Shape } from "../stores/workspace";
import { boundsOfSvg, snap, type Bounds, type Snap } from "./bounds";
import { brush, ellipse, rectangle, text, type Point } from "./draw";
import { colorAt, svgUrl } from "./scene";
import { layerDocument } from "./svgImport";

/** How far from a thin line a click still counts, in screen pixels. */
const REACH = 4;
const MIN_DRAG = 2;

type Gesture =
  | { kind: "pan"; from: Point; x: number; y: number }
  | { kind: "move"; from: Point; id: string; dx: number; dy: number; box: Bounds | null; others: Bounds[]; step: string }
  | { kind: "draw"; tool: "rectangle" | "ellipse" | "brush" | "measure"; points: Point[] };

function moved(box: Bounds, dx: number, dy: number): Bounds {
  return { ...box, x: box.x + dx, y: box.y + dy };
}

/** Does the layer paint something near this point? */
function paints(image: HTMLImageElement | undefined, at: Point, zoom: number, w: number, h: number) {
  const context = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  if (!image?.complete || !context) return true;
  const size = REACH * 2 + 1;
  context.canvas.width = size;
  context.canvas.height = size;
  context.setTransform(zoom, 0, 0, zoom, REACH - at.x * zoom, REACH - at.y * zoom);
  context.drawImage(image, 0, 0, w, h);
  const { data } = context.getImageData(0, 0, size, size);
  for (let i = 3; i < data.length; i += 4) if (data[i] > 40) return true;
  return false;
}

export default function VectorCanvas() {
  const { t, number } = useT();
  const { artwork, source, showSource, selectedId, tool, pen, viewport, fitRequest } =
    useWorkspace();
  const { select, update, addShape, setPen, setViewport, zoomBy } = useWorkspace.getState();
  const tolerance = useSetting("geometry.snap_tolerance");
  const area = useRef<HTMLDivElement>(null);
  const images = useRef(new Map<string, HTMLImageElement>());
  const [gesture, setGesture] = useState<Gesture | null>(null);
  const [guides, setGuides] = useState<Snap | null>(null);
  const [draftText, setDraftText] = useState("");

  const width = artwork?.width ?? source?.width ?? 1;
  const height = artwork?.height ?? source?.height ?? 1;
  const picture = showSource || !artwork ? source : null;

  const fitNow = useCallback(() => {
    const box = area.current?.getBoundingClientRect();
    if (!box || box.width === 0) return;
    const margin = Math.min(48, box.width * 0.06);
    const zoom = Math.min((box.width - 2 * margin) / width, (box.height - 2 * margin) / height, 8);
    setViewport({
      zoom,
      x: (box.width - width * zoom) / 2,
      y: (box.height - height * zoom) / 2,
    });
  }, [width, height, setViewport]);

  useEffect(fitNow, [fitNow, fitRequest]);

  useEffect(() => {
    const node = area.current;
    if (!node) return;
    // React registers wheel listeners as passive, which cannot stop scrolling.
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const box = node.getBoundingClientRect();
      zoomBy(Math.exp(-Math.max(-100, Math.min(100, event.deltaY)) * 0.0022), {
        x: event.clientX - box.left,
        y: event.clientY - box.top,
      });
    };
    node.addEventListener("wheel", onWheel, { passive: false });
    let last = node.clientWidth;
    const observer =
      typeof ResizeObserver === "function"
        ? new ResizeObserver(() => {
            if (Math.abs(node.clientWidth - last) > 1) {
              last = node.clientWidth;
              fitNow();
            }
          })
        : null;
    observer?.observe(node);
    return () => {
      node.removeEventListener("wheel", onWheel);
      observer?.disconnect();
    };
  }, [zoomBy, fitNow]);

  function onScreen(event: PointerEvent): Point {
    const box = event.currentTarget.getBoundingClientRect();
    return { x: event.clientX - box.left, y: event.clientY - box.top };
  }

  function toCanvas(point: Point): Point {
    return { x: (point.x - viewport.x) / viewport.zoom, y: (point.y - viewport.y) / viewport.zoom };
  }

  function layerAt(point: Point): Shape | undefined {
    return [...(artwork?.shapes ?? [])].reverse().find((shape) => {
      if (!shape.visible || shape.locked) return false;
      const local = { x: point.x - shape.dx, y: point.y - shape.dy };
      return paints(images.current.get(shape.id), local, viewport.zoom, width, height);
    });
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    if (event.button === 2) return;
    const screen = onScreen(event);
    const point = toCanvas(screen);
    event.currentTarget.setPointerCapture?.(event.pointerId);
    if (tool === "pan" || event.button === 1 || picture) {
      setGesture({ kind: "pan", from: screen, x: viewport.x, y: viewport.y });
      return;
    }
    switch (tool) {
      case "zoom":
        zoomBy(event.altKey || event.shiftKey ? 1 / 1.5 : 1.5, screen);
        return;
      case "select": {
        const shape = layerAt(point);
        select(shape?.id ?? null);
        if (!shape || !artwork) return;
        const others = artwork.shapes
          .filter((other) => other.visible && other.id !== shape.id)
          .map((other) => {
            const box = boundsOfSvg(other.svg);
            return box && moved(box, other.dx, other.dy);
          })
          .filter((box) => box !== null);
        setGesture({
          kind: "move",
          from: point,
          id: shape.id,
          dx: shape.dx,
          dy: shape.dy,
          box: boundsOfSvg(shape.svg),
          others: [{ x: 0, y: 0, width, height }, ...others],
          step: `move-${event.timeStamp}`,
        });
        return;
      }
      case "text":
        if (!draftText.trim()) {
          showToast(t("text.write_first"));
          document.getElementById("draft-text")?.focus();
          return;
        }
        addShape({
          name: draftText.trim(),
          method: "drawing",
          points: 0,
          svg: layerDocument(text(point, draftText.trim(), pen), width, height),
          color: pen.color,
        });
        return;
      case "eyedropper":
        if (!artwork) return;
        colorAt(artwork, point.x, point.y)
          .then((color) => {
            if (color) setPen({ color });
            showToast(color ? t("eyedropper.picked", { color }) : t("eyedropper.empty"));
          })
          .catch(showError);
        return;
      default:
        setGesture({ kind: "draw", tool, points: [point] });
    }
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    if (!gesture) return;
    const screen = onScreen(event);
    if (gesture.kind === "pan") {
      setViewport({
        x: gesture.x + screen.x - gesture.from.x,
        y: gesture.y + screen.y - gesture.from.y,
      });
      return;
    }
    const point = toCanvas(screen);
    if (gesture.kind === "draw") {
      const points =
        gesture.tool === "brush" ? [...gesture.points, point] : [gesture.points[0], point];
      setGesture({ ...gesture, points });
      return;
    }
    let dx = gesture.dx + point.x - gesture.from.x;
    let dy = gesture.dy + point.y - gesture.from.y;
    const far = Math.hypot(point.x - gesture.from.x, point.y - gesture.from.y) * viewport.zoom;
    if (far < MIN_DRAG) return;
    if (gesture.box && !event.altKey) {
      const found = snap(moved(gesture.box, dx, dy), gesture.others, tolerance / viewport.zoom);
      dx += found.dx;
      dy += found.dy;
      setGuides(found);
    }
    update(gesture.id, { dx: Math.round(dx * 100) / 100, dy: Math.round(dy * 100) / 100 }, gesture.step);
  }

  function onPointerUp() {
    setGuides(null);
    setGesture(null);
    if (gesture?.kind !== "draw" || gesture.tool === "measure") return;
    const [first] = gesture.points;
    const last = gesture.points[gesture.points.length - 1];
    if (gesture.tool === "brush") {
      add("brush", brush(gesture.points, pen));
    } else if (Math.abs(last.x - first.x) > 1 && Math.abs(last.y - first.y) > 1) {
      add(gesture.tool, (gesture.tool === "rectangle" ? rectangle : ellipse)(first, last, pen));
    }
  }

  function add(kind: "rectangle" | "ellipse" | "brush", markup: string) {
    addShape({
      name: t(`tool.${kind}`),
      method: "drawing",
      points: 0,
      svg: layerDocument(markup, width, height),
      color: pen.color,
    });
  }

  const selected = artwork?.shapes.find((shape) => shape.id === selectedId);
  const selection = useMemo(() => {
    const box = selected && boundsOfSvg(selected.svg);
    return box ? moved(box, selected.dx, selected.dy) : null;
  }, [selected]);

  const place = (x: number, y: number) => ({
    x: x * viewport.zoom + viewport.x,
    y: y * viewport.zoom + viewport.y,
  });
  const size = { width: width * viewport.zoom, height: height * viewport.zoom };
  const drawing = gesture?.kind === "draw" ? gesture : null;
  const end = drawing?.points[drawing.points.length - 1];

  return (
    <div className="canvas">
      {!picture && ["rectangle", "ellipse", "brush", "text", "eyedropper"].includes(tool) && (
        <div className="tool-options" role="group" aria-label={t("pen.title")}>
          <label>
            {t("pen.color")}
            <input
              type="color"
              value={pen.color}
              onChange={(event) => setPen({ color: event.target.value })}
            />
          </label>
          {tool === "brush" && (
            <label>
              {t("pen.width")}
              <input
                type="number"
                className="input input-short"
                min={1}
                max={200}
                value={pen.width}
                onChange={(event) =>
                  setPen({ width: Math.min(200, Math.max(1, Number(event.target.value) || 1)) })
                }
              />
            </label>
          )}
          {tool === "text" && (
            <>
              <label>
                {t("pen.text")}
                <input
                  id="draft-text"
                  className="input"
                  maxLength={200}
                  value={draftText}
                  onChange={(event) => setDraftText(event.target.value)}
                />
              </label>
              <label>
                {t("pen.font_size")}
                <input
                  type="number"
                  className="input input-short"
                  min={4}
                  max={1000}
                  value={pen.fontSize}
                  onChange={(event) =>
                    setPen({
                      fontSize: Math.min(1000, Math.max(4, Number(event.target.value) || 4)),
                    })
                  }
                />
              </label>
            </>
          )}
        </div>
      )}
      <div
        ref={area}
        id="canvas"
        className="canvas-area"
        data-tool={picture ? "pan" : tool}
        data-active={gesture ? "true" : undefined}
        tabIndex={0}
        role="application"
        aria-label={picture ? t("canvas.source") : t("canvas.label")}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        <div className="sheet" style={{ ...size, left: viewport.x, top: viewport.y }}>
          {picture ? (
            <img src={picture.image} alt={t("canvas.source")} draggable={false} style={size} />
          ) : (
            artwork?.shapes.map(
              (shape) =>
                shape.visible && (
                  <img
                    key={shape.id}
                    ref={(node) => {
                      if (node) images.current.set(shape.id, node);
                      else images.current.delete(shape.id);
                    }}
                    src={svgUrl(shape.svg)}
                    alt=""
                    draggable={false}
                    style={{
                      ...size,
                      left: shape.dx * viewport.zoom,
                      top: shape.dy * viewport.zoom,
                    }}
                  />
                ),
            )
          )}
          {drawing && drawing.tool !== "measure" && end && (
            <img
              alt=""
              style={size}
              src={svgUrl(
                layerDocument(
                  drawing.tool === "brush"
                    ? brush(drawing.points, pen)
                    : (drawing.tool === "rectangle" ? rectangle : ellipse)(drawing.points[0], end, pen),
                  width,
                  height,
                ),
              )}
            />
          )}
        </div>
        <svg className="overlay" aria-hidden="true">
          {selection && !picture && (
            <rect
              className="selection"
              {...place(selection.x, selection.y)}
              width={selection.width * viewport.zoom}
              height={selection.height * viewport.zoom}
            />
          )}
          {guides?.x != null && (
            <line className="guide" x1={place(guides.x, 0).x} x2={place(guides.x, 0).x} y1="0" y2="100%" />
          )}
          {guides?.y != null && (
            <line className="guide" y1={place(0, guides.y).y} y2={place(0, guides.y).y} x1="0" x2="100%" />
          )}
          {drawing?.tool === "measure" && end && (
            <line
              className="ruler"
              x1={place(drawing.points[0].x, 0).x}
              y1={place(0, drawing.points[0].y).y}
              x2={place(end.x, 0).x}
              y2={place(0, end.y).y}
            />
          )}
        </svg>
        {drawing?.tool === "measure" && end && (
          <output
            className="ruler-label"
            style={{ left: place(end.x, 0).x + 12, top: place(0, end.y).y + 12 }}
          >
            {t("measure.result", {
              length: number(Math.hypot(end.x - drawing.points[0].x, end.y - drawing.points[0].y)),
              width: number(Math.abs(end.x - drawing.points[0].x)),
              height: number(Math.abs(end.y - drawing.points[0].y)),
            })}
          </output>
        )}
      </div>
    </div>
  );
}
