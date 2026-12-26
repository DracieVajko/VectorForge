import { describe, expect, it } from "vitest";

import { DEFAULTS, SETTINGS, SETTING_IDS, definition, toEngine, validValues, withEngine } from "./schema";

const files = import.meta.glob("../**/*.{ts,tsx}", {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

/**
 * Code that obeys settings. The dialog, the option panel, the texts, the store
 * and the tests only show or keep them, so they do not count.
 */
const code = Object.entries(files)
  .filter(([path]) => !/\.test\.|\/i18n\/|\/test\/|^\.\/|stores\/settings\.ts|ReconstructPanel/.test(path))
  .map(([, text]) => text)
  .join("\n");

describe("settings", () => {
  it.each(SETTING_IDS)("%s has an effect", (id) => {
    if (definition(id).engine) return; // enforced and tested in backend/tests/test_settings.py
    // A row that only displays the setting is not an effect.
    const uses = code.replaceAll(`<SettingRow id="${id}" />`, "");
    expect(uses, `nothing outside the settings reads "${id}"`).toContain(`"${id}"`);
  });

  it("sends every engine field exactly once and in the engine's units", () => {
    const engine = toEngine({ ...DEFAULTS, "ocr.confidence": 55, "privacy.offline": true });
    expect(engine).toEqual({
      offline: true,
      ocr_enabled: false,
      ocr_min_confidence: 0.55,
      job_retries: 1,
      parallel_jobs: 1,
      log_retention_days: 30,
      request_log: false,
    });
  });

  it("shows what the engine really uses", () => {
    const values = withEngine(DEFAULTS, { offline: true, ocr_min_confidence: 0.3 });
    expect(values["privacy.offline"]).toBe(true);
    expect(values["ocr.confidence"]).toBe(30);
  });

  it("replaces damaged values and keeps good ones", () => {
    const values = validValues({
      "general.theme": "pink",
      "general.accent": "blue",
      "trace.smoothing": 900,
      "trace.colors": "many",
      "general.autosave": "yes",
      "ocr.font": "x".repeat(500),
      "ai.gpu": true,
    });
    expect(values["general.theme"]).toBe("system");
    expect(values["general.accent"]).toBe("blue");
    expect(values["trace.smoothing"]).toBe(100);
    expect(values["trace.colors"]).toBe(0);
    expect(values["general.autosave"]).toBe(true);
    expect(values["ocr.font"]).toHaveLength(100);
    expect(Object.keys(values)).toEqual(Object.keys(SETTINGS));
  });
});
