import { useRef, useState } from "react";
import { reconstructImage, type ReconstructResponse } from "../services/api";
import { useWorkspace } from "../stores/workspace";
import { sanitizeSvgMarkup } from "./svgImport";

const RASTER_TYPES = ["image/png", "image/jpeg", "image/webp"];

function readAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("Could not read the file."));
    reader.readAsDataURL(file);
  });
}

/**
 * SVG canvas. Shows the reconstructed document, or an imported SVG file.
 * Importing a PNG/JPEG/WEBP runs the backend reconstruction pipeline
 * (image -> contours -> native geometry -> SVG).
 */
export default function VectorCanvas() {
  const objects = useWorkspace((s) => s.objects);
  const selectedId = useWorkspace((s) => s.selectedId);
  const select = useWorkspace((s) => s.select);
  const importedSvg = useWorkspace((s) => s.importedSvg);
  const setImportedSvg = useWorkspace((s) => s.setImportedSvg);
  const reconstructing = useWorkspace((s) => s.reconstructing);
  const setReconstructing = useWorkspace((s) => s.setReconstructing);

  const vectorInput = useRef<HTMLInputElement>(null);
  const rasterInput = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [stats, setStats] = useState<ReconstructResponse | null>(null);
  const [invert, setInvert] = useState(false);

  async function onSvgChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try {
      setImportedSvg(sanitizeSvgMarkup(await file.text()));
      setStats(null);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not import the SVG file.");
    }
  }

  async function onRasterChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!RASTER_TYPES.includes(file.type)) {
      setError("Supported raster formats: PNG, JPEG, WEBP.");
      return;
    }
    setReconstructing(true);
    setError(null);
    try {
      const dataUrl = await readAsDataUrl(file);
      const result = await reconstructImage(dataUrl, { invert });
      setImportedSvg(sanitizeSvgMarkup(result.svg));
      setStats(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reconstruction failed.");
    } finally {
      setReconstructing(false);
    }
  }

  const visible = objects.filter((o) => o.visible);

  return (
    <main className="relative flex min-w-0 flex-1 items-center justify-center bg-[#0b0e13]">
      <input
        ref={vectorInput}
        type="file"
        accept=".svg,image/svg+xml"
        className="hidden"
        onChange={onSvgChange}
      />
      <input
        ref={rasterInput}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        className="hidden"
        onChange={onRasterChange}
      />

      <div className="absolute right-3 top-3 z-10 flex max-w-[70%] flex-wrap items-center justify-end gap-2">
        {error && (
          <span className="rounded border border-red-500/40 bg-red-500/10 px-2 py-1 text-xs text-red-300">
            {error}
          </span>
        )}
        {stats && (
          <span className="rounded border border-[var(--vf-border)] bg-[var(--vf-panel)] px-2 py-1 text-xs text-[var(--vf-muted)]">
            {stats.contour_count} contours · {stats.width}×{stats.height} ·{" "}
            {Object.entries(stats.summary)
              .filter(([key]) => key !== "total")
              .map(([key, value]) => `${key} ${value}`)
              .join(", ")}
          </span>
        )}
        <label className="flex items-center gap-1 rounded border border-[var(--vf-border)] bg-[var(--vf-panel)] px-2 py-1 text-xs text-[var(--vf-muted)]">
          <input
            type="checkbox"
            checked={invert}
            onChange={(event) => setInvert(event.target.checked)}
            className="accent-[var(--vf-accent)]"
          />
          invert
        </label>
        {importedSvg && (
          <button
            onClick={() => {
              setImportedSvg(null);
              setStats(null);
              setError(null);
            }}
            className="rounded border border-[var(--vf-border)] bg-[var(--vf-panel)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
          >
            Clear
          </button>
        )}
        <button
          onClick={() => rasterInput.current?.click()}
          disabled={reconstructing}
          className="rounded border border-[var(--vf-accent)] bg-[var(--vf-accent)]/20 px-2 py-1 text-xs text-[var(--vf-text)] disabled:opacity-40"
        >
          {reconstructing ? "Reconstructing…" : "Import image"}
        </button>
        <button
          onClick={() => vectorInput.current?.click()}
          className="rounded border border-[var(--vf-border)] bg-[var(--vf-panel)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
        >
          Import SVG
        </button>
      </div>

      {importedSvg ? (
        // Rendered as an image data URL: SVG in an <img> context cannot run
        // scripts or load external resources. The markup has also passed the
        // sanitizer before reaching this point (defense in depth).
        // A white "paper" behind the artwork is essential: traced strokes are
        // dark, and on the dark canvas they would be invisible.
        <div className="flex h-full w-full items-center justify-center overflow-auto p-6">
          <div className="checkerboard max-h-full max-w-full bg-white p-4 shadow-lg">
            <img
              src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(importedSvg)}`}
              alt="Vector preview"
              className="block max-h-[70vh] max-w-full"
            />
          </div>
        </div>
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
        {importedSvg
          ? stats
            ? `Reconstructed · ${stats.contour_count} contours`
            : "Imported SVG · preview"
          : "Vector · 100% · 400 × 400"}
      </div>
    </main>
  );
}
