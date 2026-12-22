import { useEffect, useState } from "react";
import { checkSidecarHealth } from "../services/api";

export default function StatusBar() {
  const [status, setStatus] = useState<"checking" | "online" | "offline">("checking");

  useEffect(() => {
    let cancelled = false;
    checkSidecarHealth()
      .then(() => !cancelled && setStatus("online"))
      .catch(() => !cancelled && setStatus("offline"));
    return () => {
      cancelled = true;
    };
  }, []);

  const label =
    status === "online"
      ? "Engine connected"
      : status === "offline"
        ? "Engine offline"
        : "Checking engine…";

  return (
    <footer className="vf-statusbar">
      <span className="flex items-center gap-1.5">
        <span className="vf-status-dot" data-status={status} aria-hidden="true" />
        {label}
      </span>
      {status === "offline" && (
        <span className="truncate">
          Start VectorForge's local backend to trace, annotate and export.
        </span>
      )}
      <span className="ml-auto inline-flex items-center gap-1.5 whitespace-nowrap">
        <svg
          width="12"
          height="12"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          aria-hidden="true"
        >
          <path d="M12 3 4 6v6c0 5 3.5 7.5 8 9 4.5-1.5 8-4 8-9V6l-8-3Z" />
        </svg>
        Local processing · your files stay on this machine
      </span>
    </footer>
  );
}
