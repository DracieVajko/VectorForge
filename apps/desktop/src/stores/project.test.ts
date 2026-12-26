import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createProject, openScene, reconstructImage, saveScene } from "../services/api";
import { AppError } from "../services/errors";
import { artwork, shape, SOURCE } from "../test/artwork";
import { isUnsaved, leave, openProject, reconstruct, save, startAutosave, useProject } from "./project";
import { useSettings } from "./settings";
import { useToast } from "./toast";
import { useUi } from "./ui";
import { useWorkspace } from "./workspace";

vi.mock("../services/api", () => ({
  createProject: vi.fn(),
  saveScene: vi.fn(),
  openScene: vi.fn(),
  reconstructImage: vi.fn(),
  saveSettings: vi.fn(),
}));

beforeEach(() => {
  vi.mocked(createProject).mockResolvedValue({ project_id: "p1" });
  vi.mocked(saveScene).mockResolvedValue({} as never);
  useToast.getState().dismiss();
  useProject.setState({ id: null, name: "Logo", savedVersion: 0, document: 1, reconstructing: false });
  useWorkspace.getState().load(artwork(), SOURCE);
});
afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("saving", () => {
  it("creates the project once even when two saves meet", async () => {
    await Promise.all([save(), save()]);
    expect(createProject).toHaveBeenCalledTimes(1);
    expect(vi.mocked(saveScene).mock.calls[0]).toMatchObject(["p1", { name: "Logo", source_image: SOURCE.image }]);
    expect(isUnsaved()).toBe(false);
  });

  it("keeps the work unsaved and says so when it fails", async () => {
    vi.mocked(saveScene).mockRejectedValue(new AppError("disk"));
    expect(await save()).toBe(false);
    expect(isUnsaved()).toBe(true);
    expect(useToast.getState().toast).toMatchObject({ tone: "error" });
  });

  it("saves by itself after the chosen time, and not when switched off", async () => {
    vi.useFakeTimers();
    const stop = startAutosave();
    useSettings.getState().set("general.autosave_interval", 5);
    useWorkspace.getState().update("a", { dx: 4 });
    await vi.advanceTimersByTimeAsync(4900);
    expect(saveScene).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(200);
    expect(saveScene).toHaveBeenCalledTimes(1);
    useSettings.getState().set("general.autosave", false);
    useWorkspace.getState().update("a", { dx: 5 });
    await vi.advanceTimersByTimeAsync(60_000);
    expect(saveScene).toHaveBeenCalledTimes(1);
    stop();
  });

  it("asks before unsaved work is left when autosave is off", async () => {
    useSettings.getState().set("general.autosave", false);
    const leaving = leave();
    useUi.getState().question!.answer("cancel");
    expect(await leaving).toBe(false);
    const again = leave();
    useUi.getState().question!.answer("other");
    expect(await again).toBe(true);
    expect(saveScene).not.toHaveBeenCalled();
  });
});

describe("opening and reconstructing", () => {
  it("opens a stored project with its layers", async () => {
    vi.mocked(openScene).mockResolvedValue({
      project_id: "p2",
      name: "Old",
      scene: { width: 10, height: 20, layers: [shape({ id: "x" })], notes: [] },
      source_image: null,
    });
    expect(await openProject("p2")).toBe(true);
    expect(useWorkspace.getState().artwork).toMatchObject({ width: 10, height: 20 });
    expect(isUnsaved()).toBe(false);
  });

  it("sends the settings and turns the answer into layers", async () => {
    useSettings.getState().set("trace.smoothing", 80);
    useSettings.getState().set("trace.min_region", 30);
    vi.mocked(reconstructImage).mockResolvedValue({
      svg: "", width: 8, height: 8, contour_count: 1, summary: {}, shapes: [], mode: "color",
      background: '<rect width="8" height="8" fill="#ffffff"/>',
      layers: [{ color: "#ff0000", pixels: 1, rings: 1, shapes: 1, path_data: "M0 0h1v1z", fill: "", defs: "", element: "" }],
      text: "<text>Hi</text>",
    });
    await reconstruct();
    expect(vi.mocked(reconstructImage).mock.calls[0][1]).toMatchObject({ mode: "color", smoothing: 0.8, min_area: 30 });
    expect(useWorkspace.getState().artwork!.shapes.map(({ id, locked }) => [id, locked])).toEqual([
      ["background", true],
      ["color-0", false],
      ["text", false],
    ]);
  });

  it("ignores an answer for a picture that is no longer open", async () => {
    let answer = (_: never) => undefined as void;
    vi.mocked(reconstructImage).mockReturnValue(new Promise((resolve) => (answer = resolve as never)));
    const running = reconstruct();
    useProject.setState({ document: 99 });
    const before = useWorkspace.getState().artwork;
    answer({ mode: "mono", shapes: [], layers: [], svg: "", width: 1, height: 1 } as never);
    await running;
    expect(useWorkspace.getState().artwork).toBe(before);
  });
});
