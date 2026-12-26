import { describe, expect, it } from "vitest";

import { artworkFromSvg, sanitizeSvgMarkup } from "./svgImport";

const open = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 50 40">';
const name = (tag: string, n: number) => `${tag} ${n}`;

describe("sanitizeSvgMarkup", () => {
  it.each([
    ["script", "<script>alert(1)</script>"],
    ["event handler", '<rect onload="alert(1)" width="1" height="1"/>'],
    ["foreignObject", "<foreignObject><iframe/></foreignObject>"],
    ["outside link", '<use xlink:href="https://example.com/x.svg#a"/>'],
    ["javascript link", '<a href="java&#10;script:alert(1)"><rect/></a>'],
    ["outside paint", '<rect fill="url(https://example.com/a)" width="1" height="1"/>'],
    ["animation", '<animate attributeName="href" values="javascript:alert(1)"/>'],
    ["style rule", "<style>@import 'https://example.com/a.css';</style>"],
  ])("removes %s", (_, body) => {
    const clean = sanitizeSvgMarkup(`${open}${body}</svg>`);
    expect(clean).not.toMatch(/alert|example\.com|iframe|script|onload|<style/i);
  });

  it("refuses what is not SVG", () => {
    expect(() => sanitizeSvgMarkup("<html/>")).toThrow();
    expect(() => sanitizeSvgMarkup("<svg")).toThrow();
  });
});

describe("artworkFromSvg", () => {
  it("makes one layer per element and keeps the colours of a style attribute", () => {
    const art = artworkFromSvg(
      `${open}<g fill="#112233"><rect id="Box" width="5" height="5"/><circle r="3" style="fill:#aabbcc;x:url(y)"/></g></svg>`,
      name,
    );
    expect([art.width, art.height]).toEqual([50, 40]);
    expect(art.shapes.map((shape) => shape.name)).toEqual(["Box", "circle 2"]);
    expect(art.shapes[0].svg).toContain('<g fill="#112233">');
    expect(art.shapes[1].color).toBe("#aabbcc");
  });

  it("says when there is nothing to draw", () => {
    expect(() => artworkFromSvg(`${open}<title>x</title></svg>`, name)).toThrow("svg_empty");
  });
});
