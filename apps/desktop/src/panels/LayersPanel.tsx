import { useWorkspace } from "../stores/workspace";

export default function LayersPanel() {
  const objects = useWorkspace((s) => s.objects);
  const selectedId = useWorkspace((s) => s.selectedId);
  const select = useWorkspace((s) => s.select);
  const toggleLock = useWorkspace((s) => s.toggleLock);
  const toggleVisibility = useWorkspace((s) => s.toggleVisibility);

  return (
    <aside className="w-60 shrink-0 border-r border-[var(--vf-border)] bg-[var(--vf-panel)]">
      <div className="border-b border-[var(--vf-border)] px-3 py-2 text-xs font-medium uppercase tracking-wider text-[var(--vf-muted)]">
        Layers
      </div>
      <ul className="p-1">
        {objects.map((o) => (
          <li key={o.id}>
            <button
              onClick={() => select(o.id)}
              className={`flex w-full items-center justify-between rounded px-2 py-1.5 text-left text-sm ${
                selectedId === o.id ? "bg-[var(--vf-accent)]/20 text-[var(--vf-text)]" : "hover:bg-white/5"
              }`}
            >
              <span className="flex items-center gap-2 truncate">
                <span className="text-[var(--vf-muted)]">◉</span>
                <span className="truncate">{o.name}</span>
              </span>
              <span className="flex items-center gap-1 text-xs text-[var(--vf-muted)]">
                <span
                  onClick={(e) => {
                    e.stopPropagation();
                    toggleVisibility(o.id);
                  }}
                >
                  {o.visible ? "👁" : "–"}
                </span>
                <span
                  onClick={(e) => {
                    e.stopPropagation();
                    toggleLock(o.id);
                  }}
                >
                  {o.locked ? "🔒" : "🔓"}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </aside>
  );
}
