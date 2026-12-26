import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import SystemIntegrationSettings from "./SystemIntegrationSettings";
import {
  fetchIntegrationStatus,
  setSearchRegistration,
  setStartAtLogin,
  type IntegrationStatus,
} from "../services/integration";
import { isDesktopShell } from "../services/desktop";

vi.mock("../services/integration", () => ({
  fetchIntegrationStatus: vi.fn(),
  setSearchRegistration: vi.fn(),
  setStartAtLogin: vi.fn(),
}));

vi.mock("../services/desktop", () => ({ isDesktopShell: vi.fn(), setWindowTheme: vi.fn() }));

const desktop = vi.mocked(isDesktopShell);
const fetchStatus = vi.mocked(fetchIntegrationStatus);
const setSearch = vi.mocked(setSearchRegistration);
const setStartup = vi.mocked(setStartAtLogin);

const base: IntegrationStatus = {
  platform: "windows",
  executable: "C:\\Program Files\\VectorForge\\VectorForge.exe",
  searchRegistered: false,
  searchEntry: "C:\\Users\\me\\Start Menu\\Programs\\VectorForge.lnk",
  searchSupported: true,
  searchManaged: false,
  searchNote: null,
  startupEnabled: false,
  startupEntry: "C:\\Users\\me\\Start Menu\\Programs\\Startup\\VectorForge.lnk",
  startupSupported: true,
};

beforeEach(() => {
  desktop.mockReturnValue(true);
  fetchStatus.mockResolvedValue(base);
  setSearch.mockResolvedValue(base);
  setStartup.mockResolvedValue(base);
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("SystemIntegrationSettings", () => {
  it("shows what is really set up and changes it", async () => {
    setStartup.mockResolvedValue({ ...base, startupEnabled: true });
    render(<SystemIntegrationSettings />);
    const startup = await screen.findByRole("switch", { name: "Start after signing in" });
    expect(startup).not.toBeChecked();
    await userEvent.click(startup);
    await waitFor(() => expect(startup).toBeChecked());
    await userEvent.click(screen.getByRole("switch", { name: "Show in system search" }));
    expect(setSearch).toHaveBeenCalledWith(true);
  });

  it("locks an entry provided by the installer", async () => {
    fetchStatus.mockResolvedValue({ ...base, searchRegistered: true, searchManaged: true });
    render(<SystemIntegrationSettings />);
    const search = await screen.findByRole("switch", { name: "Show in system search" });
    expect(search).toBeDisabled();
    expect(search).toBeChecked();
  });

  it("shows an error and keeps the real state", async () => {
    setStartup.mockRejectedValue(new Error("access denied"));
    render(<SystemIntegrationSettings />);
    const startup = await screen.findByRole("switch", { name: "Start after signing in" });
    await userEvent.click(startup);
    expect(await screen.findByRole("alert")).toHaveTextContent("access denied");
    expect(startup).not.toBeChecked();
  });

  it("says that a plain browser has no such entries", () => {
    desktop.mockReturnValue(false);
    fetchStatus.mockResolvedValue(null);
    render(<SystemIntegrationSettings />);
    expect(screen.getByText("This works only in the installed app.")).toBeInTheDocument();
  });
});
