import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import LayersPanel from "./LayersPanel";
import { useWorkspace } from "../stores/workspace";

beforeEach(() => {
  useWorkspace.getState().clear();
});

afterEach(() => {
  cleanup();
});

describe("LayersPanel", () => {
  it("lists every layer with its visible count", () => {
    render(<LayersPanel />);
    expect(screen.getByText("Layers")).toBeInTheDocument();
    expect(screen.getByText("3/3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Outer circle" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Inner triangle" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Wordmark" })).toBeInTheDocument();
  });

  it("selects a layer from the list", async () => {
    render(<LayersPanel />);
    await userEvent.click(screen.getByRole("button", { name: "Wordmark" }));
    expect(useWorkspace.getState().selectedId).toBe("demo-wordmark");
  });

  it("toggles visibility and lock without touching the other layers", async () => {
    render(<LayersPanel />);
    await userEvent.click(screen.getByRole("button", { name: "Hide Outer circle" }));
    expect(useWorkspace.getState().shapes.find((s) => s.id === "demo-circle")?.visible).toBe(false);
    expect(screen.getByText("2/3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show Outer circle" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Unlock Wordmark" }));
    expect(useWorkspace.getState().shapes.find((s) => s.id === "demo-wordmark")?.locked).toBe(false);
    expect(screen.getByRole("button", { name: "Lock Wordmark" })).toBeInTheDocument();
  });
});
