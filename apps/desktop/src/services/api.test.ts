import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("VITE_SIDECAR_URL", "http://sidecar.test");
  vi.stubEnv("VITE_SIDECAR_TOKEN", "test-token");
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("sidecar client", () => {
  it("calls the configured sidecar with the session token", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ status: "ok" }));
    vi.stubGlobal("fetch", fetchMock);
    const api = await import("./api");

    await api.checkSidecarHealth();

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://sidecar.test/health");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer test-token");
  });

  it("explains a 401 instead of surfacing a bare status", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("no", { status: 401 })));
    const api = await import("./api");

    await expect(api.checkSidecarHealth()).rejects.toThrow(/session token \(401\)/);
  });

  it("encodes project ids in the path", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ project_id: "a b" }));
    vi.stubGlobal("fetch", fetchMock);
    const api = await import("./api");

    await api.fetchProject("a b");

    expect(fetchMock.mock.calls[0]?.[0]).toBe("http://sidecar.test/api/v1/projects/a%20b");
  });

  it("surfaces the server detail on other failures", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("invalid document", { status: 422 })),
    );
    const api = await import("./api");

    await expect(api.checkSidecarHealth()).rejects.toThrow(/422 invalid document/);
  });
});
