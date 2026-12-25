import { useState } from "react";
import Dialog from "../components/Dialog";
import SystemIntegrationSettings from "./SystemIntegrationSettings";
import {
  SECTION_LABELS,
  settingsBySection,
  useSettings,
  type SettingDef,
  type SettingsLevel,
  type SettingsSection,
} from "../stores/settings";

const LEVELS: SettingsLevel[] = ["basic", "advanced", "expert"];

function SettingControl({ setting }: { setting: SettingDef }) {
  const value = useSettings((s) => s.values[setting.id]);
  const setValue = useSettings((s) => s.setValue);
  const reset = useSettings((s) => s.reset);

  return (
    <div className="border-b border-[var(--vf-border-soft)] py-3 last:border-b-0">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="text-[12.5px] text-[var(--vf-text)]">{setting.label}</div>
          {setting.description && (
            <div className="mt-0.5 max-w-[420px] text-[11px] text-[var(--vf-faint)]">
              {setting.description}
            </div>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {setting.type === "toggle" && (
            <input
              type="checkbox"
              checked={Boolean(value)}
              onChange={(event) => setValue(setting.id, event.target.checked)}
              className="vf-checkbox h-4 w-4"
              aria-label={setting.label}
            />
          )}
          {setting.type === "select" && (
            <select
              value={String(value)}
              onChange={(event) => setValue(setting.id, event.target.value)}
              className="vf-input h-[28px] rounded-lg border-[var(--vf-border)] bg-[var(--vf-panel-2)] px-2 text-left text-xs"
              aria-label={setting.label}
            >
              {setting.options?.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          )}
          {setting.type === "slider" && (
            <div className="flex items-center gap-2">
              <input
                type="range"
                min={setting.min}
                max={setting.max}
                step={setting.step}
                value={Number(value)}
                onChange={(event) => setValue(setting.id, Number(event.target.value))}
                className="vf-range w-32"
                aria-label={setting.label}
              />
              <span className="w-12 text-right font-mono text-[12px] tabular-nums text-[var(--vf-muted)]">
                {String(value)}
              </span>
            </div>
          )}
          <button
            onClick={() => reset(setting.id)}
            className="vf-icon-btn"
            title="Reset to default"
            aria-label={`Reset ${setting.label}`}
          >
            ↺
          </button>
        </div>
      </div>
      <div className="mt-1 text-[10px] uppercase tracking-wider text-[var(--vf-faint)]">
        {setting.level}
      </div>
    </div>
  );
}

export default function SettingsDialog({ onClose }: { onClose: () => void }) {
  const level = useSettings((s) => s.level);
  const setLevel = useSettings((s) => s.setLevel);
  const grouped = settingsBySection(level);
  const sections = [...grouped.keys()];
  const [active, setActive] = useState<SettingsSection>(sections[0] ?? "general");
  const activeSection = grouped.has(active) ? active : sections[0];

  return (
    <Dialog title="Settings" onClose={onClose} wide>
      <div className="grid min-h-[420px] gap-4 p-4 md:grid-cols-[190px_1fr]">
        <nav
          className="vf-scroll flex flex-row flex-wrap gap-1 border-b border-[var(--vf-border-soft)] pb-2 md:flex-col md:border-b-0 md:border-r md:pb-0 md:pr-2.5"
          aria-label="Settings sections"
        >
          {sections.map((section) => (
            <button
              key={section}
              onClick={() => setActive(section)}
              className={`block rounded-lg px-2.5 py-2 text-left text-xs ${
                activeSection === section
                  ? "bg-[var(--vf-accent-soft)] text-[var(--vf-text)]"
                  : "text-[var(--vf-muted)] hover:bg-white/5 hover:text-[var(--vf-text)]"
              }`}
            >
              {SECTION_LABELS[section]}
            </button>
          ))}
        </nav>
        <div className="vf-scroll min-w-0 overflow-y-auto pr-1">
          <div className="vf-seg mb-3 flex w-full">
            {LEVELS.map((l) => (
              <button
                key={l}
                onClick={() => setLevel(l)}
                aria-pressed={level === l}
                className={`vf-seg-btn flex-1 justify-center capitalize ${
                  level === l ? "!bg-[var(--vf-panel-3)] !text-[var(--vf-text)]" : ""
                }`}
              >
                {l}
              </button>
            ))}
          </div>
          {activeSection === "general" && <SystemIntegrationSettings />}
          {activeSection &&
            grouped.get(activeSection)?.map((setting) => (
              <SettingControl key={setting.id} setting={setting} />
            ))}
        </div>
      </div>
    </Dialog>
  );
}
