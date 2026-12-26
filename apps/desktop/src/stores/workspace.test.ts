import { beforeEach, describe, expect, it } from "vitest";

import { artwork, shape } from "../test/artwork";
import { recolor, useWorkspace } from "./workspace";

const state = () => useWorkspace.getState();

beforeEach(() => state().load(artwork(shape(), shape({ id: "b" })), null));

describe("workspace", () => {
  it("recolours fills, strokes and gradients but not empty paint", () => {
    const svg = '<path fill="url(#g)" stroke="none"/><path fill="none" stroke="#111111" stroke-width="2"/>';
    expect(recolor(svg, "#00ff00")).toBe(
      '<path fill="#00ff00" stroke="none"/><path fill="none" stroke="#00ff00" stroke-width="2"/>',
    );
  });

  it("undoes and redoes a removed layer", () => {
    state().select("b");
    state().remove("b");
    expect(state().selectedId).toBeNull();
    state().undo();
    expect(state().artwork!.shapes).toHaveLength(2);
    state().redo();
    expect(state().artwork!.shapes).toHaveLength(1);
  });

  it("joins small steps of one action", () => {
    state().update("a", { dx: 1 }, "move-1");
    state().update("a", { dx: 2 }, "move-1");
    state().update("a", { dx: 3 }, "move-2");
    expect(state().past).toHaveLength(2);
  });

  it("changes the order only inside the list", () => {
    state().reorder("a", 1);
    expect(state().artwork!.shapes.map(({ id }) => id)).toEqual(["b", "a"]);
    state().reorder("a", 1);
    expect(state().past).toHaveLength(1);
  });

  it("zooms around the pointer", () => {
    state().setViewport({ zoom: 1, x: 0, y: 0 });
    state().zoomBy(2, { x: 50, y: 20 });
    expect(state().viewport).toEqual({ zoom: 2, x: -50, y: -20 });
  });
});
