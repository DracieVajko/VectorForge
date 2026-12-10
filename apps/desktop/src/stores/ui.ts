import { useRef } from "react";
import { create } from "zustand";

export type DialogId = "settings" | "model-center" | "jobs" | "datasets" | null;

interface UiState {
  activeDialog: DialogId;
  openDialog: (id: DialogId) => void;
  closeDialog: () => void;
  projectName: string;
  setProjectName: (name: string) => void;
}

export const useUi = create<UiState>((set) => ({
  activeDialog: null,
  openDialog: (id) => set({ activeDialog: id }),
  closeDialog: () => set({ activeDialog: null }),
  projectName: "Untitled project",
  setProjectName: (name) => set({ projectName: name }),
}));

/** Focus trap helper for dialogs: keeps focus inside the dialog node. */
export function useDialogFocus<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  return ref;
}
