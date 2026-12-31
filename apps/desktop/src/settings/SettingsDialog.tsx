import { useState } from "react";

import Dialog from "../components/Dialog";
import { Button, ErrorNote, Switch } from "../components/controls";
import { useT } from "../i18n";
import { checkUpdate, isDesktopShell, openPlace } from "../services/desktop";
import { describe, type Problem } from "../services/errors";
import { useSettings } from "../stores/settings";
import { showError } from "../stores/toast";
import { ask, useUi } from "../stores/ui";
import { getUpdate } from "../updates";
import { SECTIONS, SETTING_IDS, definition, type SettingsSection } from "./schema";
import SettingRow from "./SettingRow";
import SystemIntegrationSettings from "./SystemIntegrationSettings";
import TempFilesSettings from "./TempFilesSettings";

export default function SettingsDialog({ onClose }: { onClose: () => void }) {
  const { t } = useT();
  const section = useUi((state) => state.settingsSection);
  const openSection = useUi((state) => state.openSettings);
  const stored = useSettings((state) => state.stored);
  const [advanced, setAdvanced] = useState(false);
  const inSection = SETTING_IDS.filter((id) => definition(id).section === section);
  const shown = inSection.filter((id) => advanced || !definition(id).advanced);

  async function reset() {
    const answer = await ask({
      title: t("settings.reset_title"),
      text: t("settings.reset_text"),
      action: t("settings.reset"),
    });
    if (answer === "action") useSettings.getState().resetAll();
  }

  return (
    <Dialog
      title={t("settings.title")}
      onClose={onClose}
      wide
      footer={
        <>
          <p className="hint" role="status">
            {t(stored ? "settings.saved" : "settings.not_saved")}
          </p>
          <Button onClick={() => void reset()}>{t("settings.reset")}</Button>
        </>
      }
    >
      <div className="settings">
        <nav aria-label={t("settings.sections")}>
          {SECTIONS.map((id) => (
            <button
              key={id}
              type="button"
              aria-current={id === section ? "page" : undefined}
              onClick={() => openSection(id)}
            >
              {t(`section.${id}`)}
            </button>
          ))}
        </nav>
        <section key={section} className="settings-page" aria-labelledby="settings-section">
          <h3 id="settings-section">{t(`section.${section}`)}</h3>
          <p className="hint">{t(`section.${section}.about`)}</p>
          {shown.map((id) => (
            <SettingRow key={id} id={id} />
          ))}
          <SectionExtra section={section} />
          {shown.length < inSection.length || advanced ? (
            <Switch label={t("settings.advanced")} checked={advanced} onChange={setAdvanced} />
          ) : null}
        </section>
      </div>
    </Dialog>
  );
}

function SectionExtra({ section }: { section: SettingsSection }) {
  const { t } = useT();
  if (section === "general") {
    return (
      <>
        <SystemIntegrationSettings />
        <TempFilesSettings />
      </>
    );
  }
  if (section === "updates") return <Updates />;
  if (section === "privacy" && isDesktopShell()) {
    return (
      <Button icon="open" onClick={() => openPlace("data").catch(showError)}>
        {t("privacy.open_data")}
      </Button>
    );
  }
  return null;
}

function Updates() {
  const { t } = useT();
  const update = useUi((state) => state.update);
  const setUpdate = useUi((state) => state.setUpdate);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);

  if (!isDesktopShell()) return <p>{t("error.desktop_only")}</p>;

  async function check() {
    setBusy(true);
    setProblem(null);
    try {
      setUpdate(await checkUpdate());
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      {update && (
        <p className={update.newer ? "note note-info" : "note"} role="status">
          {update.newer
            ? t("update.found", { version: update.latest, current: update.current })
            : t("update.none", { version: update.current })}
        </p>
      )}
      {problem && <ErrorNote {...problem} title={t("common.details")} />}
      <div className="row">
        <Button busy={busy} onClick={() => void check()}>
          {busy ? t("update.checking") : t("update.check")}
        </Button>
        {update?.newer && (
          <Button kind="primary" icon="export" onClick={() => void getUpdate()}>
            {t(update.installable ? "update.install" : "update.page")}
          </Button>
        )}
      </div>
    </div>
  );
}
