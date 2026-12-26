import { create } from "zustand";

import type { UpdateInfo } from "../services/desktop";
import type { EngineStatus } from "../services/api";
import type { SettingsSection } from "../settings/schema";

export type DialogId =
  | "settings"
  | "projects"
  | "export"
  | "batch"
  | "datasets"
  | "computer";

export interface Question {
  title: string;
  text: string;
  /** Label of the button that does it. */
  action: string;
  danger?: boolean;
  /** Optional second way, for example "Do not save". */
  other?: string;
}

export type Answer = "action" | "other" | "cancel";

interface UiState {
  dialog: DialogId | null;
  settingsSection: SettingsSection;
  engine: EngineStatus;
  update: UpdateInfo | null;
  question: (Question & { answer: (answer: Answer) => void }) | null;
  open: (dialog: DialogId) => void;
  openSettings: (section: SettingsSection) => void;
  close: () => void;
  setEngine: (engine: EngineStatus) => void;
  setUpdate: (update: UpdateInfo | null) => void;
}

export const useUi = create<UiState>((set) => ({
  dialog: null,
  settingsSection: "general",
  engine: "starting",
  update: null,
  question: null,
  open: (dialog) => set({ dialog }),
  openSettings: (settingsSection) => set({ dialog: "settings", settingsSection }),
  close: () => set({ dialog: null }),
  setEngine: (engine) => set({ engine }),
  setUpdate: (update) => set({ update }),
}));

/** Ask in the app's own dialog; the system one cannot be translated or styled. */
export function ask(question: Question): Promise<Answer> {
  return new Promise((resolve) => {
    useUi.getState().question?.answer("cancel");
    useUi.setState({
      question: {
        ...question,
        answer: (answer) => {
          useUi.setState({ question: null });
          resolve(answer);
        },
      },
    });
  });
}
