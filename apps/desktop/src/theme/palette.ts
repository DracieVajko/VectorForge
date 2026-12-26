/** Colours of both themes. `palette.test.ts` checks their contrast. */

export type ThemeName = "light" | "dark";
export type AccentName = "green" | "blue" | "violet" | "orange";

interface Palette {
  bg: string;
  panel: string;
  raised: string;
  line: string;
  /** Outline of inputs and switches: visible at 3:1. */
  control: string;
  text: string;
  muted: string;
  desk: string;
  success: string;
  warn: string;
  danger: string;
}

export const PALETTES: Record<ThemeName, Palette> = {
  light: {
    bg: "#eef0ec",
    panel: "#fbfcfa",
    raised: "#e9ece6",
    line: "#d2d7cd",
    control: "#737c71",
    text: "#1a1e1a",
    muted: "#4f584e",
    desk: "#dce0d8",
    success: "#1a663f",
    warn: "#7d4b06",
    danger: "#ad2a1f",
  },
  dark: {
    bg: "#121513",
    panel: "#1a1e1b",
    raised: "#262c28",
    line: "#353d37",
    control: "#849087",
    text: "#edf2ed",
    muted: "#adb8af",
    desk: "#0d0f0e",
    success: "#7ed4a5",
    warn: "#f0c266",
    danger: "#ff9f95",
  },
};

/** `accent` is a button colour, `on` the text on it. */
export const ACCENTS: Record<ThemeName, Record<AccentName, { accent: string; on: string }>> = {
  light: {
    green: { accent: "#1b6844", on: "#ffffff" },
    blue: { accent: "#1d5bb5", on: "#ffffff" },
    violet: { accent: "#6a3fb0", on: "#ffffff" },
    orange: { accent: "#9f420c", on: "#ffffff" },
  },
  dark: {
    green: { accent: "#7dd3a4", on: "#0b1f15" },
    blue: { accent: "#93bbff", on: "#0a1830" },
    violet: { accent: "#c8abff", on: "#1d1036" },
    orange: { accent: "#ffb27d", on: "#2c1303" },
  },
};

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const value = parseInt(hex.slice(at, at + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
}
