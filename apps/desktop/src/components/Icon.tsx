/** Line icons on a 24-unit grid. Always beside a label or in a named button. */
const PATHS = {
  open: "M3 7V5a1 1 0 0 1 1-1h5l2 3h8a1 1 0 0 1 1 1v2M3 7v12h16l3-9H6l-3 9",
  save: "M5 4h11l4 4v12H4V5a1 1 0 0 1 1-1ZM8 4v5h7V4M8 20v-6h8v6",
  undo: "M9 14 4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3",
  redo: "m15 14 5-5-5-5M20 9H10a6 6 0 0 0 0 12h3",
  export: "M12 4v11M7 10l5 5 5-5M4 20h16",
  settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5v5M9 14.5v5",
  projects: "M4 4h7v7H4ZM13 4h7v7h-7ZM4 13h7v7H4ZM13 13h7v7h-7Z",
  batch: "M8 4h12v12M4 8h12v12H4Z",
  datasets: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3ZM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
  computer: "M3 5h18v11H3ZM8 20h8M12 16v4",
  close: "m6 6 12 12M18 6 6 18",
  more: "M5 12h.01M12 12h.01M19 12h.01",
  panel: "M4 5h16v14H4ZM14 5v14",
  eye: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12ZM12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5Z",
  hidden: "M4 4l16 16M9.5 5.900A9 9 0 0 1 12 5.500c6 0 9.500 6.500 9.500 6.500a16 16 0 0 1-3 3.700M6 7.700A16 16 0 0 0 2.500 12s3.500 6.500 9.500 6.500a9 9 0 0 0 4-.9",
  lock: "M6 11h12v9H6ZM8.500 11V8a3.500 3.500 0 0 1 7 0v3",
  unlock: "M6 11h12v9H6ZM8.500 11V8a3.500 3.500 0 0 1 6.700-1.400",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5",
  up: "m6 14 6-6 6 6",
  down: "m6 10 6 6 6-6",
  select: "m6 3 13 9-6 1.500L9.500 20Z",
  pan: "M8 12V6a1.500 1.500 0 0 1 3 0v5V4.500a1.500 1.500 0 0 1 3 0V11V6a1.500 1.500 0 0 1 3 0v8c0 4-2 7-5.500 7-3 0-4.300-1.500-7.500-7 1-1.500 2.500-1 4 1",
  zoom: "M10.500 4a6.500 6.500 0 1 0 0 13 6.500 6.500 0 0 0 0-13ZM15.500 15.500 21 21M8 10.500h5M10.500 8v5",
  rectangle: "M4 6h16v12H4Z",
  ellipse: "M12 5c5 0 9 3 9 7s-4 7-9 7-9-3-9-7 4-7 9-7Z",
  brush: "M20 4c-5 2-9 6-11 10l2 2c4-2 8-6 9-12ZM8 15c-2 0-3 1.500-3 3 0 1-1 2-2 2 4 1.500 8 0 8-3Z",
  text: "M5 7V5h14v2M12 5v14M9 19h6",
  eyedropper: "m13 7 4 4M4 20l1-4 8.500-8.500 3 3L8 19ZM15 5.500l1.500-1.500a2.100 2.100 0 0 1 3.500 3L18.500 9",
  measure: "m3 16 13-13 5 5L8 21ZM7 12l2 2M10 9l3 3M13 6l2 2",
  fit: "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5",
  picture: "M4 5h16v14H4ZM4 16l5-5 4 4 3-3 4 4M15.500 9h.01",
  check: "m5 12 5 5 9-10",
  warning: "M12 4 2.500 20h19ZM12 10v4M12 17h.01",
  wand: "M5 19 15 9M17 3v4M15 5h4M19 11v3M17.500 12.500h3M8 4v3M6.500 5.500h3",
  plus: "M12 5v14M5 12h14",
} as const;

export type IconName = keyof typeof PATHS;

export default function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg
      className="icon"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={name === "more" ? 3 : 1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
