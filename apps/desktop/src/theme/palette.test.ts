import { describe, expect, it } from "vitest";

import { ACCENTS, PALETTES, contrast, type AccentName, type ThemeName } from "./palette";

describe.each(Object.keys(PALETTES) as ThemeName[])("%s theme", (theme) => {
  const colors = PALETTES[theme];
  const surfaces = [colors.bg, colors.panel, colors.raised];

  it("has readable text on every surface", () => {
    for (const surface of surfaces) {
      for (const name of ["text", "muted", "success", "warn", "danger"] as const) {
        expect(contrast(colors[name], surface), `${name} on ${surface}`).toBeGreaterThanOrEqual(4.5);
      }
      expect(contrast(colors.control, surface)).toBeGreaterThanOrEqual(3);
    }
  });

  it.each(Object.keys(ACCENTS[theme]) as AccentName[])("%s accent is visible", (name) => {
    const { accent, on } = ACCENTS[theme][name];
    expect(contrast(on, accent)).toBeGreaterThanOrEqual(4.5);
    for (const surface of surfaces) expect(contrast(accent, surface)).toBeGreaterThanOrEqual(3);
  });
});
