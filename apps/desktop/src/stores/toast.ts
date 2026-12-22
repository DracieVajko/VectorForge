import { create } from "zustand";

interface ToastState {
  message: string | null;
  nonce: number;
  show: (message: string) => void;
  clear: () => void;
}

export const useToast = create<ToastState>((set) => ({
  message: null,
  nonce: 0,
  show: (message) => set((state) => ({ message, nonce: state.nonce + 1 })),
  clear: () => set({ message: null }),
}));

/** Show a short transient status message (tool, layer, job actions). */
export function showToast(message: string): void {
  useToast.getState().show(message);
}
