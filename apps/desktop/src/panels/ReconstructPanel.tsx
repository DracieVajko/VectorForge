import { Button, Segmented, Select, Slider, Switch } from "../components/controls";
import { useT } from "../i18n";
import { SETTINGS, type SettingId } from "../settings/schema";
import SettingRow from "../settings/SettingRow";
import { reconstruct, useProject } from "../stores/project";
import { useSetting, useSettings } from "../stores/settings";
import { useUi } from "../stores/ui";
import { useWorkspace } from "../stores/workspace";

/** Options that only make sense for one style. */
const COLOR_ONLY: SettingId[] = ["trace.gradients", "trace.centerline"];

export default function ReconstructPanel() {
  const { t, number } = useT();
  const set = useSettings((state) => state.set);
  const mode = useSetting("automation.mode");
  const style = useSetting("trace.style");
  const colors = useSetting("trace.colors");
  const smoothing = useSetting("trace.smoothing");
  const transparent = useSetting("trace.transparent");
  const ocr = useSetting("ocr.enabled");
  const source = useWorkspace((state) => state.source);
  const hasResult = useWorkspace((state) => state.artwork !== null);
  const busy = useProject((state) => state.reconstructing);
  const ready = useUi((state) => state.engine === "ready");

  if (!source) return <p className="panel-text">{t("reconstruct.no_source")}</p>;

  const color = style === "color";
  return (
    <div className="stack">
      <Segmented
        label={t("setting.trace.style")}
        value={style}
        options={SETTINGS["trace.style"].options.map((value) => ({
          value,
          label: t(`option.trace.style.${value as "color" | "filled" | "outline"}`),
        }))}
        onChange={(value) => set("trace.style", value)}
      />
      {color && (
        <Select
          label={t("setting.trace.colors")}
          value={String(colors)}
          options={[...new Set([0, 2, 4, 8, 16, 32, 64, colors])]
            .sort((a, b) => a - b)
            .map((value) => ({
              value: String(value),
              label: value === 0 ? t("colors.auto") : String(value),
            }))}
          onChange={(value) => set("trace.colors", Number(value))}
        />
      )}
      <Slider
        label={t("setting.trace.smoothing")}
        hint={t("hint.trace.smoothing")}
        value={smoothing}
        min={0}
        max={100}
        step={5}
        shown={`${number(smoothing, 0)} %`}
        onChange={(value) => set("trace.smoothing", value)}
      />
      {color && (
        <>
          <Switch
            label={t("setting.trace.transparent")}
            checked={transparent}
            onChange={(value) => set("trace.transparent", value)}
          />
          <Switch
            label={t("setting.ocr.enabled")}
            checked={ocr}
            onChange={(value) => set("ocr.enabled", value)}
          />
        </>
      )}
      {mode === "expert" && (
        <>
          <SettingRow id="trace.min_region" />
          {color ? (
            COLOR_ONLY.map((id) => <SettingRow key={id} id={id} />)
          ) : (
            <SettingRow id="trace.invert" />
          )}
          {color && ocr && <SettingRow id="ocr.font" />}
        </>
      )}
      <div className="panel-action">
        <Button
          kind="primary"
          icon="wand"
          busy={busy}
          disabled={!ready}
          onClick={() => void reconstruct()}
        >
          {busy ? t("reconstruct.busy") : hasResult ? t("reconstruct.again") : t("reconstruct.start")}
        </Button>
        <p className="hint" role="status">
          {busy ? t("reconstruct.busy_hint") : hasResult ? "" : t("reconstruct.start_hint")}
        </p>
      </div>
    </div>
  );
}
