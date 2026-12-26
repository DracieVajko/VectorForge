import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { approveJob, cancelJob, createImageJob, deleteJob, fetchJob, fetchJobs } from "../services/api";
import { useProject } from "../stores/project";
import { useUi } from "../stores/ui";
import { useWorkspace } from "../stores/workspace";
import BatchDialog from "./BatchDialog";

vi.mock("../services/api", () => ({
  fetchJobs: vi.fn(),
  fetchJob: vi.fn(),
  createImageJob: vi.fn(),
  deleteJob: vi.fn(),
  cancelJob: vi.fn(),
  resumeJob: vi.fn(),
  approveJob: vi.fn(),
}));

const job = (status: string, extra = {}) => ({
  id: "j1", project_id: "", workflow_id: "image-to-vector", name: "cat", status, created_at: "2026-12-11T10:00:00Z",
  updated_at: "", event_count: 0, ...extra,
});
const show = (...jobs: unknown[]) => vi.mocked(fetchJobs).mockResolvedValue({ jobs, warnings: [] } as never);

beforeEach(() => {
  useWorkspace.getState().load(null, null);
  show();
});
afterEach(() => vi.clearAllMocks());

it("says what to do when the list is empty and adds pictures", async () => {
  render(<BatchDialog onClose={vi.fn()} />);
  await screen.findByText("No pictures yet.");
  await userEvent.upload(screen.getByTestId("batch-files"), [
    new File(["x"], "one.png", { type: "image/png" }),
    new File(["y"], "two.png", { type: "image/png" }),
  ]);
  await waitFor(() => expect(createImageJob).toHaveBeenCalledTimes(2));
  expect(vi.mocked(createImageJob).mock.calls[1][1]).toBe("two");
});

it("opens a finished result on the canvas", async () => {
  show(job("completed"));
  vi.mocked(fetchJob).mockResolvedValue({
    ...job("completed"),
    nodes: { reconstruct: { result: { output: { mode: "mono", width: 9, height: 9, svg: "", layers: [], shapes: [{ svg: "<circle/>", method: "circle", points: 3 }] } } } },
  } as never);
  const close = vi.fn();
  render(<BatchDialog onClose={close} />);
  await userEvent.click(await screen.findByRole("button", { name: "Open result" }));
  await waitFor(() => expect(close).toHaveBeenCalled());
  expect(useWorkspace.getState().artwork).toMatchObject({ width: 9 });
  expect(useProject.getState().name).toBe("cat");
});

it("deletes only after a confirmation", async () => {
  show(job("failed", { error: "broken" }));
  render(<BatchDialog onClose={vi.fn()} />);
  await userEvent.click(await screen.findByRole("button", { name: "Delete" }));
  expect(deleteJob).not.toHaveBeenCalled();
  useUi.getState().question!.answer("action");
  await waitFor(() => expect(deleteJob).toHaveBeenCalledWith("j1"));
});

it("stops a running item and answers a waiting one", async () => {
  show(job("running"), job("paused", { id: "j2", pending_approval: "gate" }));
  render(<BatchDialog onClose={vi.fn()} />);
  await userEvent.click(await screen.findByRole("button", { name: "Stop" }));
  expect(cancelJob).toHaveBeenCalledWith("j1");
  await userEvent.click(screen.getByRole("button", { name: "Do not continue" }));
  expect(approveJob).toHaveBeenCalledWith("j2", false);
});
