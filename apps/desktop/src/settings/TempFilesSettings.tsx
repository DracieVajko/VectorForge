import { useCallback, useEffect, useState } from "react";

import { Button, ErrorNote } from "../components/controls";
import { useT } from "../i18n";
import { cleanTemp, fetchTempSize, type TempSize } from "../services/api";
import { describe, type Problem } from "../services/errors";
import { ask } from "../stores/ui";

/** Locale-aware size, e.g. "12,5 MB". */
export function formatSize(bytes: number, language: string): string {
  const units = ["byte", "kilobyte", "megabyte", "gigabyte"] as const;
  let value = bytes;
  let index = 0;
  while (value >= 1000 && index < units.length - 1) {
    value /= 1000;
    index += 1;
  }
  return new Intl.NumberFormat(language, {
    style: "unit",
    unit: units[index],
    unitDisplay: "short",
    maximumFractionDigits: index === 0 ? 0 : 1,
  }).format(value);
}

/** Settings > Remove temporary files: size first, confirm, then report. */
export default function TempFilesSettings() {
  const { t, language } = useT();
  const [size, setSize] = useState<TempSize | null>(null);
  const [freed, setFreed] = useState<TempSize | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);

  const refresh = useCallback(() => {
    fetchTempSize()
      .then(setSize)
      .catch((error: unknown) => setProblem(describe(error)));
  }, []);

  useEffect(refresh, [refresh]);

  async function remove() {
    if (!size) return;
    const answer = await ask({
      title: t("temp.confirm_title"),
      text: t("temp.confirm_text", { size: formatSize(size.bytes, language) }),
      action: t("temp.remove"),
      danger: true,
    });
    if (answer !== "action") return;
    setBusy(true);
    setProblem(null);
    try {
      setFreed(await cleanTemp());
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setBusy(false);
      refresh();
    }
  }

  const taskRunning = size?.busy === true;
  return (
    <div className="stack">
      <h4>{t("temp.title")}</h4>
      <p className="hint">{t("temp.hint")}</p>
      {size && (
        <p role="status">
          {t("temp.size", { size: formatSize(size.bytes, language) })}
        </p>
      )}
      {taskRunning && <p className="hint">{t("temp.task_running")}</p>}
      {freed && (
        <p className="note note-info" role="status">
          {t("temp.freed", { size: formatSize(freed.bytes, language) })}
          {freed.skipped ? ` ${t("temp.skipped")}` : ""}
        </p>
      )}
      {problem && <ErrorNote {...problem} title={t("common.details")} />}
      <div className="row">
        <Button
          busy={busy}
          disabled={!size || size.bytes === 0 || taskRunning}
          onClick={() => void remove()}
        >
          {t("temp.remove")}
        </Button>
      </div>
    </div>
  );
}
