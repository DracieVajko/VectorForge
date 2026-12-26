/** Puts the look chosen in Settings on the page. */
import { resolveLanguage } from "../i18n";
import { setWindowTheme } from "../services/desktop";
import { useSettings } from "../stores/settings";
import type { SettingsValues } from "../settings/schema";
import { ACCENTS, PALETTES, type AccentName, type ThemeName } from "./palette";

const TEXT_SIZE: Record<string, string> = { normal: "15px", large: "17px", larger: "19px" };

const darkSystem = () => window.matchMedia?.("(prefers-color-scheme: dark)");
const calmSystem = () => window.matchMedia?.("(prefers-reduced-motion: reduce)");

function apply(values: SettingsValues): void {
  const choice = values["general.theme"];
  const theme: ThemeName =
    choice === "light" || choice === "dark" ? choice : darkSystem()?.matches ? "dark" : "light";
  const root = document.documentElement;
  const accent = ACCENTS[theme][values["general.accent"] as AccentName];
  for (const [name, color] of Object.entries({ ...PALETTES[theme], ...accent })) {
    root.style.setProperty(`--${name}`, color);
  }
  root.style.colorScheme = theme;
  root.style.fontSize = TEXT_SIZE[values["general.text_size"]];
  root.dataset.theme = theme;
  root.dataset.motion =
    values["general.reduce_motion"] || calmSystem()?.matches ? "reduce" : "full";
  root.lang = resolveLanguage(values["general.language"]);
  setWindowTheme(choice);
}

export function startTheme(): void {
  apply(useSettings.getState().values);
  useSettings.subscribe((state, previous) => {
    if (state.values !== previous.values) apply(state.values);
  });
  for (const query of [darkSystem(), calmSystem()]) {
    query?.addEventListener("change", () => apply(useSettings.getState().values));
  }
}
