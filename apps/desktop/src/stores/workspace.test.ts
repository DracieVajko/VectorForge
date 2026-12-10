import { beforeEach, describe, expect, it } from "vitest";

import { useWorkspace, type Shape } from "./workspace";

function shape(overrides: Partial<Shape> = {}): Shape {
  return {
    id: "a",
    name: "A",
    method: "colour",
    points: 1,
    svg: '<svg xmlns="http://www.w3.org/2000/svg"><path d="M 0 0 L 1 1" fill="#ff0000"/></svg>',
    visible: true,
    locked: false,
    dx: 0,
    dy: 0,
    color: "#ff0000",
    ...overrides,
  };
}

beforeEach(() => {
  useWorkspace.setState({ shapes: [], selectedId: null, canvas: null });
});

describe("workspace store", () => {
  it("recolours a filled layer", () => {
    useWorkspace.getState().setShapes([shape()], 10, 10);
    useWorkspace.getState().setColor("a", "#00ff00");
    const updated = useWorkspace.getState().shapes[0];
    expect(updated.color).toBe("#00ff00");
    expect(updated.svg).toContain('fill="#00ff00"');
  });

  it("recolours a stroked layer without adding a fill", () => {
    useWorkspace.getState().setShapes(
      [
        shape({
          svg: '<svg xmlns="http://www.w3.org/2000/svg"><path d="M 0 0 L 1 1" fill="none" stroke="#111111"/></svg>',
        }),
      ],
      10,
      10,
    );
    useWorkspace.getState().setColor("a", "#0000ff");
    const svg = useWorkspace.getState().shapes[0].svg;
    expect(svg).toContain('stroke="#0000ff"');
    expect(svg).toContain('fill="none"');
  });

  it("selects the first unlocked layer, not a locked background", () => {
    useWorkspace.getState().setShapes(
      [shape({ id: "background", locked: true }), shape({ id: "art" })],
      10,
      10,
    );
    expect(useWorkspace.getState().selectedId).toBe("art");
  });
});
