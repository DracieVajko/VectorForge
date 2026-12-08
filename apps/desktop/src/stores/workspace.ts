import { create } from "zustand";

export type ObjectType = "circle" | "ellipse" | "triangle" | "text" | "group";

export interface VectorObject {
  id: string;
  name: string;
  type: ObjectType;
  confidence: number;
  locked: boolean;
  visible: boolean;
}

export type WorkflowMode = "autopilot" | "guided" | "interactive" | "expert";

interface WorkspaceState {
  objects: VectorObject[];
  selectedId: string | null;
  mode: WorkflowMode;
  importedSvg: string | null;
  sourceImage: string | null;
  reconstructing: boolean;
  select: (id: string | null) => void;
  setMode: (mode: WorkflowMode) => void;
  toggleLock: (id: string) => void;
  toggleVisibility: (id: string) => void;
  setImportedSvg: (svg: string | null) => void;
  setSourceImage: (dataUrl: string | null) => void;
  setReconstructing: (value: boolean) => void;
}

/**
 * Placeholder document state. Real objects will come from the VFD project
 * loaded through the Python sidecar.
 */
const initialObjects: VectorObject[] = [
  { id: "obj-1", name: "Outer circle", type: "circle", confidence: 0.96, locked: false, visible: true },
  { id: "obj-2", name: "Inner triangle", type: "triangle", confidence: 0.91, locked: false, visible: true },
  { id: "obj-3", name: "Wordmark", type: "text", confidence: 0.98, locked: true, visible: true },
  { id: "obj-4", name: "Decorative line", type: "group", confidence: 0.72, locked: false, visible: false },
];

export const useWorkspace = create<WorkspaceState>((set) => ({
  objects: initialObjects,
  selectedId: "obj-1",
  mode: "guided",
  importedSvg: null,
  sourceImage: null,
  reconstructing: false,
  select: (id) => set({ selectedId: id }),
  setMode: (mode) => set({ mode }),
  setImportedSvg: (svg) => set({ importedSvg: svg }),
  setSourceImage: (dataUrl) => set({ sourceImage: dataUrl }),
  setReconstructing: (value) => set({ reconstructing: value }),
  toggleLock: (id) =>
    set((state) => ({
      objects: state.objects.map((o) => (o.id === id ? { ...o, locked: !o.locked } : o)),
    })),
  toggleVisibility: (id) =>
    set((state) => ({
      objects: state.objects.map((o) => (o.id === id ? { ...o, visible: !o.visible } : o)),
    })),
}));
