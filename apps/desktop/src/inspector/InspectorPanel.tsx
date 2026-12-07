import { useWorkspace } from "../stores/workspace";
import AnnotationEditor from "../annotations/AnnotationEditor";

export default function InspectorPanel() {
  const selected = useWorkspace((s) => s.objects.find((o) => o.id === s.selectedId) ?? null);

  return (
    <aside className="w-72 shrink-0 overflow-y-auto border-l border-[var(--vf-border)] bg-[var(--vf-panel)]">
      <div className="border-b border-[var(--vf-border)] px-3 py-2 text-xs font-medium uppercase tracking-wider text-[var(--vf-muted)]">
        Inspector
      </div>
      {selected ? (
        <div className="space-y-4 p-3 text-sm">
          <div>
            <div className="text-[var(--vf-muted)]">Selected object</div>
            <div className="font-medium">{selected.name}</div>
            <div className="text-xs text-[var(--vf-muted)]">
              {selected.type} · confidence {(selected.confidence * 100).toFixed(0)}%
            </div>
          </div>

          <div className="space-y-1">
            <div className="text-xs font-medium uppercase tracking-wider text-[var(--vf-muted)]">
              AI suggestions
            </div>
            <div className="rounded border border-[var(--vf-border)] p-2 text-xs">
              Detected symmetry · suggested equal radius
            </div>
            <div className="rounded border border-[var(--vf-border)] p-2 text-xs">
              Clean up 4 unnecessary nodes
            </div>
          </div>

          <AnnotationEditor />
        </div>
      ) : (
        <div className="p-3 text-sm text-[var(--vf-muted)]">No object selected.</div>
      )}
    </aside>
  );
}
