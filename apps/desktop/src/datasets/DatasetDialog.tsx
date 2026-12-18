import { useEffect, useState } from "react";

import Dialog from "../components/Dialog";
import { composeScene } from "../canvas/scene";
import { useWorkspace } from "../stores/workspace";
import {
  addDatasetSample,
  createDataset,
  deleteDataset,
  deleteDatasetSample,
  exportDataset,
  fetchDataset,
  fetchDatasets,
  generateTraining,
  type Dataset,
  type DatasetSummary,
  type TrainingBundle,
} from "../services/api";

type State =
  | { status: "loading" }
  | { status: "offline"; error: string }
  | { status: "ready"; datasets: DatasetSummary[]; warnings: string[] };

/**
 * Dataset Studio: local (image, SVG, prompt) pairs for fine-tuning. No uploads
 * and no training run here: the dialog exports JSONL and generates an Unsloth
 * bundle that the user runs when they choose.
 */
export default function DatasetDialog({ onClose }: { onClose: () => void }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<Dataset | null>(null);
  const [name, setName] = useState("");
  const [prompt, setPrompt] = useState("Convert this logo to clean, editable SVG.");
  const [baseModel, setBaseModel] = useState("unsloth/Qwen2.5-VL-7B-Instruct");
  const [epochs, setEpochs] = useState(1);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [bundle, setBundle] = useState<TrainingBundle | null>(null);

  async function refresh(select?: string | null) {
    const payload = await fetchDatasets();
    setState({ status: "ready", datasets: payload.datasets, warnings: payload.warnings });
    const next = select ?? selectedId ?? payload.datasets[0]?.id ?? null;
    setSelectedId(next);
    if (next) {
      setDetail(await fetchDataset(next));
    } else {
      setDetail(null);
    }
  }

  useEffect(() => {
    let active = true;
    fetchDatasets()
      .then(async (payload) => {
        if (!active) return;
        setState({ status: "ready", datasets: payload.datasets, warnings: payload.warnings });
        const first = payload.datasets[0]?.id ?? null;
        setSelectedId(first);
        if (first) setDetail(await fetchDataset(first));
      })
      .catch((error: unknown) => {
        if (active)
          setState({
            status: "offline",
            error: error instanceof Error ? error.message : "sidecar unavailable",
          });
      });
    return () => {
      active = false;
    };
  }, []);

  async function run(label: string, action: () => Promise<void>) {
    setBusy(label);
    setActionError(null);
    try {
      await action();
    } catch (error: unknown) {
      setActionError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(null);
    }
  }

  async function create() {
    if (!name.trim()) return;
    await run("create", async () => {
      const dataset = await createDataset(name.trim());
      setName("");
      setMessage(`Created ${dataset.name}.`);
      await refresh(dataset.id);
    });
  }

  async function select(id: string) {
    setSelectedId(id);
    setBundle(null);
    setMessage(null);
    setDetail(await fetchDataset(id));
  }

  async function saveCurrent() {
    if (!selectedId) return;
    const workspace = useWorkspace.getState();
    if (!workspace.sourceImage || !workspace.canvas) {
      setActionError("Reconstruct an image first; the dataset needs the original raster.");
      return;
    }
    const svg = composeScene(
      workspace.shapes,
      workspace.canvas.width,
      workspace.canvas.height,
    );
    await run("save", async () => {
      await addDatasetSample(selectedId, workspace.sourceImage!, svg, prompt.trim());
      setMessage("Saved the current artwork as a training pair.");
      await refresh(selectedId);
    });
  }

  const samples = detail?.samples ?? [];

  return (
    <Dialog title="Dataset Studio" onClose={onClose} wide>
      <div className="space-y-4 p-4">
        {state.status === "loading" && (
          <div className="p-6 text-sm text-[var(--vf-muted)]">Loading datasets…</div>
        )}
        {state.status === "offline" && (
          <div className="rounded border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">
            The local engine isn't running, so datasets can't load. Start VectorForge's
            backend and reopen this panel.
            <details className="mt-1 text-[var(--vf-muted)]">
              <summary className="cursor-pointer">Technical details</summary>
              <pre className="mt-1 overflow-auto">{state.error}</pre>
            </details>
          </div>
        )}

        {state.status === "ready" && (
          <>
            <div className="flex flex-wrap items-end gap-2 rounded border border-[var(--vf-border)] p-2">
              <label className="flex flex-1 flex-col gap-1 text-xs text-[var(--vf-muted)]">
                New dataset
                <input
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="Logo corpus"
                  className="rounded border border-[var(--vf-border)] bg-[var(--vf-bg)] px-2 py-1 text-sm text-[var(--vf-text)]"
                />
              </label>
              <button
                onClick={create}
                disabled={busy !== null || !name.trim()}
                className="rounded bg-[var(--vf-accent)] px-2 py-1 text-xs text-white disabled:opacity-50"
              >
                Create
              </button>
            </div>

            {state.datasets.length === 0 && (
              <div className="text-sm text-[var(--vf-muted)]">
                No datasets yet. Create one, reconstruct a logo, then save the pair here.
              </div>
            )}

            {state.datasets.length > 0 && (
              <div className="grid gap-4 md:grid-cols-[240px_1fr]">
                <div className="space-y-1">
                  {state.datasets.map((dataset) => (
                    <button
                      key={dataset.id}
                      onClick={() => select(dataset.id)}
                      aria-label={`Select dataset ${dataset.id}`}
                      className={`w-full rounded border px-2 py-1.5 text-left text-xs ${
                        dataset.id === selectedId
                          ? "border-[var(--vf-accent)] bg-white/10"
                          : "border-[var(--vf-border)] hover:bg-white/5"
                      }`}
                    >
                      <div className="font-semibold">{dataset.name || dataset.id}</div>
                      <div className="text-[var(--vf-muted)]">
                        {dataset.samples} samples
                      </div>
                    </button>
                  ))}
                  {state.warnings.length > 0 && (
                    <div className="pt-2 text-[11px] text-amber-300">
                      {state.warnings.length} unreadable dataset(s) skipped.
                    </div>
                  )}
                </div>

                <div className="min-w-0 space-y-3">
                  {actionError && (
                    <div className="rounded border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">
                      {actionError}
                    </div>
                  )}
                  {message && (
                    <div className="rounded border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
                      {message}
                    </div>
                  )}

                  {detail && (
                    <>
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <div className="text-sm font-semibold">
                            {detail.name || detail.id}
                          </div>
                          <div className="text-xs text-[var(--vf-muted)]">
                            {samples.length} samples · {detail.id}
                          </div>
                        </div>
                        <div className="flex gap-1.5">
                          <button
                            onClick={() =>
                              run("export", async () => {
                                const result = await exportDataset(detail.id);
                                setMessage(
                                  `Exported ${result.samples} rows to ${result.path}`,
                                );
                              })
                            }
                            disabled={busy !== null || samples.length === 0}
                            className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs disabled:opacity-50"
                          >
                            Export JSONL
                          </button>
                          <button
                            onClick={() => {
                              if (
                                !window.confirm(
                                  `Delete dataset ${detail.name || detail.id} and all its samples?`,
                                )
                              )
                                return;
                              void run("delete", async () => {
                                await deleteDataset(detail.id);
                                setDetail(null);
                                setSelectedId(null);
                                await refresh(null);
                              });
                            }}
                            disabled={busy !== null}
                            className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] disabled:opacity-50"
                          >
                            Delete
                          </button>
                        </div>
                      </div>

                      <div className="space-y-2 rounded border border-[var(--vf-border)] p-2">
                        <div className="text-xs font-semibold">Save current artwork</div>
                        <label className="flex flex-col gap-1 text-[11px] text-[var(--vf-muted)]">
                          Prompt
                          <input
                            value={prompt}
                            onChange={(event) => setPrompt(event.target.value)}
                            className="rounded border border-[var(--vf-border)] bg-[var(--vf-bg)] px-2 py-1 text-xs text-[var(--vf-text)]"
                          />
                        </label>
                        <button
                          onClick={saveCurrent}
                          disabled={busy !== null || !prompt.trim()}
                          className="rounded bg-[var(--vf-accent)] px-2 py-1 text-xs text-white disabled:opacity-50"
                        >
                          Save current raster + SVG
                        </button>
                      </div>

                      <div className="max-h-40 overflow-y-auto rounded border border-[var(--vf-border)]">
                        <table className="w-full text-left text-xs">
                          <thead className="bg-white/5 text-[var(--vf-muted)]">
                            <tr>
                              <th className="px-2 py-1">Sample</th>
                              <th className="px-2 py-1">Size</th>
                              <th className="px-2 py-1">Prompt</th>
                              <th className="px-2 py-1" />
                            </tr>
                          </thead>
                          <tbody>
                            {samples.map((sample) => (
                              <tr key={sample.id} className="border-t border-[var(--vf-border)]">
                                <td className="px-2 py-1 font-mono">{sample.id.slice(0, 12)}</td>
                                <td className="px-2 py-1 text-[var(--vf-muted)]">
                                  {sample.width}×{sample.height}
                                </td>
                                <td className="px-2 py-1 text-[var(--vf-muted)]">
                                  {sample.prompt.slice(0, 48)}
                                </td>
                                <td className="px-2 py-1">
                                  <button
                                    onClick={() =>
                                      run("remove-sample", async () => {
                                        await deleteDatasetSample(detail.id, sample.id);
                                        await refresh(detail.id);
                                      })
                                    }
                                    disabled={busy !== null}
                                    className="text-[var(--vf-muted)] hover:text-red-300 disabled:opacity-50"
                                    aria-label={`Delete sample ${sample.id}`}
                                  >
                                    ✕
                                  </button>
                                </td>
                              </tr>
                            ))}
                            {samples.length === 0 && (
                              <tr>
                                <td colSpan={4} className="px-2 py-2 text-[var(--vf-muted)]">
                                  No samples yet.
                                </td>
                              </tr>
                            )}
                          </tbody>
                        </table>
                      </div>

                      <div className="space-y-2 rounded border border-[var(--vf-border)] p-2">
                        <div className="text-xs font-semibold">Unsloth training bundle</div>
                        <div className="flex flex-wrap items-end gap-2">
                          <label className="flex flex-1 flex-col gap-1 text-[11px] text-[var(--vf-muted)]">
                            Base model
                            <input
                              value={baseModel}
                              onChange={(event) => setBaseModel(event.target.value)}
                              className="rounded border border-[var(--vf-border)] bg-[var(--vf-bg)] px-2 py-1 text-xs text-[var(--vf-text)]"
                            />
                          </label>
                          <label className="flex w-20 flex-col gap-1 text-[11px] text-[var(--vf-muted)]">
                            Epochs
                            <input
                              type="number"
                              min={1}
                              max={50}
                              value={epochs}
                              onChange={(event) =>
                                setEpochs(Math.max(1, Math.min(50, Number(event.target.value) || 1)))
                              }
                              className="rounded border border-[var(--vf-border)] bg-[var(--vf-bg)] px-2 py-1 text-xs"
                            />
                          </label>
                          <button
                            onClick={() =>
                              run("training", async () => {
                                const result = await generateTraining(detail.id, {
                                  base_model: baseModel,
                                  epochs,
                                });
                                setBundle(result);
                                setMessage(`Training bundle written to ${result.script_path}`);
                              })
                            }
                            disabled={busy !== null || samples.length === 0}
                            className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs disabled:opacity-50"
                          >
                            Generate
                          </button>
                        </div>
                        {bundle && (
                          <div className="space-y-1 text-[11px] text-[var(--vf-muted)]">
                            <div>script: {bundle.script_path}</div>
                            <div>config: {bundle.config_path}</div>
                            <div>
                              Run <code>python train_unsloth.py --dry-run</code> first; the
                              real run needs CUDA and downloads the model.
                            </div>
                          </div>
                        )}
                      </div>
                    </>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </Dialog>
  );
}
