/** Looking for a newer version. Nothing is sent but the request to GitHub. */
import { t } from "./i18n";
import { checkUpdate, installUpdate, isDesktopShell, openPlace } from "./services/desktop";
import { setting } from "./stores/settings";
import { leave } from "./stores/project";
import { showError, showToast } from "./stores/toast";
import { ask, useUi } from "./stores/ui";

const LAST_KEY = "vectorforge.update.checked";
const DAY_MS = 24 * 60 * 60 * 1000;

function lastCheck(): number {
  try {
    return Number(localStorage.getItem(LAST_KEY)) || 0;
  } catch {
    return 0;
  }
}

/** Runs at start; does nothing unless the user switched the daily check on. */
export async function dailyCheck(now = Date.now()): Promise<void> {
  if (!setting("updates.daily_check") || setting("privacy.offline") || !isDesktopShell()) return;
  if (now - lastCheck() < DAY_MS) return;
  try {
    localStorage.setItem(LAST_KEY, String(now));
    const update = await checkUpdate();
    if (!update.newer) return;
    useUi.getState().setUpdate(update);
    showToast(t("update.available", { version: update.latest }), {
      label: t("update.show"),
      run: () => useUi.getState().openSettings("updates"),
    });
  } catch {
    // Without a connection there is nothing to tell; Settings show the reason.
  }
}

/** Copies built from source open the download page, the others install. */
export async function getUpdate(): Promise<void> {
  const update = useUi.getState().update;
  if (!update) return;
  try {
    if (!update.installable) {
      await openPlace("releases");
      return;
    }
    const answer = await ask({
      title: t("update.install_title", { version: update.latest }),
      text: t("update.install_text"),
      action: t("update.install"),
    });
    if (answer !== "action" || !(await leave())) return;
    showToast(t("update.downloading"));
    await installUpdate();
  } catch (error) {
    showError(error);
  }
}
