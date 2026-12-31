/**
 * Every setting of the app, in one list.
 *
 * `schema.test.ts` fails when an id listed here is not used by the code that
 * should obey it, so a switch without an effect cannot be added again.
 * Settings with `engine` are enforced by the Python engine, not by this window.
 */
import type { MessageKey } from "../i18n";
import type { components } from "../services/api-types";

export type SettingValue = boolean | string | number;

export type SettingsSection =
  | "general"
  | "reconstruct"
  | "text"
  | "export"
  | "batch"
  | "updates"
  | "privacy";

interface Base {
  section: SettingsSection;
  /** Shown only after "Show advanced settings". */
  advanced?: boolean;
  /** Field of the engine settings that enforces this value. */
  engine?: { field: EngineField; scale?: number };
}

export type EngineValues = Required<components["schemas"]["EngineSettings"]>;
type EngineField = keyof EngineValues;

export type SettingDef = Base &
  (
    | { type: "switch"; default: boolean }
    | { type: "choice"; default: string; options: readonly string[] }
    | { type: "number"; default: number; min: number; max: number; step: number; unit?: MessageKey }
    | { type: "text"; default: string; maxLength: number }
  );

const define = <T extends Record<string, SettingDef>>(settings: T) => settings;

export const SETTINGS = define({
  "general.language": {
    section: "general",
    type: "choice",
    options: ["system", "en", "sk", "cs", "de", "pl", "hu", "uk", "es", "fr", "it"],
    default: "system" as string,
  },
  "general.theme": {
    section: "general",
    type: "choice",
    options: ["system", "light", "dark"],
    default: "system" as string,
  },
  "general.accent": {
    section: "general",
    type: "choice",
    options: ["green", "blue", "violet", "orange"],
    default: "green" as string,
  },
  "general.text_size": {
    section: "general",
    type: "choice",
    options: ["normal", "large", "larger"],
    default: "normal" as string,
  },
  "general.reduce_motion": { section: "general", type: "switch", default: false as boolean },
  "general.autosave": { section: "general", type: "switch", default: true as boolean },
  "general.autosave_interval": {
    section: "general",
    advanced: true,
    type: "number",
    min: 5,
    max: 600,
    step: 5,
    unit: "unit.seconds",
    default: 20 as number,
  },

  "automation.mode": {
    section: "reconstruct",
    type: "choice",
    options: ["autopilot", "guided", "expert"],
    default: "guided" as string,
  },
  "trace.style": {
    section: "reconstruct",
    type: "choice",
    options: ["color", "filled", "outline"],
    default: "color" as string,
  },
  "trace.smoothing": {
    section: "reconstruct",
    type: "number",
    min: 0,
    max: 100,
    step: 5,
    unit: "unit.percent",
    default: 50 as number,
  },
  "trace.colors": {
    section: "reconstruct",
    type: "number",
    min: 0,
    max: 64,
    step: 1,
    default: 0 as number,
  },
  "trace.min_region": {
    section: "reconstruct",
    advanced: true,
    type: "number",
    min: 0,
    max: 1000,
    step: 10,
    unit: "unit.square_pixels",
    default: 0 as number,
  },
  "trace.transparent": { section: "reconstruct", type: "switch", default: false as boolean },
  "trace.gradients": {
    section: "reconstruct",
    advanced: true,
    type: "switch",
    default: true as boolean,
  },
  "trace.centerline": {
    section: "reconstruct",
    advanced: true,
    type: "switch",
    default: false as boolean,
  },
  "trace.invert": {
    section: "reconstruct",
    advanced: true,
    type: "switch",
    default: false as boolean,
  },
  "geometry.snap_tolerance": {
    section: "reconstruct",
    advanced: true,
    type: "number",
    min: 0,
    max: 20,
    step: 1,
    unit: "unit.pixels",
    default: 6 as number,
  },

  "ocr.enabled": {
    section: "text",
    type: "switch",
    default: false as boolean,
    engine: { field: "ocr_enabled" },
  },
  "ocr.confidence": {
    section: "text",
    advanced: true,
    type: "number",
    min: 0,
    max: 100,
    step: 5,
    unit: "unit.percent",
    default: 50 as number,
    engine: { field: "ocr_min_confidence", scale: 0.01 },
  },
  "ocr.font": {
    section: "text",
    advanced: true,
    type: "text",
    maxLength: 100,
    default: "" as string,
  },

  "export.ask": { section: "export", type: "switch", default: true as boolean },
  "export.svg_profile": {
    section: "export",
    type: "choice",
    options: ["standard", "flattened", "blender"],
    default: "standard" as string,
  },

  "jobs.parallel": {
    section: "batch",
    type: "number",
    min: 1,
    max: 4,
    step: 1,
    default: 1 as number,
    engine: { field: "parallel_jobs" },
  },
  "jobs.retries": {
    section: "batch",
    advanced: true,
    type: "number",
    min: 0,
    max: 5,
    step: 1,
    default: 1 as number,
    engine: { field: "job_retries" },
  },

  "updates.daily_check": { section: "updates", type: "switch", default: false as boolean },

  "privacy.offline": {
    section: "privacy",
    type: "switch",
    default: false as boolean,
    engine: { field: "offline" },
  },
  "privacy.log_days": {
    section: "privacy",
    advanced: true,
    type: "number",
    min: 1,
    max: 365,
    step: 1,
    unit: "unit.days",
    default: 30 as number,
    engine: { field: "log_retention_days" },
  },
  "privacy.request_log": {
    section: "privacy",
    advanced: true,
    type: "switch",
    default: false as boolean,
    engine: { field: "request_log" },
  },
});

export type SettingId = keyof typeof SETTINGS;
export type SettingsValues = { [K in SettingId]: (typeof SETTINGS)[K]["default"] };

export const SETTING_IDS = Object.keys(SETTINGS) as SettingId[];
export const SECTIONS: readonly SettingsSection[] = [
  "general",
  "reconstruct",
  "text",
  "export",
  "batch",
  "updates",
  "privacy",
];

export function definition(id: SettingId): SettingDef {
  return SETTINGS[id];
}

export const DEFAULTS = Object.fromEntries(
  SETTING_IDS.map((id) => [id, SETTINGS[id].default]),
) as SettingsValues;

/** The value itself when it is usable, otherwise the default. */
export function validValue(id: SettingId, value: unknown): SettingValue {
  const def = definition(id);
  switch (def.type) {
    case "switch":
      return typeof value === "boolean" ? value : def.default;
    case "choice":
      return typeof value === "string" && def.options.includes(value) ? value : def.default;
    case "number":
      return typeof value === "number" && Number.isFinite(value)
        ? Math.min(def.max, Math.max(def.min, value))
        : def.default;
    case "text":
      return typeof value === "string" ? value.slice(0, def.maxLength) : def.default;
  }
}

export function validValues(raw: unknown): SettingsValues {
  const source = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
  return Object.fromEntries(
    SETTING_IDS.map((id) => [id, validValue(id, source[id])]),
  ) as SettingsValues;
}

/** The part the engine enforces, in the engine's own names and units. */
export function toEngine(values: SettingsValues): EngineValues {
  const result: Partial<Record<EngineField, boolean | number>> = {};
  for (const id of SETTING_IDS) {
    const { engine } = definition(id);
    if (!engine) continue;
    const value = values[id] as boolean | number;
    result[engine.field] =
      engine.scale && typeof value === "number"
        ? Math.round(value * engine.scale * 1000) / 1000
        : value;
  }
  return result as EngineValues;
}

/** What the engine really uses wins over what this window remembers. */
export function withEngine(values: SettingsValues, engine: Partial<EngineValues>): SettingsValues {
  const result: Record<string, SettingValue> = { ...values };
  for (const id of SETTING_IDS) {
    const link = definition(id).engine;
    if (!link || engine[link.field] === undefined) continue;
    const value = engine[link.field];
    result[id] = validValue(
      id,
      link.scale && typeof value === "number" ? Math.round(value / link.scale) : value,
    );
  }
  return result as SettingsValues;
}
