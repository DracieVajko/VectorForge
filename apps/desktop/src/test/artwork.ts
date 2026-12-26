import type { Artwork, Shape } from "../stores/workspace";

export function shape(overrides: Partial<Shape> = {}): Shape {
  return {
    id: "a",
    name: "Red square",
    method: "path",
    points: 4,
    svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path d="M 0 0 L 10 10" fill="#ff0000"/></svg>',
    visible: true,
    locked: false,
    dx: 0,
    dy: 0,
    color: "#ff0000",
    ...overrides,
  };
}

export function artwork(...shapes: Shape[]): Artwork {
  return { width: 100, height: 100, shapes: shapes.length ? shapes : [shape()], notes: [] };
}

export const SOURCE = { image: "data:image/png;base64,AAAA", width: 100, height: 100 };
