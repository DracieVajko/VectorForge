import { create } from "zustand";

export type WorkflowMode = "autopilot" | "guided" | "interactive" | "expert";
export type Tool =
  | "select"
  | "node"
  | "pen"
  | "brush"
  | "lasso"
  | "shape"
  | "text"
  | "eyedropper"
  | "zoom"
  | "measure"
  | "move"
  | "pan";

/** One drawable layer. `svg` is a full-canvas SVG document for that shape. */
export interface Shape {
  id: string;
  name: string;
  method: string;
  points: number;
  svg: string;
  visible: boolean;
  locked: boolean;
  dx: number;
  dy: number;
  color: string;
}

export interface Viewport {
  zoom: number;
  x: number;
  y: number;
}

interface WorkspaceState {
  shapes: Shape[];
  selectedId: string | null;
  mode: WorkflowMode;
  tool: Tool;
  viewport: Viewport;
  canvas: { width: number; height: number } | null;
  sourceImage: string | null;
  reconstructing: boolean;
  stats: string | null;

  select: (id: string | null) => void;
  setMode: (mode: WorkflowMode) => void;
  setTool: (tool: Tool) => void;
  setShapes: (shapes: Shape[], width: number, height: number) => void;
  setSourceImage: (dataUrl: string | null) => void;
  setReconstructing: (value: boolean) => void;
  setStats: (stats: string | null) => void;
  toggleVisibility: (id: string) => void;
  toggleLock: (id: string) => void;
  moveShape: (id: string, dx: number, dy: number) => void;
  setColor: (id: string, color: string) => void;
  setViewport: (viewport: Partial<Viewport>) => void;
  zoomBy: (factor: number, center?: { x: number; y: number }) => void;
  resetView: () => void;
  clear: () => void;
}

const MIN_ZOOM = 0.1;
const MAX_ZOOM = 32;

function demoShapes(): Shape[] {
  const wrap = (body: string) =>
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400"><g fill="none" stroke="#8b93a1" stroke-width="2">${body}</g></svg>`;
  return [
    {
      id: "demo-circle",
      name: "Outer circle",
      method: "circle",
      points: 4,
      svg: wrap('<circle cx="200" cy="180" r="110" />'),
      visible: true,
      locked: false,
      dx: 0,
      dy: 0,
      color: "#8b93a1",
    },
    {
      id: "demo-triangle",
      name: "Inner triangle",
      method: "polygon",
      points: 3,
      svg: wrap('<polygon points="200,90 265,232 135,232" />'),
      visible: true,
      locked: false,
      dx: 0,
      dy: 0,
      color: "#8b93a1",
    },
    {
      id: "demo-wordmark",
      name: "Wordmark",
      method: "text",
      points: 0,
      svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400"><text x="200" y="330" text-anchor="middle" fill="#8b93a1" font-size="22" font-family="system-ui, sans-serif">WORDMARK</text></svg>`,
      visible: true,
      locked: true,
      dx: 0,
      dy: 0,
      color: "#8b93a1",
    },
  ];
}

export const useWorkspace = create<WorkspaceState>((set, get) => ({
  shapes: demoShapes(),
  selectedId: "demo-circle",
  mode: "guided",
  tool: "select",
  viewport: { zoom: 1, x: 0, y: 0 },
  canvas: { width: 400, height: 400 },
  sourceImage: null,
  reconstructing: false,
  stats: null,

  select: (id) => set({ selectedId: id }),
  setMode: (mode) => set({ mode }),
  setTool: (tool) => set({ tool }),
  setShapes: (shapes, width, height) =>
    set({
      shapes,
      canvas: { width, height },
      selectedId: shapes.find((shape) => !shape.locked)?.id ?? shapes[0]?.id ?? null,
      viewport: { zoom: 1, x: 0, y: 0 },
    }),
  setSourceImage: (dataUrl) => set({ sourceImage: dataUrl }),
  setReconstructing: (value) => set({ reconstructing: value }),
  setStats: (stats) => set({ stats }),

  toggleVisibility: (id) =>
    set((state) => ({
      shapes: state.shapes.map((s) => (s.id === id ? { ...s, visible: !s.visible } : s)),
    })),

  toggleLock: (id) =>
    set((state) => ({
      shapes: state.shapes.map((s) => (s.id === id ? { ...s, locked: !s.locked } : s)),
    })),

  moveShape: (id, dx, dy) =>
    set((state) => ({
      shapes: state.shapes.map((s) =>
        s.id === id && !s.locked ? { ...s, dx: s.dx + dx, dy: s.dy + dy } : s,
      ),
    })),

  setColor: (id, color) =>
    set((state) => ({
      shapes: state.shapes.map((s) =>
        s.id === id
          ? {
              ...s,
              color,
              // Re-tint both filled and stroked layers; colour traces are
              // filled, demo shapes are stroked. A gradient fill becomes the
              // chosen solid colour.
              svg: s.svg
                .replace(/fill="(?!none)[^"]*"/g, `fill="${color}"`)
                .replace(/stroke="(?!none)[^"]*"/g, `stroke="${color}"`),
            }
          : s,
      ),
    })),

  setViewport: (viewport) =>
    set((state) => ({ viewport: { ...state.viewport, ...viewport } })),

  zoomBy: (factor, center) => {
    const { viewport, canvas } = get();
    const zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, viewport.zoom * factor));
    if (zoom === viewport.zoom) return;
    const cx = center?.x ?? (canvas ? canvas.width / 2 : 0);
    const cy = center?.y ?? (canvas ? canvas.height / 2 : 0);
    // Keep the point under the cursor fixed while zooming.
    const ratio = zoom / viewport.zoom;
    set({
      viewport: {
        zoom,
        x: cx - (cx - viewport.x) * ratio,
        y: cy - (cy - viewport.y) * ratio,
      },
    });
  },

  resetView: () => {
    const { canvas } = get();
    set({ viewport: { zoom: 1, x: 0, y: 0 }, canvas });
  },

  clear: () =>
    set({
      shapes: demoShapes(),
      selectedId: "demo-circle",
      canvas: { width: 400, height: 400 },
      sourceImage: null,
      stats: null,
      viewport: { zoom: 1, x: 0, y: 0 },
    }),
}));
