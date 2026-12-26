import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import { useWorkspace, type Tool } from "../stores/workspace";
import { artwork } from "../test/artwork";
import VectorCanvas from "./VectorCanvas";

const state = () => useWorkspace.getState();

function drag(tool: Tool, from: [number, number], to: [number, number]) {
  act(() => state().setTool(tool));
  const area = screen.getByRole("application");
  fireEvent.pointerDown(area, { button: 0, clientX: from[0], clientY: from[1] });
  fireEvent.pointerMove(area, { clientX: to[0], clientY: to[1] });
  fireEvent.pointerUp(area);
}

beforeEach(() => {
  state().load(artwork(), null);
  state().setViewport({ zoom: 1, x: 0, y: 0 });
  render(<VectorCanvas />);
});

describe("VectorCanvas", () => {
  it.each(["rectangle", "ellipse", "brush"] as const)("draws with the %s", (tool) => {
    drag(tool, [10, 10], [40, 30]);
    const added = state().artwork!.shapes[1];
    expect(added.svg).toContain({ rectangle: "<rect", ellipse: "<ellipse", brush: "<path" }[tool]);
    act(() => state().undo());
    expect(state().artwork!.shapes).toHaveLength(1);
  });

  it("selects and moves a layer as one undo step", () => {
    drag("select", [5, 5], [25, 15]);
    expect(state().artwork!.shapes[0]).toMatchObject({ dx: 20, dy: 10 });
    expect(state().past).toHaveLength(1);
  });

  it("keeps the pan tool after a drag", () => {
    drag("pan", [0, 0], [12, 8]);
    expect(state().viewport).toMatchObject({ x: 12, y: 8 });
    expect(state().tool).toBe("pan");
  });

  it("does not touch a locked layer", () => {
    act(() => state().update("a", { locked: true }));
    drag("select", [5, 5], [25, 15]);
    expect(state().artwork!.shapes[0].dx).toBe(0);
  });

  it("measures without changing the artwork", () => {
    const before = state().artwork;
    act(() => state().setTool("measure"));
    const area = screen.getByRole("application");
    fireEvent.pointerDown(area, { button: 0, clientX: 0, clientY: 0 });
    fireEvent.pointerMove(area, { clientX: 30, clientY: 40 });
    expect(screen.getByText(/50 px/)).toBeInTheDocument();
    fireEvent.pointerUp(area);
    expect(state().artwork).toBe(before);
  });
});
