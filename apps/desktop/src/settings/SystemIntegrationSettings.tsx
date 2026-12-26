import { useEffect, useState } from "react";

import { ErrorNote, Switch } from "../components/controls";
import { useT } from "../i18n";
import { isDesktopShell } from "../services/desktop";
import { describe, type Problem } from "../services/errors";
import {
  fetchIntegrationStatus,
  setSearchRegistration,
  setStartAtLogin,
  type IntegrationStatus,
} from "../services/integration";

/** Search entry and start at sign-in. The files on disk are the truth. */
export default function SystemIntegrationSettings() {
  const { t } = useT();
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);

  useEffect(() => {
    let active = true;
    fetchIntegrationStatus()
      .then((next) => active && setStatus(next))
      .catch((error: unknown) => active && setProblem(describe(error)));
    return () => {
      active = false;
    };
  }, []);

  async function change(action: () => Promise<IntegrationStatus>) {
    setBusy(true);
    setProblem(null);
    try {
      setStatus(await action());
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <h4>{t("system.title")}</h4>
      {!isDesktopShell() && <p className="hint">{t("error.desktop_only")}</p>}
      {status && (
        <>
          <Switch
            label={t("system.search")}
            hint={
              !status.searchSupported
                ? t("system.search_unsupported")
                : status.searchManaged
                  ? t("system.search_managed")
                  : t("system.search_hint")
            }
            checked={status.searchRegistered}
            disabled={busy || !status.searchSupported || status.searchManaged}
            onChange={(enabled) => void change(() => setSearchRegistration(enabled))}
          />
          <Switch
            label={t("system.startup")}
            hint={t(status.startupSupported ? "system.startup_hint" : "system.startup_unsupported")}
            checked={status.startupEnabled}
            disabled={busy || !status.startupSupported}
            onChange={(enabled) => void change(() => setStartAtLogin(enabled))}
          />
        </>
      )}
      {problem && <ErrorNote {...problem} title={t("common.details")} />}
    </div>
  );
}
