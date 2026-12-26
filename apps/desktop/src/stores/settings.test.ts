import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { loadSettings, saveSettings } from "../services/api";
import { DEFAULTS, toEngine } from "../settings/schema";

vi.mock("../services/api", () => ({ loadSettings: vi.fn(), saveSettings: vi.fn() }));

const load = vi.mocked(loadSettings);
const save = vi.mocked(saveSettings);
const engine = toEngine(DEFAULTS);

let useSettings: typeof import("./settings").useSettings;

beforeEach(async () => {
  localStorage.clear();
  // The shared setup has already loaded the store without the mock above.
  vi.resetModules();
  ({ useSettings } = await import("./settings"));
  save.mockResolvedValue(undefined);
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("settings store", () => {
  it("keeps a change locally and sends it to the engine", async () => {
    useSettings.getState().set("privacy.offline", true);
    expect(JSON.parse(localStorage.getItem("vectorforge.settings.v2")!).values["privacy.offline"]).toBe(true);
    await vi.runAllTimersAsync();
    expect(save.mock.calls[0][0].engine).toMatchObject({ offline: true });
    expect(useSettings.getState().stored).toBe(true);
  });

  it("admits that a change was not saved when the engine is away", async () => {
    save.mockRejectedValue(new Error("offline"));
    useSettings.getState().set("general.accent", "blue");
    await vi.runAllTimersAsync();
    expect(useSettings.getState().stored).toBe(false);
  });

  it("takes the engine's copy when the web view lost its own", async () => {
    load.mockResolvedValue({ revision: 5, engine, ui: { "general.theme": "dark" } });
    await useSettings.getState().sync();
    expect(useSettings.getState().values["general.theme"]).toBe("dark");
    expect(save).not.toHaveBeenCalled();
  });

  it("sends the newer local copy instead of losing it", async () => {
    load.mockResolvedValue({ revision: 5, engine, ui: { "general.theme": "dark" } });
    useSettings.setState({ values: { ...DEFAULTS, "general.theme": "light" }, revision: 9 });
    await useSettings.getState().sync();
    expect(save.mock.calls[0][0]).toMatchObject({ revision: 9, ui: { "general.theme": "light" } });
  });

  it("carries over what still exists from version 0.1.0", async () => {
    localStorage.setItem(
      "vectorforge.settings.v1",
      JSON.stringify({
        version: 1,
        values: { "general.theme": "light", "general.language": "Slovenčina", "performance.gpu": true },
      }),
    );
    vi.resetModules();
    const fresh = (await import("./settings")).useSettings.getState().values;
    expect(fresh["general.theme"]).toBe("light");
    expect(fresh["general.language"]).toBe("sk");
    expect(fresh).not.toHaveProperty(["performance.gpu"]);
  });
});
