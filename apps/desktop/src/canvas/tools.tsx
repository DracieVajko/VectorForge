import type { ReactNode } from "react";
import type { Tool } from "../stores/workspace";

export interface ToolDef {
  id: Tool;
  label: string;
  shortcut: string;
  hint: string;
  icon: ReactNode;
}

function Glyph({ children }: { children: ReactNode }) {
  return (
    <svg
      width="15"
      height="15"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

/** Every editor tool shown in the floating rail, with its keyboard shortcut. */
export const TOOL_DEFS: ToolDef[] = [
  {
    id: "select",
    label: "Select",
    shortcut: "V",
    hint: "Drag to marquee · Shift to add to selection",
    icon: (
      <Glyph>
        <path d="m5 3 14 7-6 2-2 6-6-15Z" />
      </Glyph>
    ),
  },
  {
    id: "node",
    label: "Node editor",
    shortcut: "N",
    hint: "Click a path to edit its anchor points and handles",
    icon: (
      <Glyph>
        <circle cx="6" cy="6" r="2" />
        <circle cx="18" cy="18" r="2" />
        <path d="M8 6h4a2 2 0 0 1 2 2v8" />
        <path d="M4 12h4" />
      </Glyph>
    ),
  },
  {
    id: "pen",
    label: "Pen",
    shortcut: "P",
    hint: "Click to add anchors · drag for Bézier handles",
    icon: (
      <Glyph>
        <path d="m12 3 6 6-9 9-4 1 1-4 9-9Z" />
        <path d="m14 5 4 4" />
      </Glyph>
    ),
  },
  {
    id: "brush",
    label: "Brush",
    shortcut: "B",
    hint: "Paint freehand strokes with pressure-aware smoothing",
    icon: (
      <Glyph>
        <path d="M4 20c3 0 5-1 5-4" />
        <path d="m14 4 6 6-8 8-4-4 6-10Z" />
      </Glyph>
    ),
  },
  {
    id: "lasso",
    label: "Lasso",
    shortcut: "L",
    hint: "Draw around shapes to select them together",
    icon: (
      <Glyph>
        <path d="M7 4c5 0 9 3 9 7s-4 6-8 6-5-2-5-4c0-3 5-3 7-4" />
        <path d="M8 17c-1 2-2 3-3 3" />
      </Glyph>
    ),
  },
  {
    id: "shape",
    label: "Shape",
    shortcut: "R",
    hint: "Drag to draw a rect, ellipse or polygon",
    icon: (
      <Glyph>
        <rect x="4" y="4" width="9" height="9" rx="2" />
        <circle cx="15" cy="15" r="5" />
      </Glyph>
    ),
  },
  {
    id: "text",
    label: "Text",
    shortcut: "T",
    hint: "Click to place editable live text",
    icon: (
      <Glyph>
        <path d="M5 5h14M12 5v14M9 19h6" />
      </Glyph>
    ),
  },
  {
    id: "eyedropper",
    label: "Eyedropper",
    shortcut: "I",
    hint: "Pick any colour from the artwork or palette",
    icon: (
      <Glyph>
        <path d="m14 4 6 6" />
        <path d="m17 7-9 9-3 4 4-3 9-9" />
        <path d="m12 8 4 4" />
      </Glyph>
    ),
  },
  {
    id: "zoom",
    label: "Zoom",
    shortcut: "Z",
    hint: "Click to zoom in · Alt-click to zoom out",
    icon: (
      <Glyph>
        <circle cx="11" cy="11" r="7" />
        <path d="m20 20-3.5-3.5M8 11h6M11 8v6" />
      </Glyph>
    ),
  },
  {
    id: "measure",
    label: "Measure",
    shortcut: "U",
    hint: "Drag to measure distance and angle",
    icon: (
      <Glyph>
        <path d="m4 20 16-16" />
        <path d="m7 17 2 2M10 14l2 2M13 11l2 2M16 8l2 2" />
      </Glyph>
    ),
  },
  {
    id: "move",
    label: "Move",
    shortcut: "M",
    hint: "Drag selected layers to reposition them",
    icon: (
      <Glyph>
        <path d="M12 2v20M2 12h20" />
        <path d="m8 6 4-4 4 4M8 18l4 4 4-4M6 8l-4 4 4 4M18 8l4 4-4 4" />
      </Glyph>
    ),
  },
  {
    id: "pan",
    label: "Pan",
    shortcut: "H",
    hint: "Drag to pan around the canvas",
    icon: (
      <Glyph>
        <path d="M8 11V5a2 2 0 0 1 4 0v5" />
        <path d="M12 10V4a2 2 0 0 1 4 0v6" />
        <path d="M16 10V6a2 2 0 0 1 4 0v8a7 7 0 0 1-7 7h-1a7 7 0 0 1-6-3l-3-4a2 2 0 0 1 3-2l2 2" />
      </Glyph>
    ),
  },
];
