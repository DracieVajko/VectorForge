import { useState } from "react";
import Dialog from "../components/Dialog";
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
    <div className="border-b border-[var(--vf-border)] py-3 last:border-b-0">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="text-sm">{setting.label}</div>
          {setting.description && (
            <div className="mt-0.5 text-xs text-[var(--vf-muted)]">{setting.description}</div>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {setting.type === "toggle" && (
            <input
              type="checkbox"
              checked={Boolean(value)}
              onChange={(event) => setValue(setting.id, event.target.checked)}
              className="h-4 w-4 accent-[var(--vf-accent)]"
              aria-label={setting.label}
            />
          )}
          {setting.type === "select" && (
            <select
              value={String(value)}
              onChange={(event) => setValue(setting.id, event.target.value)}
              className="rounded border border-[var(--vf-border)] bg-[var(--vf-bg)] px-2 py-1 text-xs"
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
                className="w-32 accent-[var(--vf-accent)]"
                aria-label={setting.label}
              />
              <span className="w-12 text-right text-xs tabular-nums text-[var(--vf-muted)]">
                {String(value)}
              </span>
            </div>
          )}
          <button
            onClick={() => reset(setting.id)}
            className="text-xs text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
            title="Reset to default"
            aria-label={`Reset ${setting.label}`}
          >
            ↺
          </button>
        </div>
      </div>
      <div className="mt-1 text-[10px] uppercase tracking-wider text-[var(--vf-muted)]/60">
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
      <div className="flex h-[60vh] min-h-[420px]">
        <nav className="w-48 shrink-0 overflow-y-auto border-r border-[var(--vf-border)] p-2">
          {sections.map((section) => (
            <button
              key={section}
              onClick={() => setActive(section)}
              className={`block w-full rounded px-2 py-1.5 text-left text-xs ${
                activeSection === section
                  ? "bg-[var(--vf-accent)]/20 text-[var(--vf-text)]"
                  : "text-[var(--vf-muted)] hover:bg-white/5"
              }`}
            >
              {SECTION_LABELS[section]}
            </button>
          ))}
        </nav>
        <div className="min-w-0 flex-1 overflow-y-auto px-4 py-3">
          <div className="mb-3 flex items-center gap-1 rounded-md border border-[var(--vf-border)] p-0.5">
            {LEVELS.map((l) => (
              <button
                key={l}
                onClick={() => setLevel(l)}
                className={`flex-1 rounded px-2 py-1 text-xs capitalize ${
                  level === l
                    ? "bg-[var(--vf-accent)] text-white"
                    : "text-[var(--vf-muted)] hover:text-[var(--vf-text)]"
                }`}
              >
                {l}
              </button>
            ))}
          </div>
          {activeSection &&
            grouped.get(activeSection)?.map((setting) => (
              <SettingControl key={setting.id} setting={setting} />
            ))}
        </div>
      </div>
    </Dialog>
  );
}
