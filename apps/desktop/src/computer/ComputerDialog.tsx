import { useCallback, useEffect, useState } from "react";

import Dialog from "../components/Dialog";
import Icon from "../components/Icon";
import { Button, ErrorNote } from "../components/controls";
import { useT, type MessageKey } from "../i18n";
import {
  fetchCapabilities,
  fetchHardware,
  fetchModels,
  installModel,
  removeModel,
  type Capabilities,
  type HardwareProfile,
  type ModelsResponse,
} from "../services/api";
import { isDesktopShell, openPlace } from "../services/desktop";
import { describe, type Problem } from "../services/errors";
import { showError } from "../stores/toast";

interface Facts {
  capabilities: Capabilities;
  hardware: HardwareProfile;
  models: ModelsResponse;
}

/** What works on this computer and what is missing. */
export default function ComputerDialog({ onClose }: { onClose: () => void }) {
  const { t, number } = useT();
  const [facts, setFacts] = useState<Facts | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [capabilities, hardware, models] = await Promise.all([
        fetchCapabilities(),
        fetchHardware(),
        fetchModels(),
      ]);
      setFacts({ capabilities, hardware, models });
      setProblem(null);
    } catch (error) {
      setProblem(describe(error));
    }
  }, []);
  useEffect(() => void refresh(), [refresh]);

  async function change(id: string, action: () => Promise<unknown>) {
    setBusy(id);
    try {
      await action();
      await refresh();
    } catch (error) {
      showError(error);
    } finally {
      setBusy(null);
    }
  }

  const part = (name: "geometry" | "ocr", works: boolean) => (
    <li>
      <span className={works ? "badge badge-ok" : "badge badge-missing"}>
        <Icon name={works ? "check" : "warning"} />
        {t(works ? "computer.works" : "computer.missing")}
      </span>
      <div className="list-main">
        <strong>{t(`computer.${name}`)}</strong>
        <span className="hint">
          {t(`computer.${name}_${works ? "about" : "missing"}` as MessageKey)}
        </span>
      </div>
      {name === "ocr" && !works && isDesktopShell() && (
        <Button onClick={() => openPlace("ocr").catch(showError)}>{t("computer.ocr_get")}</Button>
      )}
    </li>
  );

  return (
    <Dialog title={t("computer.title")} onClose={onClose}>
      {problem && <ErrorNote {...problem} title={t("common.details")} />}
      {!facts && !problem && <p className="hint">{t("common.loading")}</p>}
      {facts && (
        <div className="stack">
          <ul className="list">
            {part("geometry", facts.capabilities.geometry_core)}
            {part("ocr", facts.capabilities.ocr_available)}
          </ul>
          <h3>{t("computer.hardware")}</h3>
          <p className="hint">{t("computer.hardware_about")}</p>
          <dl className="facts">
            <dt>{t("computer.cpu")}</dt>
            <dd>{`${facts.hardware.cpu} (${facts.hardware.cores})`}</dd>
            <dt>{t("computer.memory")}</dt>
            <dd>{`${number(facts.hardware.ram_gb)} GB`}</dd>
            <dt>{t("computer.disk")}</dt>
            <dd>{`${number(facts.hardware.storage_free_gb, 0)} GB`}</dd>
          </dl>
          {facts.models.available.length > 0 && (
            <>
              <h3>{t("computer.models")}</h3>
              <ul className="list">
                {facts.models.available.map((model) => {
                  const installed = facts.models.installed.some((entry) => entry.id === model.id);
                  return (
                    <li key={model.id}>
                      <div className="list-main">
                        <strong>{model.name}</strong>
                        <span className="hint">{model.description}</span>
                        <span className="hint">
                          {`${number(model.size_bytes / 1024 ** 2, 0)} MB · ${model.license}`}
                        </span>
                      </div>
                      <Button
                        busy={busy === model.id}
                        disabled={busy !== null}
                        onClick={() =>
                          void change(model.id, () =>
                            installed ? removeModel(model.id) : installModel(model.id),
                          )
                        }
                      >
                        {t(installed ? "computer.model_remove" : "computer.model_get")}
                      </Button>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
        </div>
      )}
    </Dialog>
  );
}
