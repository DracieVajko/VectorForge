import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";

import { DEFAULTS } from "../settings/schema";
import { useSettings } from "../stores/settings";
import { useUi } from "../stores/ui";

// Tests read English texts whatever the language of the computer is.
beforeEach(() => {
  useSettings.setState({ values: { ...DEFAULTS, "general.language": "en" }, revision: 0, stored: true });
  useUi.setState({ dialog: null, question: null, update: null, engine: "ready" });
});

afterEach(cleanup);
