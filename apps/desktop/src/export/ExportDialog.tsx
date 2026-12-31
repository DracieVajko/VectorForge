import { useState } from "react";

import { artworkToPng, composeScene } from "../canvas/scene";
import Dialog from "../components/Dialog";
import { Button, ErrorNote, Field, Segmented } from "../components/controls";
import { useT } from "../i18n";
import { createManual, exportArtwork } from "../services/api";
import { isDesktopShell, saveFile, showSavedFile } from "../services/desktop";
import { describe, type Problem } from "../services/errors";
import SettingRow from "../settings/SettingRow";
import { useProject } from "../stores/project";
import { useSetting } from "../stores/settings";
import { showError, showToast } from "../stores/toast";
import { useWorkspace } from "../stores/workspace";

const FORMATS = ["svg", "pdf", "eps", "png", "html"] as const;
type Format = (typeof FORMATS)[number];

export default function ExportDialog({ onClose }: { onClose: () => void }) {
  const { t, language } = useT();
  const artwork = useWorkspace((state) => state.artwork);
  const name = useProject((state) => state.name) || t("project.untitled");
  const profile = useSetting("export.svg_profile") as "standard" | "flattened" | "blender";
  const ask = useSetting("export.ask");
  const [format, setFormat] = useState<Format>("svg");
  const [brand, setBrand] = useState(name);
  const [tagline, setTagline] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);

  if (!artwork) return null;

  async function run() {
    if (!artwork) return;
    setBusy(true);
    setProblem(null);
    try {
      const { width, height } = artwork;
      const svg = composeScene(artwork);
      const blob =
        format === "png"
          ? await artworkToPng(artwork)
          : format === "html"
            ? await createManual({ svg, brand_name: brand.trim() || name, tagline, language: language === "sk" ? "sk" : "en" })
            : await exportArtwork({ svg, format, profile, width, height });
      const path = await saveFile({
        blob,
        name: format === "html" ? `${name} - ${t("export.manual_file")}` : name,
        extension: format,
        title: t("export.save_title"),
        ask,
      });
      if (!path) return; // cancelled in the system's dialog
      onClose();
      showToast(
        t("export.done", { path }),
        isDesktopShell()
          ? { label: t("export.show"), run: () => void showSavedFile().catch(showError) }
          : undefined,
      );
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      title={t("export.title")}
      onClose={onClose}
      footer={
        <Button kind="primary" icon="export" busy={busy} onClick={() => void run()}>
          {t("export.action")}
        </Button>
      }
    >
      <div className="stack">
        <Segmented
          label={t("export.format")}
          value={format}
          options={FORMATS.map((value) => ({ value, label: t(`export.format.${value}`) }))}
          hint={t(`export.format.${format}.about`)}
          onChange={setFormat}
        />
        {format === "svg" && <SettingRow id="export.svg_profile" />}
        {format === "html" && (
          <>
            <Field label={t("export.brand")}>
              {(ids) => (
                <input {...ids} className="input" maxLength={200} value={brand} onChange={(event) => setBrand(event.target.value)} />
              )}
            </Field>
            <Field label={t("export.tagline")}>
              {(ids) => (
                <input {...ids} className="input" maxLength={300} value={tagline} onChange={(event) => setTagline(event.target.value)} />
              )}
            </Field>
          </>
        )}
        <SettingRow id="export.ask" />
        {problem && <ErrorNote {...problem} title={t("common.details")} />}
      </div>
    </Dialog>
  );
}
