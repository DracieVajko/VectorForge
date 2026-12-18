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

  const color =
    status === "online" ? "bg-emerald-400" : status === "offline" ? "bg-red-400" : "bg-amber-400";

  const label =
    status === "online" ? "Engine connected" : status === "offline" ? "Engine offline" : "Checking engine…";

  return (
    <footer className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-[var(--vf-border)] bg-[var(--vf-panel)] px-4 py-1 text-xs text-[var(--vf-muted)]">
      <span className="flex items-center gap-1.5">
        <span className={`h-1.5 w-1.5 rounded-full ${color}`} />
        {label}
      </span>
      {status === "offline" && (
        <span>Start VectorForge's local backend to trace, annotate and export.</span>
      )}
      <span className="ml-auto">Local processing · your files stay on this machine</span>
    </footer>
  );
}
