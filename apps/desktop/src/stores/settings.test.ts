import { beforeEach, describe, expect, it, vi } from "vitest";

import { useSettings } from "./settings";

beforeEach(() => {
  localStorage.clear();
});

describe("settings persistence", () => {
  it("writes changes to localStorage", () => {
    useSettings.getState().setValue("general.theme", "light");
    useSettings.getState().setLevel("advanced");

    const saved = JSON.parse(localStorage.getItem("vectorforge.settings.v1") ?? "{}");
    expect(saved.values["general.theme"]).toBe("light");
    expect(saved.level).toBe("advanced");
  });

  it("restores known values and ignores unknown ones", async () => {
    localStorage.setItem(
      "vectorforge.settings.v1",
      JSON.stringify({
        version: 1,
        level: "expert",
        values: { "general.theme": "light", "unknown.setting": true, "general.theme.bad": 7 },
      }),
    );
    vi.resetModules();
    const { useSettings: restored } = await import("./settings");

    expect(restored.getState().level).toBe("expert");
    expect(restored.getState().values["general.theme"]).toBe("light");
    expect(restored.getState().values["unknown.setting"]).toBeUndefined();
  });

  it("resets a setting to its default", () => {
    useSettings.getState().setValue("general.theme", "light");
    useSettings.getState().reset("general.theme");
    expect(useSettings.getState().values["general.theme"]).toBe("dark");
  });
});
