import { useWorkspace } from "../stores/workspace";
import AnnotationEditor from "../annotations/AnnotationEditor";

const COLORS = ["#111111", "#5b8cff", "#e5484d", "#30a46c", "#f76b15", "#8e4ec6", "#e2e8f0"];

function Arrow({ path }: { path: string }) {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d={path} />
    </svg>
  );
}

export default function InspectorPanel() {
  const selected = useWorkspace((s) => s.shapes.find((o) => o.id === s.selectedId) ?? null);
  const toggleVisibility = useWorkspace((s) => s.toggleVisibility);
  const toggleLock = useWorkspace((s) => s.toggleLock);
  const setColor = useWorkspace((s) => s.setColor);
  const moveShape = useWorkspace((s) => s.moveShape);

  return (
    <aside className="vf-inspector" aria-label="Inspector">
      <div className="vf-panel-head">
        <span className="vf-eyebrow">Inspector</span>
        <span className="vf-pill vf-pill-info">Editable</span>
      </div>

      {selected ? (
        <div className="vf-scroll flex flex-col gap-3.5 overflow-y-auto p-3 text-sm">
          <div className="vf-card px-3 py-2.5">
            <div className="vf-eyebrow">Selected layer</div>
            <div className="mt-0.5 text-[13px] font-semibold">{selected.name}</div>
            <div className="mt-0.5 text-[11px] text-[var(--vf-faint)]">
              {selected.method}
              {selected.points > 0 ? ` · ${selected.points} points` : ""} · {selected.color}
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              onClick={() => toggleVisibility(selected.id)}
              className="vf-btn flex-1 border-[var(--vf-border)]"
            >
              {selected.visible ? "Hide" : "Show"}
            </button>
            <button
              onClick={() => toggleLock(selected.id)}
              className="vf-btn flex-1 border-[var(--vf-border)]"
            >
              {selected.locked ? "Unlock" : "Lock"}
            </button>
          </div>

          <div>
            <div className="vf-eyebrow mb-1.5">Colour</div>
            <div className="flex flex-wrap gap-1.5">
              {COLORS.map((color) => (
                <button
                  key={color}
                  onClick={() => setColor(selected.id, color)}
                  className={`h-6 w-6 rounded-[7px] border-2 shadow-[inset_0_0_0_1px_rgba(255,255,255,0.18)] transition-transform hover:-translate-y-px ${
                    selected.color === color
                      ? "border-[var(--vf-accent)]"
                      : "border-transparent"
                  }`}
                  style={{ background: color }}
                  aria-label={`Set colour ${color}`}
                  title={`Set colour ${color}`}
                />
              ))}
            </div>
          </div>

          <div>
            <div className="vf-eyebrow mb-1.5">Offset</div>
            <div className="grid grid-cols-4 gap-1.5">
              <button
                onClick={() => moveShape(selected.id, -5, 0)}
                className="grid h-8 place-items-center rounded-lg border border-[var(--vf-border)] bg-[var(--vf-panel-2)] text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
                aria-label="Move left"
                title="Move left 5 px"
              >
                <Arrow path="M19 12H5M11 6l-6 6 6 6" />
              </button>
              <button
                onClick={() => moveShape(selected.id, 0, -5)}
                className="grid h-8 place-items-center rounded-lg border border-[var(--vf-border)] bg-[var(--vf-panel-2)] text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
                aria-label="Move up"
                title="Move up 5 px"
              >
                <Arrow path="M12 19V5M6 11l6-6 6 6" />
              </button>
              <button
                onClick={() => moveShape(selected.id, 0, 5)}
                className="grid h-8 place-items-center rounded-lg border border-[var(--vf-border)] bg-[var(--vf-panel-2)] text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
                aria-label="Move down"
                title="Move down 5 px"
              >
                <Arrow path="M12 5v14M6 13l6 6 6-6" />
              </button>
              <button
                onClick={() => moveShape(selected.id, 5, 0)}
                className="grid h-8 place-items-center rounded-lg border border-[var(--vf-border)] bg-[var(--vf-panel-2)] text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
                aria-label="Move right"
                title="Move right 5 px"
              >
                <Arrow path="M5 12h14M13 6l6 6-6 6" />
              </button>
            </div>
            <div className="mt-1.5 font-mono text-[10.5px] text-[var(--vf-faint)]">
              dx {Math.round(selected.dx)} · dy {Math.round(selected.dy)} px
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
