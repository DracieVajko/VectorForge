import { useEffect, useState } from "react";

import {
  fetchIntegrationStatus,
  isDesktopShell,
  setSearchRegistration,
  setStartAtLogin,
  type IntegrationStatus,
} from "../services/integration";

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

/**
 * General → System integration: shows whether typing "VectorForge" in the OS
 * search opens the app and whether it starts at login, where each entry lives,
 * and lets the user create or remove them.
 */
export default function SystemIntegrationSettings() {
  const desktop = isDesktopShell();
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [loading, setLoading] = useState(desktop);
  const [busy, setBusy] = useState<"search" | "startup" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!desktop) return;
    let cancelled = false;
    fetchIntegrationStatus()
      .then((next) => {
        if (!cancelled) setStatus(next);
      })
      .catch((cause: unknown) => {
        if (!cancelled) setError(errorMessage(cause));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [desktop]);

  async function toggleSearch(enabled: boolean) {
    setBusy("search");
    setError(null);
    try {
      setStatus(await setSearchRegistration(enabled));
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(null);
    }
  }

  async function toggleStartup(enabled: boolean) {
    setBusy("startup");
    setError(null);
    try {
      setStatus(await setStartAtLogin(enabled));
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section
      className="border-b border-[var(--vf-border-soft)] py-3"
      aria-label="System integration"
    >
      <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--vf-faint)]">
        System integration
      </div>

      {!desktop && (
        <p className="mt-2 text-[11px] text-[var(--vf-faint)]">
          Search and startup entries are available in the installed desktop app.
        </p>
      )}

      {desktop && loading && (
        <p className="mt-2 text-[11px] text-[var(--vf-faint)]">
          Checking system entries…
        </p>
      )}

      {desktop && !loading && status && (
        <>
          <div className="mt-3 flex items-start justify-between gap-4">
            <div className="min-w-0">
              <label
                htmlFor="system-search-registration"
                className="text-[12.5px] text-[var(--vf-text)]"
              >
                Show VectorForge in system search
              </label>
              <p className="mt-0.5 max-w-[420px] text-[11px] text-[var(--vf-faint)]">
                Creates the launcher entry so typing “VectorForge” in Windows
                Search, Spotlight or the Linux app menu opens the app.
              </p>
            </div>
            <input
              id="system-search-registration"
              type="checkbox"
              checked={status.searchRegistered}
              disabled={
                busy !== null || !status.searchSupported || status.searchManaged
              }
              onChange={(event) => void toggleSearch(event.target.checked)}
              className="vf-checkbox mt-1 h-4 w-4"
              aria-label="Show VectorForge in system search"
            />
          </div>
          <div className="mt-1 break-all font-mono text-[10.5px] text-[var(--vf-muted)]">
            {!status.searchSupported
              ? status.searchNote
              : status.searchManaged && status.searchEntry
                ? `Provided by the installed app: ${status.searchEntry}`
                : status.searchRegistered && status.searchEntry
                  ? `Search entry: ${status.searchEntry}`
                  : status.searchEntry
                    ? `No search entry yet (will be created at ${status.searchEntry})`
                    : "No search entry yet"}
          </div>

          <div className="mt-3 flex items-start justify-between gap-4">
            <div className="min-w-0">
              <label
                htmlFor="system-startup-entry"
                className="text-[12.5px] text-[var(--vf-text)]"
              >
                Start VectorForge when I sign in
              </label>
              <p className="mt-0.5 max-w-[420px] text-[11px] text-[var(--vf-faint)]">
                Creates a startup entry named VectorForge for this user
                (Startup folder shortcut, login item or autostart entry).
              </p>
            </div>
            <input
              id="system-startup-entry"
              type="checkbox"
              checked={status.startupEnabled}
              disabled={busy !== null || !status.startupSupported}
              onChange={(event) => void toggleStartup(event.target.checked)}
              className="vf-checkbox mt-1 h-4 w-4"
              aria-label="Start VectorForge when I sign in"
            />
          </div>
          <div className="mt-1 break-all font-mono text-[10.5px] text-[var(--vf-muted)]">
            {!status.startupSupported
              ? "Startup entries are not supported on this platform."
              : status.startupEnabled && status.startupEntry
                ? `Startup entry: ${status.startupEntry}`
                : status.startupEntry
                  ? `No startup entry (will be created at ${status.startupEntry})`
                  : "No startup entry"}
          </div>
        </>
      )}

      {error && (
        <p
          role="alert"
          className="mt-2 break-words text-[11px] text-[var(--vf-danger)]"
        >
          {error}
        </p>
      )}
    </section>
  );
}
