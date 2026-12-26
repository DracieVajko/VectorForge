/**
 * Settings of the user.
 *
 * The engine keeps them in `settings.json` in the data folder, so they survive
 * an update of the app and a cleared web view. The copy in localStorage only
 * makes the first paint right; the newer of the two wins.
 */
import { create } from "zustand";

import { loadSettings, saveSettings } from "../services/api";
import {
  DEFAULTS,
  toEngine,
  validValue,
  validValues,
  withEngine,
  type EngineValues,
  type SettingId,
  type SettingsValues,
} from "../settings/schema";

const STORAGE_KEY = "vectorforge.settings.v2";
const OLD_KEY = "vectorforge.settings.v1";
const SAVE_DELAY_MS = 250;

interface SettingsState {
  values: SettingsValues;
  /** Time of the last change by the user; 0 = never changed. */
  revision: number;
  /** False while a change has not reached the engine. */
  stored: boolean;
  set: <K extends SettingId>(id: K, value: SettingsValues[K]) => void;
  resetAll: () => void;
  /** Agree with the engine; called whenever it becomes ready. */
  sync: () => Promise<void>;
}

/** Version 0.1.0 saved settings that had no effect. Keep what still exists. */
function fromVersion1(): Partial<SettingsValues> {
  const raw = localStorage.getItem(OLD_KEY);
  if (!raw) return {};
  const values = (JSON.parse(raw) as { values?: Record<string, unknown> }).values ?? {};
  const found: Record<string, unknown> = {};
  // "dark" and "English" were the defaults, so they say nothing about a wish.
  if (values["general.theme"] === "light") found["general.theme"] = "light";
  if (values["general.language"] === "Slovenčina") found["general.language"] = "sk";
  if (values["general.autosave"] === false) found["general.autosave"] = false;
  if (values["automation.approval_export"] === false) found["export.ask"] = false;
  return found as Partial<SettingsValues>;
}

function readLocal(): { values: SettingsValues; revision: number } {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { values: validValues(fromVersion1()), revision: 0 };
    const data = JSON.parse(raw) as { values?: unknown; revision?: unknown };
    const revision = typeof data.revision === "number" && data.revision > 0 ? data.revision : 0;
    return { values: validValues(data.values), revision };
  } catch {
    return { values: { ...DEFAULTS }, revision: 0 };
  }
}

function writeLocal(values: SettingsValues, revision: number): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ values, revision }));
  } catch {
    // A full or blocked storage must not stop the app; the engine has a copy.
  }
}

let timer: ReturnType<typeof setTimeout> | undefined;

export const useSettings = create<SettingsState>((set, get) => {
  async function push(): Promise<void> {
    const { values, revision } = get();
    try {
      await saveSettings({ revision, engine: toEngine(values), ui: values });
      if (get().revision === revision) set({ stored: true });
    } catch {
      set({ stored: false });
    }
  }

  function change(values: SettingsValues): void {
    const revision = Math.max(Date.now(), get().revision + 1);
    writeLocal(values, revision);
    set({ values, revision, stored: false });
    clearTimeout(timer);
    timer = setTimeout(() => void push(), SAVE_DELAY_MS);
  }

  return {
    ...readLocal(),
    stored: true,
    set: (id, value) => change({ ...get().values, [id]: validValue(id, value) }),
    resetAll: () => change({ ...DEFAULTS }),
    sync: async () => {
      const remote = await loadSettings();
      if (get().revision > remote.revision) {
        await push();
        return;
      }
      const saved = remote.revision > 0 ? validValues(remote.ui) : get().values;
      // Before the first change there is nothing the user could have chosen,
      // except when the engine had to fall back to offline mode.
      const engine: Partial<EngineValues> =
        remote.revision > 0 ? remote.engine : { offline: remote.engine.offline };
      const values = withEngine(saved, engine);
      writeLocal(values, remote.revision);
      set({ values, revision: remote.revision, stored: true });
      if (remote.revision === 0) await push();
    },
  };
});

export function setting<K extends SettingId>(id: K): SettingsValues[K] {
  return useSettings.getState().values[id];
}

export function useSetting<K extends SettingId>(id: K): SettingsValues[K] {
  return useSettings((state) => state.values[id]);
}
