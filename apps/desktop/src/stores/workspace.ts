/** The artwork on the canvas, with undo. */
import { create } from "zustand";

export type Tool =
  | "select"
  | "pan"
  | "zoom"
  | "rectangle"
  | "ellipse"
  | "brush"
  | "text"
  | "eyedropper"
  | "measure";

/** One layer. `svg` is a whole SVG document the size of the canvas. */
export interface Shape {
  id: string;
  name: string;
  /** How it was made: circle, path, color, drawing… */
  method: string;
  points: number;
  svg: string;
  visible: boolean;
  locked: boolean;
  dx: number;
  dy: number;
  color: string;
}

/** What the user knows about a layer; saved with the project. */
export interface LayerNote {
  layer_id: string;
  kind: string;
  text: string;
  updated_at: string;
}

export interface Artwork {
  width: number;
  height: number;
  shapes: Shape[];
  notes: LayerNote[];
}

export interface Source {
  /** data: URL of the opened picture. */
  image: string;
  width: number;
  height: number;
}

export interface Viewport {
  zoom: number;
  x: number;
  y: number;
}

const MIN_ZOOM = 0.05;
const MAX_ZOOM = 64;
const MAX_UNDO = 100;

export const DRAWING = "drawing";

interface WorkspaceState {
  artwork: Artwork | null;
  source: Source | null;
  /** Shows the opened picture instead of the artwork. */
  showSource: boolean;
  selectedId: string | null;
  tool: Tool;
  /** Colour, line width and text size of new drawings. */
  pen: { color: string; width: number; fontSize: number };
  viewport: Viewport;
  /** Grows with every request to fit the artwork into view. */
  fitRequest: number;
  past: Artwork[];
  future: Artwork[];
  /** Grows with every change; the project store compares it with the saved one. */
  version: number;

  load: (artwork: Artwork | null, source: Source | null) => void;
  setArtwork: (artwork: Artwork) => void;
  setShowSource: (show: boolean) => void;
  select: (id: string | null) => void;
  setTool: (tool: Tool) => void;
  setPen: (pen: Partial<WorkspaceState["pen"]>) => void;
  addShape: (shape: Omit<Shape, "id" | "visible" | "locked" | "dx" | "dy">) => void;
  /** Change one layer. The same `step` as before joins the last undo step. */
  update: (id: string, change: Partial<Shape>, step?: string) => void;
  remove: (id: string) => void;
  /** Move a layer up (+1) or down (-1) in the drawing order. */
  reorder: (id: string, by: 1 | -1) => void;
  setNote: (note: LayerNote) => void;
  undo: () => void;
  redo: () => void;
  setViewport: (viewport: Partial<Viewport>) => void;
  zoomBy: (factor: number, center: { x: number; y: number }) => void;
  fit: () => void;
}

/** Repaint every filled or stroked part; a gradient becomes the plain colour. */
export function recolor(svg: string, color: string): string {
  return svg
    .replace(/\bfill="(?!none)[^"]*"/g, `fill="${color}"`)
    .replace(/\bstroke="(?!none)[^"]*"/g, `stroke="${color}"`);
}

export const useWorkspace = create<WorkspaceState>((set, get) => {
  let lastStep: string | undefined;
  let counter = 0;

  function commit(change: (artwork: Artwork) => Artwork, step?: string): void {
    const { artwork, past, version } = get();
    if (!artwork) return;
    const next = change(artwork);
    if (next === artwork) return;
    const joins = step !== undefined && step === lastStep;
    lastStep = step;
    set({
      artwork: next,
      past: joins ? past : [...past, artwork].slice(-MAX_UNDO),
      future: [],
      version: version + 1,
    });
  }

  /** Keep the selection only while its layer exists. */
  const existing = (artwork: Artwork, id: string | null) =>
    artwork.shapes.some((shape) => shape.id === id) ? id : null;

  return {
    artwork: null,
    source: null,
    showSource: false,
    selectedId: null,
    tool: "select",
    pen: { color: "#1a1e1a", width: 4, fontSize: 32 },
    viewport: { zoom: 1, x: 0, y: 0 },
    fitRequest: 0,
    past: [],
    future: [],
    version: 0,

    load: (artwork, source) => {
      lastStep = undefined;
      set((state) => ({
        artwork,
        source,
        showSource: !artwork && source !== null,
        selectedId: null,
        tool: "select",
        past: [],
        future: [],
        version: state.version + 1,
        fitRequest: state.fitRequest + 1,
      }));
    },
    setArtwork: (artwork) => {
      if (get().artwork) commit(() => artwork);
      else set((state) => ({ artwork, version: state.version + 1 }));
      set((state) => ({
        selectedId: existing(artwork, state.selectedId),
        showSource: false,
        fitRequest: state.fitRequest + 1,
      }));
    },
    setShowSource: (showSource) => set({ showSource }),
    select: (selectedId) => set({ selectedId }),
    setTool: (tool) => set({ tool }),
    setPen: (pen) => set((state) => ({ pen: { ...state.pen, ...pen } })),
    addShape: (shape) => {
      counter += 1;
      const id = `${DRAWING}-${Date.now().toString(36)}-${counter}`;
      commit((artwork) => ({
        ...artwork,
        shapes: [
          ...artwork.shapes,
          { ...shape, id, visible: true, locked: false, dx: 0, dy: 0 },
        ],
      }));
      set({ selectedId: id });
    },
    update: (id, change, step) =>
      commit(
        (artwork) => ({
          ...artwork,
          shapes: artwork.shapes.map((shape) =>
            shape.id === id ? { ...shape, ...change } : shape,
          ),
        }),
        step && `${step}:${id}`,
      ),
    remove: (id) => {
      commit((artwork) => ({
        ...artwork,
        shapes: artwork.shapes.filter((shape) => shape.id !== id),
        notes: artwork.notes.filter((note) => note.layer_id !== id),
      }));
      set((state) => ({ selectedId: state.selectedId === id ? null : state.selectedId }));
    },
    reorder: (id, by) =>
      commit((artwork) => {
        const from = artwork.shapes.findIndex((shape) => shape.id === id);
        const to = from + by;
        if (from < 0 || to < 0 || to >= artwork.shapes.length) return artwork;
        const shapes = [...artwork.shapes];
        [shapes[from], shapes[to]] = [shapes[to], shapes[from]];
        return { ...artwork, shapes };
      }),
    setNote: (note) =>
      commit((artwork) => ({
        ...artwork,
        notes: [...artwork.notes.filter((other) => other.layer_id !== note.layer_id), note],
      })),
    undo: () => {
      const { past, future, artwork, version, selectedId } = get();
      const previous = past.at(-1);
      if (!previous || !artwork) return;
      lastStep = undefined;
      set({
        artwork: previous,
        past: past.slice(0, -1),
        future: [artwork, ...future],
        version: version + 1,
        selectedId: existing(previous, selectedId),
      });
    },
    redo: () => {
      const { past, future, artwork, version, selectedId } = get();
      const [next, ...rest] = future;
      if (!next || !artwork) return;
      lastStep = undefined;
      set({
        artwork: next,
        past: [...past, artwork],
        future: rest,
        version: version + 1,
        selectedId: existing(next, selectedId),
      });
    },
    setViewport: (viewport) => set((state) => ({ viewport: { ...state.viewport, ...viewport } })),
    zoomBy: (factor, center) =>
      set(({ viewport }) => {
        const zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, viewport.zoom * factor));
        // The point under the pointer stays where it is.
        const ratio = zoom / viewport.zoom;
        return {
          viewport: {
            zoom,
            x: center.x - (center.x - viewport.x) * ratio,
            y: center.y - (center.y - viewport.y) * ratio,
          },
        };
      }),
    fit: () => set((state) => ({ fitRequest: state.fitRequest + 1 })),
  };
});
