import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { invoke } from "@tauri-apps/api/core";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));

const fetchMock = vi.fn();
const answer = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

beforeEach(() => {
  vi.resetModules();
  vi.stubGlobal("fetch", fetchMock);
  Object.assign(window, { __TAURI_INTERNALS__: {} });
  vi.mocked(invoke).mockResolvedValue({ status: "ready", port: 4321, token: "session" });
  fetchMock.mockImplementation(async (url: string) =>
    url.endsWith("/health") ? answer(200, {}) : answer(200, { projects: [] }),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__;
});

describe("api", () => {
  it("uses the port and token of the shell", async () => {
    const api = await import("./api");
    await api.openScene("a/../b");
    const [url, init] = fetchMock.mock.calls[1];
    expect(url).toBe("http://127.0.0.1:4321/api/v1/projects/a%2F..%2Fb/scene");
    expect(init.headers.Authorization).toBe("Bearer session");
  });

  it("asks again for port and token after a restart of the engine", async () => {
    const api = await import("./api");
    expect(await api.checkEngine()).toBe("ready");
    vi.mocked(invoke).mockResolvedValue({ status: "starting", port: 0, token: null });
    expect(await api.checkEngine()).toBe("starting");
    vi.mocked(invoke).mockResolvedValue({ status: "ready", port: 999, token: "new" });
    await api.fetchProjects();
    expect(fetchMock.mock.lastCall![0]).toContain(":999/");
  });

  it("turns error codes into sentences and keeps the detail apart", async () => {
    const api = await import("./api");
    const { describe: explain } = await import("./errors");
    fetchMock.mockImplementation(async (url: string) =>
      url.endsWith("/health") ? answer(200, {}) : answer(409, { code: "offline_mode", detail: "blocked" }),
    );
    const problem = explain(await api.installModel("m").catch((error: unknown) => error));
    expect(problem.message).toContain("Privacy");
    expect(problem.detail).toContain("blocked");
  });

  it("reports an engine that does not answer", async () => {
    const api = await import("./api");
    fetchMock.mockRejectedValue(new TypeError("refused"));
    await expect(api.fetchProjects()).rejects.toMatchObject({ code: "engine_offline" });
  });
});
