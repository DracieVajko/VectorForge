import type { ReactNode } from "react";
import { useUi } from "../stores/ui";
import { useWorkspace, type WorkflowMode } from "../stores/workspace";
import { showToast } from "../stores/toast";

const modes: WorkflowMode[] = ["autopilot", "guided", "interactive", "expert"];

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  );
}

export default function TopBar() {
  const mode = useWorkspace((s) => s.mode);
  const setMode = useWorkspace((s) => s.setMode);
  const projectName = useUi((s) => s.projectName);
  const openDialog = useUi((s) => s.openDialog);

  function pickMode(next: WorkflowMode) {
    setMode(next);
    showToast(`Mode: ${next}`);
  }

  return (
    <header className="vf-topbar">
      <div className="vf-brand flex items-center gap-2.5">
        <div className="vf-brand-logo">
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M4 20 12 4l8 16" />
            <path d="M7.5 14h9" />
          </svg>
        </div>
        <span className="vf-brand-name">VECTORFORGE</span>
        <span className="vf-project-chip" title={projectName}>
          <span className="vf-live-dot h-[7px] w-[7px] shrink-0 rounded-full bg-[var(--vf-success)]" />
          <span className="truncate">{projectName}</span>
        </span>
      </div>

      <div className="vf-modes" role="group" aria-label="Workflow mode">
        {modes.map((m) => (
          <button
            key={m}
            onClick={() => pickMode(m)}
            aria-pressed={mode === m}
            className="vf-mode-btn"
          >
            {m}
          </button>
        ))}
      </div>

      <div className="ml-auto flex items-center gap-1.5">
        <button
          onClick={() => openDialog("datasets")}
          className="vf-btn vf-top-action"
          title="Datasets"
        >
          <Icon>
            <ellipse cx="12" cy="5" rx="8" ry="3" />
            <path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5" />
            <path d="M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6" />
          </Icon>
          <span>Datasets</span>
        </button>
        <button
          onClick={() => openDialog("jobs")}
          className="vf-btn vf-top-action"
          title="Jobs"
        >
          <Icon>
            <path d="M12 7v5l3 2" />
            <circle cx="12" cy="12" r="9" />
          </Icon>
          <span>Jobs</span>
        </button>
        <button
          onClick={() => openDialog("model-center")}
          className="vf-btn vf-top-action"
          title="Model Center"
        >
          <Icon>
            <path d="M12 3 3 7.5 12 12l9-4.5L12 3Z" />
            <path d="m3 12 9 4.5 9-4.5" />
            <path d="m3 16.5 9 4.5 9-4.5" />
          </Icon>
          <span>Model Center</span>
        </button>
        <button
          onClick={() => openDialog("settings")}
          className="vf-btn vf-top-action"
          title="Settings"
        >
          <Icon>
            <circle cx="12" cy="12" r="3" />
            <path d="M19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06-2.83 2.83-.06-.06a1.7 1.7 0 0 0-1.88-.34 1.7 1.7 0 0 0-1.03 1.56V21h-4v-.08A1.7 1.7 0 0 0 8.96 19.4a1.7 1.7 0 0 0-1.88.34l-.06.06-2.83-2.83.06-.06A1.7 1.7 0 0 0 4.6 15a1.7 1.7 0 0 0-1.56-1.03H3v-4h.08A1.7 1.7 0 0 0 4.6 8.96a1.7 1.7 0 0 0-.34-1.88l-.06-.06 2.83-2.83.06.06A1.7 1.7 0 0 0 8.96 4.6 1.7 1.7 0 0 0 10 3.04V3h4v.08a1.7 1.7 0 0 0 1.03 1.56 1.7 1.7 0 0 0 1.88-.34l.06-.06 2.83 2.83-.06.06A1.7 1.7 0 0 0 19.4 8.96 1.7 1.7 0 0 0 20.96 10H21v4h-.08A1.7 1.7 0 0 0 19.4 15Z" />
          </Icon>
          <span>Settings</span>
        </button>
      </div>
    </header>
  );
}
