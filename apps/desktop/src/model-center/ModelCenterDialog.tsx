import { useEffect, useState } from "react";
import Dialog from "../components/Dialog";
import {
  fetchHardware,
  fetchModels,
  installModel,
  removeModel,
  type HardwareProfile,
  type ModelsResponse,
} from "../services/api";

type State =
  | { status: "loading" }
  | { status: "offline"; error: string }
  | { status: "ready"; hardware: HardwareProfile; models: ModelsResponse };

function formatBytes(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(0)} MB`;
  return `${bytes} B`;
}

/**
 * Model Center: models are downloaded after installation, never bundled.
 * Requires the local sidecar; shows an offline state otherwise.
 */
export default function ModelCenterDialog({ onClose }: { onClose: () => void }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const [busy, setBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  async function refresh() {
    const [hardware, models] = await Promise.all([fetchHardware(), fetchModels()]);
    setState({ status: "ready", hardware, models });
  }

  async function runAction(id: string, action: "install" | "remove") {
    setBusy(id);
    setActionError(null);
    try {
      if (action === "install") await installModel(id);
      else await removeModel(id);
      await refresh();
    } catch (error: unknown) {
      setActionError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(null);
    }
  }

  useEffect(() => {
    let cancelled = false;
    Promise.all([fetchHardware(), fetchModels()])
      .then(([hardware, models]) => {
        if (!cancelled) setState({ status: "ready", hardware, models });
      })
      .catch((error: unknown) => {
        if (!cancelled)
          setState({
            status: "offline",
            error: error instanceof Error ? error.message : "sidecar unavailable",
          });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <Dialog title="Model Center" onClose={onClose} wide>
      {state.status === "loading" && (
        <div className="p-6 text-sm text-[var(--vf-muted)]">Detecting hardware…</div>
      )}

      {state.status === "offline" && (
        <div className="space-y-3 p-6 text-sm">
          <div className="text-red-300">The local engine isn't running.</div>
          <div className="text-xs text-[var(--vf-muted)]">
            VectorForge needs its local backend to detect hardware and download models.
            Start it, then reopen Model Center.
          </div>
          <details className="text-xs text-[var(--vf-muted)]">
            <summary className="cursor-pointer">Technical details</summary>
            <pre className="mt-2 overflow-auto rounded border border-[var(--vf-border)] bg-[var(--vf-bg)] p-2">
{`Start the local backend: uvicorn app.main:app --port 8765
Set VITE_SIDECAR_TOKEN to its session token.
Error: ${state.error}`}
            </pre>
          </details>
        </div>
      )}

      {state.status === "ready" && (
        <div className="space-y-6 p-4">
          {actionError && (
            <div className="rounded border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">
              {actionError}
            </div>
          )}
          <section>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--vf-muted)]">
              Hardware
            </h3>
            <div className="grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
              <div className="rounded border border-[var(--vf-border)] p-2">
                <div className="text-xs text-[var(--vf-muted)]">CPU</div>
                <div className="truncate" title={state.hardware.cpu}>
                  {state.hardware.cpu}
                </div>
                <div className="text-xs text-[var(--vf-muted)]">{state.hardware.cores} cores</div>
              </div>
              <div className="rounded border border-[var(--vf-border)] p-2">
                <div className="text-xs text-[var(--vf-muted)]">RAM</div>
                <div>{state.hardware.ram_gb} GB</div>
              </div>
              <div className="rounded border border-[var(--vf-border)] p-2">
                <div className="text-xs text-[var(--vf-muted)]">GPU</div>
                <div>{state.hardware.max_vram_gb > 0 ? `${state.hardware.max_vram_gb} GB` : "None detected"}</div>
              </div>
              <div className="rounded border border-[var(--vf-border)] p-2">
                <div className="text-xs text-[var(--vf-muted)]">Free disk</div>
                <div>{state.hardware.storage_free_gb} GB</div>
              </div>
            </div>
            <div className="mt-2 text-xs text-[var(--vf-muted)]">
              Runtimes:{" "}
              {(state.hardware.runtimes ?? [])
                .filter((runtime) => runtime.available)
                .map((runtime) => runtime.name)
                .join(", ") || "CPU only"}
            </div>
          </section>

          <section>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--vf-muted)]">
              Installed models ({state.models.installed.length})
            </h3>
            {state.models.installed.length === 0 ? (
              <p className="text-sm text-[var(--vf-muted)]">
                No models installed yet. Choose from the catalog below.
              </p>
            ) : (
              <ul className="space-y-1 text-sm">
                {state.models.installed.map((model) => (
                  <li
                    key={model.id}
                    className="flex items-center justify-between rounded border border-[var(--vf-border)] px-3 py-2"
                  >
                    <span>{model.id}</span>
                    <span className="flex items-center gap-2 text-xs text-[var(--vf-muted)]">
                      {formatBytes(model.size_bytes)} · {model.installed_at}
                      <button
                        disabled={busy !== null}
                        onClick={() => runAction(model.id, "remove")}
                        className="rounded border border-[var(--vf-border)] px-2 py-0.5 hover:text-red-300 disabled:opacity-50"
                      >
                        {busy === model.id ? "…" : "Remove"}
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--vf-muted)]">
              Available models ({state.models.available.length})
            </h3>
            {state.models.available.length === 0 ? (
              <p className="text-sm text-[var(--vf-muted)]">
                No catalog configured. Set VECTORFORGE_MODEL_CATALOG to a catalog JSON file.
              </p>
            ) : (
              <ul className="space-y-1 text-sm">
                {state.models.available.map((model) => {
                  const compatible = state.models.compatible.includes(model.id);
                  const installed = state.models.installed.some((m) => m.id === model.id);
                  return (
                    <li
                      key={model.id}
                      className="flex items-center justify-between gap-3 rounded border border-[var(--vf-border)] px-3 py-2"
                    >
                      <div className="min-w-0">
                        <div className="truncate">{model.name}</div>
                        <div className="truncate text-xs text-[var(--vf-muted)]">
                          {model.category} · {model.capabilities.join(", ")} · {model.license} ·{" "}
                          {formatBytes(model.size_bytes)}
                        </div>
                      </div>
                      <span
                        className={`shrink-0 rounded px-2 py-0.5 text-xs ${
                          installed
                            ? "bg-emerald-500/20 text-emerald-300"
                            : compatible
                              ? "bg-[var(--vf-accent)]/20 text-[var(--vf-accent)]"
                              : "bg-red-500/20 text-red-300"
                        }`}
                      >
                        {installed ? "Installed" : compatible ? "Compatible" : "Insufficient RAM/VRAM"}
                      </span>
                      {!installed && (
                        <button
                          disabled={busy !== null}
                          onClick={() => runAction(model.id, "install")}
                          className="shrink-0 rounded border border-[var(--vf-border)] px-2 py-0.5 text-xs hover:text-emerald-300 disabled:opacity-50"
                        >
                          {busy === model.id ? "…" : "Install"}
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <p className="text-xs text-[var(--vf-muted)]">
            Model downloads start only on explicit request and are verified against the
            manifest checksum before installation.
          </p>
        </div>
      )}
    </Dialog>
  );
}
