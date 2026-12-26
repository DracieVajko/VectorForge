import { describe, expect, it } from "vitest";

import { snap } from "./bounds";

const page = { x: 0, y: 0, width: 100, height: 100 };

describe("snap", () => {
  it("pulls a layer to the middle of the page when it is close", () => {
    const result = snap({ x: 38, y: 10.500, width: 20, height: 20 }, [page], 3);
    expect(result).toEqual({ dx: 2, dy: 0, x: 50, y: null });
  });

  it("does nothing when it is switched off or too far", () => {
    const moving = { x: 38, y: 10, width: 20, height: 20 };
    expect(snap(moving, [page], 0)).toEqual({ dx: 0, dy: 0, x: null, y: null });
    expect(snap(moving, [page], 1).x).toBeNull();
  });
});
