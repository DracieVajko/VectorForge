import { afterEach, describe, expect, it, vi } from "vitest";

import { invoke } from "@tauri-apps/api/core";

import {
  fetchIntegrationStatus,
  setSearchRegistration,
  setStartAtLogin,
} from "./integration";
import { isDesktopShell } from "./desktop";

vi.mock("@tauri-apps/api/core", () => ({
  invoke: vi.fn(),
}));

const invokeMock = vi.mocked(invoke);

afterEach(() => {
  delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__;
  vi.clearAllMocks();
});

describe("desktop integration client", () => {
  it("returns null outside the desktop shell", async () => {
    expect(isDesktopShell()).toBe(false);
    await expect(fetchIntegrationStatus()).resolves.toBeNull();
    expect(invokeMock).not.toHaveBeenCalled();
  });

  it("calls the shell commands with the desktop bridge", async () => {
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
    invokeMock.mockResolvedValue({ searchRegistered: true } as never);

    expect(isDesktopShell()).toBe(true);
    await fetchIntegrationStatus();
    await setSearchRegistration(true);
    await setStartAtLogin(false);

    expect(invokeMock).toHaveBeenNthCalledWith(1, "integration_status");
    expect(invokeMock).toHaveBeenNthCalledWith(2, "set_search_registration", {
      enabled: true,
    });
    expect(invokeMock).toHaveBeenNthCalledWith(3, "set_start_at_login", {
      enabled: false,
    });
  });
});
