import { expect, it } from "vitest";

import { brush, rectangle, text } from "./draw";

const pen = { color: "#123456", width: 4, fontSize: 20 };

it("draws in any direction", () => {
  expect(rectangle({ x: 30, y: 40 }, { x: 10, y: 10 }, pen)).toContain('x="10" y="10" width="20" height="30"');
  expect(brush([{ x: 1, y: 1 }], pen)).toContain("M1 1h0.01");
});

it("writes text as text, not as markup", () => {
  expect(text({ x: 0, y: 0 }, "<script>&", pen)).toContain("&lt;script&gt;&amp;");
});
