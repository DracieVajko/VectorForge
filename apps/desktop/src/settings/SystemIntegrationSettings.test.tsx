import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import SystemIntegrationSettings from "./SystemIntegrationSettings";
import {
  fetchIntegrationStatus,
  isDesktopShell,
  setSearchRegistration,
  setStartAtLogin,
  type IntegrationStatus,
} from "../services/integration";

vi.mock("../services/integration", () => ({
  isDesktopShell: vi.fn(),
  fetchIntegrationStatus: vi.fn(),
  setSearchRegistration: vi.fn(),
  setStartAtLogin: vi.fn(),
}));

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
  cleanup();
  vi.clearAllMocks();
});

describe("SystemIntegrationSettings", () => {
  it("explains that OS entries are desktop-only in a plain browser", () => {
    desktop.mockReturnValue(false);
    render(<SystemIntegrationSettings />);
    expect(
      screen.getByText("Search and startup entries are available in the installed desktop app."),
    ).toBeInTheDocument();
    expect(fetchStatus).not.toHaveBeenCalled();
  });

  it("shows current search and startup entry locations", async () => {
    fetchStatus.mockResolvedValue({
      ...base,
      searchRegistered: true,
      startupEnabled: true,
    });
    render(<SystemIntegrationSettings />);
    const search = await screen.findByRole("checkbox", {
      name: "Show VectorForge in system search",
    });
    const startup = screen.getByRole("checkbox", {
      name: "Start VectorForge when I sign in",
    });
    expect(search).toBeChecked();
    expect(startup).toBeChecked();
    expect(screen.getByText(`Search entry: ${base.searchEntry}`)).toBeInTheDocument();
    expect(screen.getByText(`Startup entry: ${base.startupEntry}`)).toBeInTheDocument();
  });

  it("creates and removes entries through the shell commands", async () => {
    render(<SystemIntegrationSettings />);
    const search = await screen.findByRole("checkbox", {
      name: "Show VectorForge in system search",
    });
    const startup = screen.getByRole("checkbox", {
      name: "Start VectorForge when I sign in",
    });

    setSearch.mockResolvedValue({ ...base, searchRegistered: true });
    await userEvent.click(search);
    expect(setSearch).toHaveBeenCalledWith(true);
    await waitFor(() => expect(search).toBeChecked());

    setStartup.mockResolvedValue({ ...base, startupEnabled: true });
    await userEvent.click(startup);
    expect(setStartup).toHaveBeenCalledWith(true);
    await waitFor(() => expect(startup).toBeChecked());
  });

  it("locks an entry provided by the system installer", async () => {
    fetchStatus.mockResolvedValue({
      ...base,
      searchRegistered: true,
      searchManaged: true,
      searchEntry: "/usr/share/applications/VectorForge.desktop",
    });
    render(<SystemIntegrationSettings />);
    const search = await screen.findByRole("checkbox", {
      name: "Show VectorForge in system search",
    });
    expect(search).toBeChecked();
    expect(search).toBeDisabled();
    expect(
      screen.getByText(
        "Provided by the installed app: /usr/share/applications/VectorForge.desktop",
      ),
    ).toBeInTheDocument();
  });

  it("shows command errors instead of silently reverting", async () => {
    setStartup.mockRejectedValue(new Error("Cannot write startup shortcut"));
    render(<SystemIntegrationSettings />);
    const startup = await screen.findByRole("checkbox", {
      name: "Start VectorForge when I sign in",
    });
    await userEvent.click(startup);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Cannot write startup shortcut",
    );
  });
});
