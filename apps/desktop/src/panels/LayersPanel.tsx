import { useWorkspace } from "../stores/workspace";

/** Layer list. Each row maps to one real shape on the canvas. */
export default function LayersPanel() {
  const shapes = useWorkspace((s) => s.shapes);
  const selectedId = useWorkspace((s) => s.selectedId);
  const select = useWorkspace((s) => s.select);
  const toggleLock = useWorkspace((s) => s.toggleLock);
  const toggleVisibility = useWorkspace((s) => s.toggleVisibility);

  const hidden = shapes.filter((s) => !s.visible).length;

  return (
    <aside className="flex w-60 shrink-0 flex-col border-r border-[var(--vf-border)] bg-[var(--vf-panel)]">
      <div className="flex items-center justify-between border-b border-[var(--vf-border)] px-3 py-2">
        <span className="text-xs font-medium uppercase tracking-wider text-[var(--vf-muted)]">
          Layers
        </span>
        <span className="text-xs tabular-nums text-[var(--vf-muted)]">
          {shapes.length - hidden}/{shapes.length}
        </span>
      </div>

      <ul className="min-h-0 flex-1 overflow-y-auto p-1">
        {shapes.map((shape) => (
          <li key={shape.id}>
            <div
              className={`flex w-full items-center justify-between rounded px-2 py-1.5 text-sm ${
                selectedId === shape.id
                  ? "bg-[var(--vf-accent)]/20 text-[var(--vf-text)]"
                  : "hover:bg-white/5"
              }`}
            >
              <button
                onClick={() => select(shape.id)}
                className={`flex min-w-0 flex-1 items-center gap-2 text-left ${
                  shape.visible ? "" : "opacity-40"
                }`}
                title={`${shape.name} · ${shape.method}${shape.points ? ` · ${shape.points} points` : ""}`}
              >
                <span
                  className="h-2.5 w-2.5 shrink-0 rounded-full border"
                  style={{ borderColor: shape.color, background: shape.visible ? shape.color : "transparent" }}
                />
                <span className="truncate">{shape.name}</span>
              </button>

              <span className="ml-1 flex shrink-0 items-center gap-1">
                <button
                  onClick={() => toggleVisibility(shape.id)}
                  className="rounded px-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
                  aria-label={shape.visible ? `Hide ${shape.name}` : `Show ${shape.name}`}
                  title={shape.visible ? "Hide layer" : "Show layer"}
                >
                  {shape.visible ? "◉" : "○"}
                </button>
                <button
                  onClick={() => toggleLock(shape.id)}
                  className="rounded px-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
                  aria-label={shape.locked ? `Unlock ${shape.name}` : `Lock ${shape.name}`}
                  title={shape.locked ? "Unlock layer" : "Lock layer"}
                >
                  {shape.locked ? "🔒" : "🔓"}
                </button>
              </span>
            </div>
          </li>
        ))}

        {shapes.length === 0 && (
          <li className="px-2 py-4 text-sm text-[var(--vf-muted)]">
            No layers yet. Import an image or an SVG.
          </li>
        )}
      </ul>
    </aside>
  );
}
