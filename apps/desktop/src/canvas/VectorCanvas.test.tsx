import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import VectorCanvas from "./VectorCanvas";
import { useWorkspace } from "../stores/workspace";
import { useToast } from "../stores/toast";

vi.mock("../services/api", () => ({
  reconstructImage: vi.fn(),
}));

beforeEach(() => {
  useWorkspace.getState().clear();
  useWorkspace.getState().setTool("select");
  useWorkspace.setState({ mode: "guided" });
  useToast.getState().clear();
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("VectorCanvas tools", () => {
  it("offers the full drawing tool rail and activates a tool on click", async () => {
    render(<VectorCanvas />);
    for (const name of [
      "Select",
      "Node editor",
      "Pen",
      "Brush",
      "Lasso",
      "Shape",
      "Text",
      "Eyedropper",
      "Zoom",
      "Measure",
      "Move",
      "Pan",
    ]) {
      expect(screen.getByRole("button", { name })).toBeInTheDocument();
    }
    const pen = screen.getByRole("button", { name: "Pen" });
    await userEvent.click(pen);
    expect(pen).toHaveAttribute("aria-pressed", "true");
    expect(useWorkspace.getState().tool).toBe("pen");
    expect(screen.getByText("Click to add anchors · drag for Bézier handles")).toBeInTheDocument();
    expect(useToast.getState().message).toBe("Tool: Pen");
  });

  it("switches tools with keyboard shortcuts", async () => {
    render(<VectorCanvas />);
    await userEvent.keyboard("b");
    expect(useWorkspace.getState().tool).toBe("brush");
    expect(screen.getByRole("button", { name: "Brush" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.keyboard("v");
    expect(useWorkspace.getState().tool).toBe("select");
  });

  it("ignores shortcuts while typing in an input", async () => {
    render(<VectorCanvas />);
    const input = screen.getByRole("spinbutton");
    await userEvent.click(input);
    await userEvent.keyboard("b");
    expect(useWorkspace.getState().tool).toBe("select");
  });
});
