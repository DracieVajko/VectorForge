import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";

import { cleanTemp, fetchTempSize } from "../services/api";
import { useUi } from "../stores/ui";
import TempFilesSettings, { formatSize } from "./TempFilesSettings";

vi.mock("../services/api", () => ({ fetchTempSize: vi.fn(), cleanTemp: vi.fn() }));

const size = vi.mocked(fetchTempSize);
const clean = vi.mocked(cleanTemp);

beforeEach(() => {
  size.mockReset();
  clean.mockReset();
});

it("formats sizes", () => {
  expect(formatSize(0, "en")).toBe("0 byte");
  expect(formatSize(12_500_000, "en")).toBe("12.5 MB");
});

it("shows the size, asks first and reports what was freed", async () => {
  size.mockResolvedValueOnce({ files: 3, bytes: 2_000_000, busy: false });
  size.mockResolvedValue({ files: 0, bytes: 0, busy: false });
  clean.mockResolvedValue({ files: 3, bytes: 2_000_000, skipped: 0 });
  render(<TempFilesSettings />);
  expect(await screen.findByText("Temporary files: 2 MB")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Remove temporary files" }));
  expect(clean).not.toHaveBeenCalled();
  await waitFor(() => expect(useUi.getState().question).toBeTruthy());
  useUi.getState().question!.answer("action");
  expect(await screen.findByText("Freed 2 MB.")).toBeInTheDocument();
  expect(clean).toHaveBeenCalledOnce();
});

it("is disabled while a task runs", async () => {
  size.mockResolvedValue({ files: 1, bytes: 500, busy: true });
  render(<TempFilesSettings />);
  expect(await screen.findByText("Wait until the running task is done.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Remove temporary files" })).toBeDisabled();
});
