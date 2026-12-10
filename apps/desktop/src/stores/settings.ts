import { create } from "zustand";

export type SettingsLevel = "basic" | "advanced" | "expert";
export type SettingValue = boolean | string | number;

export type SettingsSection =
  | "general"
  | "performance"
  | "ai"
  | "automation"
  | "vision"
  | "vectorization"
  | "geometry"
  | "providers"
  | "plugins"
  | "learning"
  | "brand"
  | "privacy"
  | "developer";

export interface SettingDef {
  id: string;
  section: SettingsSection;
  level: SettingsLevel;
  type: "toggle" | "select" | "slider";
  label: string;
  description?: string;
  options?: string[];
  min?: number;
  max?: number;
  step?: number;
  defaultValue: SettingValue;
}

export const SECTION_LABELS: Record<SettingsSection, string> = {
  general: "General",
  performance: "Performance",
  ai: "AI & Models",
  automation: "Automation",
  vision: "Vision",
  vectorization: "Vectorization",
  geometry: "Geometry",
  providers: "Providers",
  plugins: "Plugins",
  learning: "Learning",
  brand: "Brand & Export",
  privacy: "Privacy & Security",
  developer: "Developer",
};

/** Settings schema. Real settings will also be generated from engine schemas. */
export const SETTINGS: SettingDef[] = [
  { id: "general.theme", section: "general", level: "basic", type: "select", label: "Theme", options: ["dark", "light", "system"], defaultValue: "dark" },
  { id: "general.language", section: "general", level: "basic", type: "select", label: "Language", options: ["English", "Slovenčina", "Čeština"], defaultValue: "English" },
  { id: "general.autosave", section: "general", level: "basic", type: "toggle", label: "Autosave projects", defaultValue: true },
  { id: "general.autosave_interval", section: "general", level: "advanced", type: "slider", label: "Autosave interval (s)", min: 10, max: 600, step: 10, defaultValue: 60 },

  { id: "performance.gpu", section: "performance", level: "basic", type: "toggle", label: "Use GPU acceleration", description: "Off means CPU-only inference.", defaultValue: true },
  { id: "performance.vram_limit", section: "performance", level: "advanced", type: "slider", label: "VRAM limit (GB)", min: 2, max: 64, step: 1, defaultValue: 8 },
  { id: "performance.threads", section: "performance", level: "advanced", type: "slider", label: "CPU threads", min: 1, max: 32, step: 1, defaultValue: 8 },
  { id: "performance.batch_size", section: "performance", level: "expert", type: "slider", label: "Batch size", min: 1, max: 64, step: 1, defaultValue: 4 },

  { id: "ai.local_only", section: "ai", level: "basic", type: "toggle", label: "Local-only mode", description: "Blocks every cloud provider and contribution endpoint.", defaultValue: true },
  { id: "ai.model_download_dir", section: "ai", level: "advanced", type: "select", label: "Model storage", options: ["User data directory", "Custom..."], defaultValue: "User data directory" },
  { id: "ai.context_length", section: "ai", level: "expert", type: "slider", label: "Context length", min: 1024, max: 131072, step: 1024, defaultValue: 8192 },

  { id: "automation.mode", section: "automation", level: "basic", type: "select", label: "Workflow mode", options: ["autopilot", "guided", "interactive", "expert"], defaultValue: "guided" },
  { id: "automation.approval_export", section: "automation", level: "advanced", type: "toggle", label: "Ask before export", defaultValue: true },
  { id: "automation.retries", section: "automation", level: "expert", type: "slider", label: "Job retries", min: 0, max: 5, step: 1, defaultValue: 1 },

  { id: "vision.segmentation", section: "vision", level: "advanced", type: "select", label: "Segmentation model", options: ["Auto", "SAM 2", "SAM 2.1", "Custom"], defaultValue: "Auto" },
  { id: "vision.ocr", section: "vision", level: "advanced", type: "toggle", label: "Enable OCR", defaultValue: true },
  { id: "vision.confidence_threshold", section: "vision", level: "expert", type: "slider", label: "Min confidence", min: 0, max: 1, step: 0.05, defaultValue: 0.5 },

  { id: "vectorization.engine", section: "vectorization", level: "basic", type: "select", label: "Tracing engine", options: ["Auto", "VTracer", "Potrace", "Custom contour"], defaultValue: "Auto" },
  { id: "vectorization.curve_simplification", section: "vectorization", level: "advanced", type: "select", label: "Curve simplification", options: ["low", "medium", "high"], defaultValue: "medium" },
  { id: "vectorization.min_region", section: "vectorization", level: "expert", type: "slider", label: "Min region area", min: 0, max: 100, step: 1, defaultValue: 4 },

  { id: "geometry.symmetry", section: "geometry", level: "basic", type: "select", label: "Symmetry handling", options: ["Ask", "Preserve", "Auto-apply"], defaultValue: "Ask" },
  { id: "geometry.preserve_asymmetry", section: "geometry", level: "advanced", type: "toggle", label: "Preserve intentional asymmetry", defaultValue: true },
  { id: "geometry.snap_tolerance", section: "geometry", level: "expert", type: "slider", label: "Snap tolerance (px)", min: 0, max: 10, step: 0.5, defaultValue: 1 },

  { id: "providers.cloud_enabled", section: "providers", level: "basic", type: "toggle", label: "Allow cloud providers", description: "Off keeps every request local.", defaultValue: false },
  { id: "providers.require_approval", section: "providers", level: "advanced", type: "toggle", label: "Approve before cloud calls", defaultValue: true },
  { id: "providers.fallback", section: "providers", level: "expert", type: "toggle", label: "Enable fallback routing", defaultValue: true },

  { id: "plugins.allow_third_party", section: "plugins", level: "advanced", type: "toggle", label: "Allow third-party plugins", defaultValue: false },
  { id: "plugins.sandbox", section: "plugins", level: "expert", type: "toggle", label: "Sandbox plugins", defaultValue: true },

  { id: "learning.collect_local", section: "learning", level: "basic", type: "toggle", label: "Store corrections locally", defaultValue: true },
  { id: "learning.personal_training", section: "learning", level: "basic", type: "toggle", label: "Allow personal training", defaultValue: false },
  { id: "learning.community_share", section: "learning", level: "basic", type: "toggle", label: "Contribute to community dataset", description: "Separate consent: uploads approved examples to the community server.", defaultValue: false },

  { id: "brand.color_profile", section: "brand", level: "advanced", type: "select", label: "Print color profile", options: ["sRGB", "Adobe RGB", "CMYK (FOGRA39)"], defaultValue: "sRGB" },
  { id: "brand.manual_format", section: "brand", level: "basic", type: "select", label: "Manual format", options: ["PDF", "HTML", "Both"], defaultValue: "Both" },

  { id: "privacy.telemetry", section: "privacy", level: "basic", type: "toggle", label: "Usage telemetry", description: "Opt-in only; off by default.", defaultValue: false },
  { id: "privacy.retention_days", section: "privacy", level: "advanced", type: "slider", label: "Log retention (days)", min: 1, max: 365, step: 1, defaultValue: 30 },
  { id: "privacy.lan_mode", section: "privacy", level: "expert", type: "toggle", label: "Expose local API on LAN", description: "Requires restart. Without a TLS terminator the session token travels in plaintext - enable only on trusted networks.", defaultValue: false },

  { id: "developer.api_logging", section: "developer", level: "expert", type: "toggle", label: "Log API requests", defaultValue: false },
  { id: "developer.custom_engines", section: "developer", level: "expert", type: "toggle", label: "Load custom engines", defaultValue: false },
];

export function settingsBySection(
  level: SettingsLevel,
): Map<SettingsSection, SettingDef[]> {
  const rank: Record<SettingsLevel, number> = { basic: 0, advanced: 1, expert: 2 };
  const grouped = new Map<SettingsSection, SettingDef[]>();
  for (const setting of SETTINGS) {
    if (rank[setting.level] > rank[level]) continue;
    const list = grouped.get(setting.section) ?? [];
    list.push(setting);
    grouped.set(setting.section, list);
  }
  return grouped;
}

interface SettingsState {
  level: SettingsLevel;
  values: Record<string, SettingValue>;
  setLevel: (level: SettingsLevel) => void;
  setValue: (id: string, value: SettingValue) => void;
  reset: (id: string) => void;
}

const STORAGE_KEY = "vectorforge.settings.v1";
const LEVELS: SettingsLevel[] = ["basic", "advanced", "expert"];
const defaults = Object.fromEntries(SETTINGS.map((s) => [s.id, s.defaultValue]));

function readPersisted(): { level?: unknown; values?: unknown } {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as { level?: unknown; values?: unknown }) : {};
  } catch {
    return {};
  }
}

function validatedValues(raw: unknown): Record<string, SettingValue> {
  const values = { ...defaults };
  if (!raw || typeof raw !== "object") return values;
  for (const definition of SETTINGS) {
    const candidate = (raw as Record<string, unknown>)[definition.id];
    if (typeof candidate === typeof definition.defaultValue) {
      values[definition.id] = candidate as SettingValue;
    }
  }
  return values;
}

function persist(level: SettingsLevel, values: Record<string, SettingValue>): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ version: 1, level, values }));
  } catch {
    // Private browsing or a full quota must not break the settings dialog.
  }
}

const persisted = readPersisted();
const initialLevel: SettingsLevel = LEVELS.includes(persisted.level as SettingsLevel)
  ? (persisted.level as SettingsLevel)
  : "basic";
const initialValues = validatedValues(persisted.values);

export const useSettings = create<SettingsState>((set) => ({
  level: initialLevel,
  values: initialValues,
  setLevel: (level) =>
    set((state) => {
      persist(level, state.values);
      return { level };
    }),
  setValue: (id, value) =>
    set((state) => {
      const values = { ...state.values, [id]: value };
      persist(state.level, values);
      return { values };
    }),
  reset: (id) =>
    set((state) => {
      const definition = SETTINGS.find((s) => s.id === id);
      if (!definition) return { values: state.values };
      const values = { ...state.values, [id]: definition.defaultValue };
      persist(state.level, values);
      return { values };
    }),
}));
