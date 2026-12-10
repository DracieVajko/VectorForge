import { describe, expect, it } from "vitest";

import type { Shape } from "../stores/workspace";
import { composeScene } from "./scene";

function shape(overrides: Partial<Shape> = {}): Shape {
  return {
    id: "shape-1",
    name: "Shape",
    method: "path",
    points: 1,
    svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path d="M 0 0 L 10 10" fill="#ff0000"/></svg>',
    visible: true,
    locked: false,
    dx: 0,
    dy: 0,
    color: "#ff0000",
    ...overrides,
  };
}

describe("composeScene", () => {
  it("includes visible layers with their offsets", () => {
    const svg = composeScene([shape({ dx: 5, dy: 7 })], 100, 100);
    expect(svg).toContain('transform="translate(5 7)"');
    expect(svg).toContain("M 0 0 L 10 10");
  });

  it("omits hidden layers", () => {
    const svg = composeScene(
      [shape({ id: "a" }), shape({ id: "b", visible: false, svg: '<svg xmlns="http://www.w3.org/2000/svg"><path d="M 9 9 L 9 9"/></svg>' })],
      100,
      100,
    );
    expect(svg).toContain("M 0 0 L 10 10");
    expect(svg).not.toContain("M 9 9");
  });

  it("keeps the edited fill from the layer markup", () => {
    const svg = composeScene(
      [shape({ svg: '<svg xmlns="http://www.w3.org/2000/svg"><path d="M 0 0 L 1 1" fill="#00ff00"/></svg>' })],
      10,
      10,
    );
    expect(svg).toContain('fill="#00ff00"');
  });

  it("carries root paint onto the group for outline layers", () => {
    const svg = composeScene(
      [
        shape({
          svg: '<svg xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#111111" stroke-width="1.5"><path d="M 0 0 L 1 1"/></svg>',
        }),
      ],
      10,
      10,
    );
    expect(svg).toContain('stroke="#111111"');
    expect(svg).toContain('stroke-width="1.5"');
  });
});
