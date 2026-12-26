import type { IconName } from "../components/Icon";
import type { Tool } from "../stores/workspace";

export const TOOLS: readonly { id: Tool; icon: IconName; key: string }[] = [
  { id: "select", icon: "select", key: "V" },
  { id: "pan", icon: "pan", key: "H" },
  { id: "zoom", icon: "zoom", key: "Z" },
  { id: "rectangle", icon: "rectangle", key: "R" },
  { id: "ellipse", icon: "ellipse", key: "E" },
  { id: "brush", icon: "brush", key: "B" },
  { id: "text", icon: "text", key: "T" },
  { id: "eyedropper", icon: "eyedropper", key: "I" },
  { id: "measure", icon: "measure", key: "M" },
];
