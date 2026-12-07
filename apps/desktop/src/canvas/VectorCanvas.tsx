import { useRef, useState } from "react";
import { useWorkspace } from "../stores/workspace";
import { sanitizeSvgMarkup } from "./svgImport";

/**
 * SVG canvas. Renders either the sample placeholder document or an
 * imported SVG file (sanitized). Node editing, annotation overlays and mask
 * selection come in later phases.
 */
export default function VectorCanvas() {
  const objects = useWorkspace((s) => s.objects);
  const selectedId = useWorkspace((s) => s.selectedId);
  const select = useWorkspace((s) => s.select);
  const importedSvg = useWorkspace((s) => s.importedSvg);
  const setImportedSvg = useWorkspace((s) => s.setImportedSvg);

  const fileInput = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);

  async function onFileChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try {
      const text = await file.text();
      setImportedSvg(sanitizeSvgMarkup(text));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not import the SVG file.");
    }
  }

  const visible = objects.filter((o) => o.visible);

  return (
    <main className="relative flex min-w-0 flex-1 items-center justify-center bg-[#0b0e13]">
      <input
        ref={fileInput}
        type="file"
        accept=".svg,image/svg+xml"
        className="hidden"
        onChange={onFileChange}
      />

      <div className="absolute right-3 top-3 z-10 flex items-center gap-2">
        {error && (
          <span className="rounded border border-red-500/40 bg-red-500/10 px-2 py-1 text-xs text-red-300">
            {error}
          </span>
        )}
        {importedSvg && (
          <button
            onClick={() => {
              setImportedSvg(null);
              setError(null);
            }}
            className="rounded border border-[var(--vf-border)] bg-[var(--vf-panel)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
          >
            Clear
          </button>
        )}
        <button
          onClick={() => fileInput.current?.click()}
          className="rounded border border-[var(--vf-border)] bg-[var(--vf-panel)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
        >
          Import SVG
        </button>
      </div>

      {importedSvg ? (
        // Rendered as an image data URL: SVG in an <img> context cannot run
        // scripts or load external resources. The markup has also passed the
        // sanitizer before reaching this point (defense in depth).
        <img
          src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(importedSvg)}`}
          alt="Imported SVG preview"
          className="max-h-full max-w-full object-contain"
        />
      ) : (
        <svg viewBox="0 0 400 400" className="h-full max-h-[640px] w-full max-w-[640px]">
          <defs>
            <pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse">
              <path d="M 20 0 L 0 0 0 20" fill="none" stroke="#1b212b" strokeWidth="1" />
            </pattern>
          </defs>
          <rect width="400" height="400" fill="url(#grid)" />

          {visible.map((o, index) => {
            const active = o.id === selectedId;
            const common = {
              onClick: () => select(o.id),
              className: "cursor-pointer",
              stroke: active ? "#5b8cff" : "#8b93a1",
              strokeWidth: active ? 3 : 2,
              fill: "none",
            };
            switch (o.type) {
              case "circle":
                return <circle key={o.id} cx={200} cy={180} r={110 - index * 10} {...common} />;
              case "triangle":
                return (
                  <polygon
                    key={o.id}
                    points={`200,${90 + index * 10} ${270 - index * 5},${240 - index * 8} ${130 + index * 5},${240 - index * 8}`}
                    {...common}
                  />
                );
              case "text":
                return (
                  <text
                    key={o.id}
                    x={200}
                    y={330}
                    textAnchor="middle"
                    fill={active ? "#5b8cff" : "#8b93a1"}
                    fontSize={22}
                    onClick={() => select(o.id)}
                    className="cursor-pointer"
                  >
                    WORDMARK
                  </text>
                );
              default:
                return <line key={o.id} x1={120} y1={360} x2={280} y2={360} {...common} />;
            }
          })}
        </svg>
      )}

      <div className="absolute bottom-3 left-3 rounded border border-[var(--vf-border)] bg-[var(--vf-panel)] px-2 py-1 text-xs text-[var(--vf-muted)]">
        {importedSvg ? "Imported SVG · preview" : "Vector · 100% · 400 × 400"}
      </div>
    </main>
  );
}
