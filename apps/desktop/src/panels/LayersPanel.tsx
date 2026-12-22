import { useState } from "react";
import { useWorkspace } from "../stores/workspace";
import { showToast } from "../stores/toast";

function EyeIcon({ visible }: { visible: boolean }) {
  return visible ? (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  ) : (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M3 3l18 18" />
      <path d="M10.6 5.2A10.8 10.8 0 0 1 12 5c6.4 0 10 7 10 7a15.7 15.7 0 0 1-3.3 4.2" />
      <path d="M6.5 6.7C3.7 8.6 2 12 2 12s3.6 7 10 7c1.7 0 3.2-.5 4.5-1.2" />
    </svg>
  );
}

function LockIcon({ locked }: { locked: boolean }) {
  return (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <rect x="4" y="11" width="16" height="10" rx="2" />
      {locked ? <path d="M8 11V7a4 4 0 0 1 8 0v4" /> : <path d="M8 11V7a4 4 0 0 1 7.5-2" />}
    </svg>
  );
}

/** Layer list. Each row maps to one real shape on the canvas. */
export default function LayersPanel() {
  const shapes = useWorkspace((s) => s.shapes);
  const selectedId = useWorkspace((s) => s.selectedId);
  const select = useWorkspace((s) => s.select);
  const toggleLock = useWorkspace((s) => s.toggleLock);
  const toggleVisibility = useWorkspace((s) => s.toggleVisibility);
  const [query, setQuery] = useState("");

  const hidden = shapes.filter((s) => !s.visible).length;
  const needle = query.trim().toLowerCase();
  const visibleShapes = needle
    ? shapes.filter((s) => s.name.toLowerCase().includes(needle))
    : shapes;

  return (
    <aside className="vf-layers" aria-label="Layers">
      <div className="vf-panel-head">
        <span className="vf-eyebrow">Layers</span>
        <span className="vf-count">
          {shapes.length - hidden}/{shapes.length}
        </span>
      </div>

      <div className="px-2.5 pb-1 pt-2">
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          className="vf-input h-[30px] w-full rounded-lg border-[var(--vf-border-soft)] bg-[var(--vf-panel-2)] px-2.5 text-left text-[12px] placeholder:text-[var(--vf-faint)]"
          placeholder="Filter layers…"
          aria-label="Filter layers"
        />
      </div>

      <ul className="vf-scroll m-1.5 min-h-0 flex-1 list-none overflow-y-auto p-0">
        {visibleShapes.map((shape, index) => (
          <li key={shape.id}>
            <div
              className="vf-layer-row"
              data-selected={selectedId === shape.id ? "true" : "false"}
              data-hidden={shape.visible ? "false" : "true"}
              style={{ animationDelay: `${0.1 + index * 0.045}s` }}
              onClick={() => select(shape.id)}
            >
              <span
                className="h-3 w-3 shrink-0 rounded-full border border-white/20"
                style={{
                  borderColor: shape.color,
                  background: shape.visible ? shape.color : "transparent",
                }}
                aria-hidden="true"
              />
              <span className="vf-layer-info">
                <button
                  onClick={(event) => {
                    event.stopPropagation();
                    select(shape.id);
                  }}
                  className="vf-layer-select"
                  title={`${shape.name} · ${shape.method}${shape.points ? ` · ${shape.points} points` : ""}`}
                >
                  <span className="vf-layer-name">{shape.name}</span>
                </button>
                <span className="vf-layer-meta">
                  {shape.method}
                  {shape.points > 0 ? ` · ${shape.points} pts` : ""}
                </span>
              </span>

              <span className="ml-1 flex shrink-0 items-center gap-1">
                <button
                  onClick={(event) => {
                    event.stopPropagation();
                    toggleVisibility(shape.id);
                    showToast(shape.visible ? "Layer hidden" : "Layer shown");
                  }}
                  className="vf-icon-btn"
                  data-active={shape.visible ? "true" : "false"}
                  aria-label={shape.visible ? `Hide ${shape.name}` : `Show ${shape.name}`}
                  title={shape.visible ? "Hide layer" : "Show layer"}
                >
                  <EyeIcon visible={shape.visible} />
                </button>
                <button
                  onClick={(event) => {
                    event.stopPropagation();
                    toggleLock(shape.id);
                    showToast(shape.locked ? "Layer unlocked" : "Layer locked");
                  }}
                  className="vf-icon-btn"
                  data-active={shape.locked ? "true" : "false"}
                  aria-label={shape.locked ? `Unlock ${shape.name}` : `Lock ${shape.name}`}
                  title={shape.locked ? "Unlock layer" : "Lock layer"}
                >
                  <LockIcon locked={shape.locked} />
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
        {shapes.length > 0 && visibleShapes.length === 0 && (
          <li className="px-2 py-4 text-xs text-[var(--vf-muted)]">
            No layers match “{query}”.
          </li>
        )}
      </ul>

      <div className="mt-auto border-t border-[var(--vf-border-soft)] p-2.5">
        <div className="rounded-[10px] border border-dashed border-[var(--vf-border)] p-2.5 text-[11px] leading-relaxed text-[var(--vf-faint)]">
          <strong className="font-semibold text-[var(--vf-muted)]">Tip</strong> Drop an image or SVG
          anywhere on the canvas — VectorForge traces it into editable vectors.
        </div>
      </div>
    </aside>
  );
}
