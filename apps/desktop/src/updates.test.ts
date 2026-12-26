import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { checkUpdate, installUpdate, openPlace } from "./services/desktop";
import { useSettings } from "./stores/settings";
import { useUi } from "./stores/ui";
import { dailyCheck, getUpdate } from "./updates";

vi.mock("./services/api", () => ({ saveSettings: vi.fn() }));
vi.mock("./services/desktop", () => ({
  checkUpdate: vi.fn(),
  installUpdate: vi.fn(),
  openPlace: vi.fn(),
  isDesktopShell: () => true,
  setWindowTheme: vi.fn(),
}));

const DAY = 24 * 60 * 60 * 1000;
const newer = { current: "0.2.0", latest: "0.3.0", newer: true, installable: true };

beforeEach(() => {
  localStorage.clear();
  vi.mocked(checkUpdate).mockResolvedValue(newer);
});
afterEach(() => vi.clearAllMocks());

it("never asks GitHub unless the user switched it on", async () => {
  await dailyCheck(DAY * 100);
  expect(checkUpdate).not.toHaveBeenCalled();
});

it("asks once a day, and not at all in offline mode", async () => {
  useSettings.getState().set("updates.daily_check", true);
  await dailyCheck(DAY * 100);
  await dailyCheck(DAY * 100 + 1000);
  expect(checkUpdate).toHaveBeenCalledTimes(1);
  expect(useUi.getState().update).toEqual(newer);
  useSettings.getState().set("privacy.offline", true);
  await dailyCheck(DAY * 102);
  expect(checkUpdate).toHaveBeenCalledTimes(1);
});

it("installs only after a confirmation and opens the page elsewhere", async () => {
  useUi.setState({ update: newer });
  const refused = getUpdate();
  useUi.getState().question!.answer("cancel");
  await refused;
  expect(installUpdate).not.toHaveBeenCalled();
  const agreed = getUpdate();
  useUi.getState().question!.answer("action");
  await agreed;
  expect(installUpdate).toHaveBeenCalledTimes(1);
  useUi.setState({ update: { ...newer, installable: false } });
  await getUpdate();
  expect(openPlace).toHaveBeenCalledWith("releases");
});
