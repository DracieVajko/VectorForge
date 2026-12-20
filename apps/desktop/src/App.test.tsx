import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { checkSidecarHealth } from "./services/api";
import { useWorkspace } from "./stores/workspace";
import { useUi } from "./stores/ui";

vi.mock("./services/api", () => ({
  checkSidecarHealth: vi.fn(),
}));

const health = vi.mocked(checkSidecarHealth);

beforeEach(() => {
  health.mockResolvedValue({ status: "ok" } as never);
  useWorkspace.getState().clear();
  useWorkspace.getState().setMode("guided");
  useUi.setState({ activeDialog: null, projectName: "Untitled project" });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("App shell", () => {
  it("shows the workspace panels and reports the engine as connected", async () => {
    render(<App />);
    expect(screen.getByText("VECTORFORGE")).toBeInTheDocument();
    expect(screen.getByText("Layers")).toBeInTheDocument();
    expect(screen.getByText("Inspector")).toBeInTheDocument();
    expect(await screen.findByText(/Engine connected/)).toBeInTheDocument();
  });

  it("switches workflow mode with pressed state", async () => {
    render(<App />);
    const guided = screen.getByRole("button", { name: "guided" });
    const expert = screen.getByRole("button", { name: "expert" });
    expect(guided).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(expert);
    expect(expert).toHaveAttribute("aria-pressed", "true");
    expect(guided).toHaveAttribute("aria-pressed", "false");
    expect(useWorkspace.getState().mode).toBe("expert");
  });

  it("opens Settings from the top bar and closes it with Escape", async () => {
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Settings" }));
    const dialog = screen.getByRole("dialog", { name: "Settings" });
    await waitFor(() => expect(dialog).toBeInTheDocument());
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Settings" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Settings" })).toHaveFocus();
  });
});
