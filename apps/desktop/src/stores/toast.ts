import { create } from "zustand";

import { describe } from "../services/errors";

export interface Toast {
  id: number;
  tone: "info" | "error";
  message: string;
  detail?: string;
  action?: { label: string; run: () => void };
}

interface ToastState {
  toast: Toast | null;
  show: (toast: Omit<Toast, "id">) => void;
  dismiss: () => void;
}

export const useToast = create<ToastState>((set, get) => ({
  toast: null,
  show: (toast) => set({ toast: { ...toast, id: (get().toast?.id ?? 0) + 1 } }),
  dismiss: () => set({ toast: null }),
}));

export function showToast(message: string, action?: Toast["action"]): void {
  useToast.getState().show({ tone: "info", message, action });
}

export function showError(error: unknown): void {
  useToast.getState().show({ tone: "error", ...describe(error) });
}
