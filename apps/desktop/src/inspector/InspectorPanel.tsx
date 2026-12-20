import { useWorkspace } from "../stores/workspace";
import AnnotationEditor from "../annotations/AnnotationEditor";

const COLORS = ["#111111", "#5b8cff", "#e5484d", "#30a46c", "#f76b15", "#8e4ec6"];

export default function InspectorPanel() {
  const selected = useWorkspace((s) => s.shapes.find((o) => o.id === s.selectedId) ?? null);
  const toggleVisibility = useWorkspace((s) => s.toggleVisibility);
  const toggleLock = useWorkspace((s) => s.toggleLock);
  const setColor = useWorkspace((s) => s.setColor);
  const moveShape = useWorkspace((s) => s.moveShape);

  return (
    <aside className="flex w-72 shrink-0 flex-col overflow-y-auto border-l border-[var(--vf-border)] bg-[var(--vf-panel)]">
      <div className="border-b border-[var(--vf-border)] px-3 py-2 text-xs font-medium uppercase tracking-wider text-[var(--vf-muted)]">
        Inspector
      </div>

      {selected ? (
        <div className="space-y-4 p-3 text-sm">
          <div>
            <div className="text-[var(--vf-muted)]">Selected layer</div>
            <div className="font-medium">{selected.name}</div>
            <div className="text-xs text-[var(--vf-muted)]">
              {selected.method}
              {selected.points > 0 ? ` · ${selected.points} points` : ""}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => toggleVisibility(selected.id)}
              className="flex-1 rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
            >
              {selected.visible ? "Hide" : "Show"}
            </button>
            <button
              onClick={() => toggleLock(selected.id)}
              className="flex-1 rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
            >
              {selected.locked ? "Unlock" : "Lock"}
            </button>
          </div>

          <div className="space-y-1">
            <div className="text-xs font-medium uppercase tracking-wider text-[var(--vf-muted)]">
              Colour
            </div>
            <div className="flex gap-1">
              {COLORS.map((color) => (
                <button
                  key={color}
                  onClick={() => setColor(selected.id, color)}
                  className={`h-6 w-6 rounded border ${
                    selected.color === color ? "border-[var(--vf-accent)]" : "border-[var(--vf-border)]"
                  }`}
                  style={{ background: color }}
                  aria-label={`Set colour ${color}`}
                />
              ))}
            </div>
          </div>

          <div className="space-y-1">
            <div className="text-xs font-medium uppercase tracking-wider text-[var(--vf-muted)]">
              Offset
            </div>
            <div className="grid grid-cols-4 gap-1">
              <button onClick={() => moveShape(selected.id, -5, 0)} className="rounded border border-[var(--vf-border)] py-1 text-xs" aria-label="Move left">←</button>
              <button onClick={() => moveShape(selected.id, 0, -5)} className="rounded border border-[var(--vf-border)] py-1 text-xs" aria-label="Move up">↑</button>
              <button onClick={() => moveShape(selected.id, 0, 5)} className="rounded border border-[var(--vf-border)] py-1 text-xs" aria-label="Move down">↓</button>
              <button onClick={() => moveShape(selected.id, 5, 0)} className="rounded border border-[var(--vf-border)] py-1 text-xs" aria-label="Move right">→</button>
            </div>
            <div className="text-xs text-[var(--vf-muted)]">
              {Math.round(selected.dx)}, {Math.round(selected.dy)}
            </div>
          </div>

          <AnnotationEditor />
        </div>
      ) : (
        <div className="p-3 text-sm text-[var(--vf-muted)]">No layer selected.</div>
      )}
    </aside>
  );
}
