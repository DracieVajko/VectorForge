import { describe, expect, it } from "vitest";

import { boundsOfSvg } from "./bounds";

const wrap = (body: string, size = 100) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}">${body}</svg>`;

describe("boundsOfSvg", () => {
  it("reads a circle", () => {
    expect(boundsOfSvg(wrap('<circle cx="40" cy="50" r="10" />'))).toEqual({
      x: 30,
      y: 40,
      width: 20,
      height: 20,
    });
  });

  it("reads a path", () => {
    expect(boundsOfSvg(wrap('<path d="M 10 20 L 30 20 L 30 60 Z" />'))).toEqual({
      x: 10,
      y: 20,
      width: 20,
      height: 40,
    });
  });

  it("reads a polygon", () => {
    expect(boundsOfSvg(wrap('<polygon points="5,10 25,10 15,30" />'))).toEqual({
      x: 5,
      y: 10,
      width: 20,
      height: 20,
    });
  });

  it("returns null without geometry", () => {
    expect(boundsOfSvg(wrap("<g></g>"))).toBeNull();
  });

  it("does not treat an unrelated numeric attribute as geometry", () => {
    expect(boundsOfSvg(wrap('<g data-x="1" data-y="2"></g>'))).toBeNull();
  });
});
