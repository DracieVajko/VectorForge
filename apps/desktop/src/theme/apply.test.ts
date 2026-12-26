import { expect, it } from "vitest";

import { useSettings } from "../stores/settings";
import { startTheme } from "./apply";

it("puts every look setting on the page at once", () => {
  startTheme();
  const root = document.documentElement;
  const { set } = useSettings.getState();
  set("general.theme", "dark");
  expect(root.dataset.theme).toBe("dark");
  const green = root.style.getPropertyValue("--accent");
  set("general.accent", "blue");
  expect(root.style.getPropertyValue("--accent")).not.toBe(green);
  set("general.text_size", "larger");
  expect(root.style.fontSize).toBe("19px");
  set("general.reduce_motion", true);
  expect(root.dataset.motion).toBe("reduce");
  set("general.language", "sk");
  expect(root.lang).toBe("sk");
});
