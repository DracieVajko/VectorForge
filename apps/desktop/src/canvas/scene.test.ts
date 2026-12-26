import { describe, expect, it } from "vitest";

import { artwork, shape } from "../test/artwork";
import { composeScene } from "./scene";

describe("composeScene", () => {
  it("includes visible layers with their offsets and leaves hidden ones out", () => {
    const hidden = shape({
      id: "b",
      visible: false,
      svg: '<svg xmlns="http://www.w3.org/2000/svg"><path d="M 9 9 L 9 9"/></svg>',
    });
    const svg = composeScene(artwork(shape({ dx: 5, dy: 7 }), hidden));
    expect(svg).toContain('transform="translate(5 7)"');
    expect(svg).toContain('fill="#ff0000"');
    expect(svg).not.toContain("M 9 9");
  });

  it("carries root paint onto the group for outline layers", () => {
    const svg = composeScene(
      artwork(
        shape({
          svg: '<svg xmlns="http://www.w3.org/2000/svg" fill="none" stroke="#111111" stroke-width="1.5"><circle r="4"/></svg>',
        }),
      ),
    );
    expect(svg).toContain('<g fill="none" stroke="#111111" stroke-width="1.5"><circle r="4"/>');
  });
});
