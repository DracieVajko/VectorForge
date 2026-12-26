# 10 — Brand and Design Manual Generator

> Design document from the start of the project. Parts of it were not built; see [what works today](README.md).

## 1. Goal

Generate a useful, visually consistent brand/design manual from approved project data. The manual must be based on actual vector geometry and confirmed brand information, not invented claims.

## 2. Inputs

- Approved primary logo.
- Secondary and responsive logo variants.
- Icon-only and wordmark variants.
- Color palette.
- Font choices and fallback fonts.
- Artboard geometry and construction rules.
- User-provided brand name, description and tone.
- User-approved safe area and minimum size.
- Optional approved mockups and imagery.

## 3. Sections

1. Cover and brand overview.
2. Logo family.
3. Primary logo.
4. Logo construction grid.
5. Clear space / exclusion zone.
6. Minimum size.
7. Color palette with HEX, RGB and selected CMYK profile.
8. Typography and hierarchy.
9. Logo variants.
10. Positive/negative versions.
11. Background usage.
12. Correct and incorrect usage.
13. Supporting graphics and iconography.
14. Example applications.
15. Export and production specifications.

## 4. Geometry-derived construction

The engine can propose a base unit and grid from the geometry. Example values such as logo width `16X`, height `12X` or safe area `2X` are illustrative only. Real values must be computed from the selected construction logic and approved by the user.

Do not invent circles or golden-ratio constructions just to make a logo look mathematically designed. Only show construction geometry that is actually present or deliberately adopted.

## 5. Color handling

- Extract source colors.
- Consolidate near-duplicate colors only with user approval.
- Provide HEX and RGB.
- CMYK conversion requires a selected ICC profile.
- Pantone references must be verified against a legitimate current reference/library; do not fabricate Pantone matches.
- Include contrast checks for relevant foreground/background combinations.

## 6. Typography

- OCR text.
- Detect likely font characteristics.
- Search installed fonts or a user-approved font catalog.
- Show alternatives with confidence.
- Do not claim exact font identification without evidence.
- Keep live text in SVG when possible; store outlined fallback and source text metadata.

## 7. Output

Initial release:
- PDF.
- HTML preview.

Later:
- PPTX.
- Markdown.
- SVG diagrams.

PDF should be generated from structured layout components and vector diagrams. User must be able to edit generated copy and approve the final document.

## 8. Truth labels

Every manual fact is classified:
- User-confirmed.
- Computed from geometry.
- Detected with confidence.
- Suggested by AI.
- Unknown / needs user input.

No invented brand history, mission, audience or legal claims.
