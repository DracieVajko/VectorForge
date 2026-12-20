import { useUi } from "../stores/ui";
import { useWorkspace, type WorkflowMode } from "../stores/workspace";

const modes: WorkflowMode[] = ["autopilot", "guided", "interactive", "expert"];

export default function TopBar() {
  const mode = useWorkspace((s) => s.mode);
  const setMode = useWorkspace((s) => s.setMode);
  const projectName = useUi((s) => s.projectName);
  const openDialog = useUi((s) => s.openDialog);

  return (
    <header className="flex items-center justify-between border-b border-[var(--vf-border)] bg-[var(--vf-panel)] px-4 py-2">
      <div className="flex items-center gap-3">
        <span className="text-sm font-semibold tracking-wide">VECTORFORGE</span>
        <span className="text-xs text-[var(--vf-muted)]">{projectName}</span>
      </div>
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-1 rounded-md border border-[var(--vf-border)] p-0.5">
          {modes.map((m) => (
            <button
              key={m}
              onClick={() => setMode(m)}
              aria-pressed={mode === m}
              className={`rounded px-2 py-1 text-xs capitalize ${
                mode === m
                  ? "bg-[var(--vf-accent)] text-white"
                  : "text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
              }`}
            >
              {m}
            </button>
          ))}
        </div>
        <button
          onClick={() => openDialog("datasets")}
          className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
        >
          Datasets
        </button>
        <button
          onClick={() => openDialog("jobs")}
          className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
        >
          Jobs
        </button>
        <button
          onClick={() => openDialog("model-center")}
          className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
        >
          Model Center
        </button>
        <button
          onClick={() => openDialog("settings")}
          className="rounded border border-[var(--vf-border)] px-2 py-1 text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
        >
          Settings
        </button>
      </div>
    </header>
  );
}
