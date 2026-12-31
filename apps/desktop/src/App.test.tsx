import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { checkEngine, fetchProjects, loadSettings } from "./services/api";
import { useSettings } from "./stores/settings";
import { useUi } from "./stores/ui";
import { useWorkspace } from "./stores/workspace";
import { artwork, SOURCE } from "./test/artwork";

vi.mock("./services/api", () => ({
  checkEngine: vi.fn(),
  fetchProjects: vi.fn(),
  loadSettings: vi.fn(),
  saveSettings: vi.fn(),
  fetchTempSize: vi.fn(() => Promise.resolve({ files: 0, bytes: 0, busy: false })),
  cleanTemp: vi.fn(),
}));

beforeEach(() => {
  useWorkspace.getState().load(null, null);
  vi.mocked(checkEngine).mockResolvedValue("ready");
  vi.mocked(fetchProjects).mockResolvedValue({ projects: [] });
  vi.mocked(loadSettings).mockResolvedValue({ revision: 0, engine: { offline: false }, ui: {} } as never);
});
afterEach(() => vi.clearAllMocks());

describe("App", () => {
  it("tells a newcomer what to do", async () => {
    render(<App />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Turn a picture into a vector");
    expect(screen.getByRole("button", { name: "Open a picture" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Try a sample" })).toBeEnabled();
    await waitFor(() => expect(fetchProjects).toHaveBeenCalled());
  });

  it("changes the language of the whole window at once", () => {
    render(<App />);
    act(() => useSettings.getState().set("general.language", "sk"));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Premeňte obrázok na vektor");
    expect(screen.getByRole("button", { name: "Ponuka" })).toBeInTheDocument();
  });

  it("offers a restart when the engine failed", async () => {
    vi.mocked(checkEngine).mockResolvedValue("failed");
    render(<App />);
    expect(await screen.findByRole("button", { name: "Start it again" })).toBeInTheDocument();
  });

  it("opens settings from the menu by keyboard and closes them with Escape", async () => {
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Menu" }));
    await userEvent.keyboard("{ArrowUp}{Enter}");
    expect(screen.getByRole("dialog", { name: "Settings" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("button", { name: "Menu" })).toHaveFocus();
  });

  it("shows the options first and the layers after the result", () => {
    render(<App />);
    act(() => useWorkspace.getState().load(null, SOURCE));
    expect(screen.getByRole("button", { name: "Reconstruct", pressed: true })).toBeInTheDocument();
    act(() => useWorkspace.getState().setArtwork(artwork()));
    expect(screen.getByRole("button", { name: "Layers", pressed: true })).toBeInTheDocument();
  });

  it("uses shortcuts, but not while the user types", async () => {
    render(<App />);
    act(() => useWorkspace.getState().load(artwork(), null));
    await userEvent.keyboard("b");
    expect(useWorkspace.getState().tool).toBe("brush");
    await userEvent.type(screen.getByLabelText("Project name"), "v");
    expect(useWorkspace.getState().tool).toBe("brush");
    await userEvent.click(document.body);
    await userEvent.keyboard("{Control>}e{/Control}");
    expect(useUi.getState().dialog).toBe("export");
  });
});
