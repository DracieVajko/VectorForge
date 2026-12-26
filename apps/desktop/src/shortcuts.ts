import { TOOLS } from "./canvas/tools";
import { saveNow } from "./stores/project";
import { useUi } from "./stores/ui";
import { useWorkspace } from "./stores/workspace";

const ARROWS: Record<string, [number, number]> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
};

const typing = (target: EventTarget | null) =>
  target instanceof HTMLElement && target.closest("input, textarea, select") !== null;

/** Keyboard shortcuts of the workspace; silent while a dialog is open. */
export function handleKey(event: KeyboardEvent, openPicker: () => void): void {
  const ui = useUi.getState();
  if (ui.dialog || ui.question || event.altKey) return;
  const workspace = useWorkspace.getState();
  const key = event.key.toLowerCase();

  if (event.ctrlKey || event.metaKey) {
    if (typing(event.target) && (key === "z" || key === "y")) return;
    const action = {
      o: openPicker,
      s: () => workspace.artwork && void saveNow(),
      e: () => workspace.artwork && ui.open("export"),
      z: event.shiftKey ? workspace.redo : workspace.undo,
      y: workspace.redo,
      ",": () => ui.open("settings"),
    }[key];
    if (action) {
      event.preventDefault();
      action();
    }
    return;
  }
  if (typing(event.target) || (!workspace.artwork && !workspace.source)) return;

  if (key === "0") return workspace.fit();
  if (key === "escape") return workspace.select(null);
  if (!workspace.artwork || workspace.showSource) return;
  const tool = TOOLS.find((candidate) => candidate.key.toLowerCase() === key);
  if (tool) return workspace.setTool(tool.id);

  const shape = workspace.artwork.shapes.find(({ id }) => id === workspace.selectedId);
  if (!shape || shape.locked) return;
  if (event.key === "Delete" || event.key === "Backspace") {
    workspace.remove(shape.id);
    return;
  }
  const arrow = ARROWS[event.key];
  if (arrow && event.target instanceof Element && event.target.id === "canvas") {
    event.preventDefault();
    const step = event.shiftKey ? 10 : 1;
    workspace.update(
      shape.id,
      { dx: shape.dx + arrow[0] * step, dy: shape.dy + arrow[1] * step },
      "nudge",
    );
  }
}
