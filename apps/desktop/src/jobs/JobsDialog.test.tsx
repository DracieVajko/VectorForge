import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import JobsDialog from "./JobsDialog";
import {
  approveJob,
  cancelJob,
  deleteJob,
  fetchJob,
  fetchJobEvents,
  fetchJobs,
  resumeJob,
  type Job,
  type JobSummary,
} from "../services/api";

vi.mock("../services/api", () => ({
  fetchJobs: vi.fn(),
  fetchJob: vi.fn(),
  fetchJobEvents: vi.fn(),
  approveJob: vi.fn(),
  cancelJob: vi.fn(),
  resumeJob: vi.fn(),
  deleteJob: vi.fn(),
}));

const summary = {
  id: "job-1",
  project_id: "p",
  workflow_id: "logo",
  status: "paused",
  pending_approval: "b",
  error: null,
  created_at: "2026-12-10T10:00:00Z",
  updated_at: "2026-12-10T10:00:01Z",
  event_count: 3,
  progress: { completed: 1, failed: 0, skipped: 0, total: 2 },
} as unknown as JobSummary;

const detail = {
  ...summary,
  definition: { id: "logo", nodes: [{ id: "a" }, { id: "b" }] },
  nodes: {
    a: { status: "completed", attempts: 1, error: null, result: { output: {} } },
    b: { status: "awaiting_approval", attempts: 0, error: null, result: null },
  },
} as unknown as Job;

beforeEach(() => {
  vi.mocked(fetchJobs).mockResolvedValue({ jobs: [summary], warnings: [] });
  vi.mocked(fetchJob).mockResolvedValue(detail);
  vi.mocked(fetchJobEvents).mockResolvedValue({
    events: [
      { seq: 1, ts: "2026-12-10T10:00:00Z", type: "job_created" },
      { seq: 2, ts: "2026-12-10T10:00:01Z", type: "approval_required", node_id: "b" },
    ],
    next_after: 2,
  });
  vi.mocked(approveJob).mockResolvedValue(detail);
  vi.mocked(cancelJob).mockResolvedValue(detail);
  vi.mocked(resumeJob).mockResolvedValue(detail);
  vi.mocked(deleteJob).mockResolvedValue(undefined);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("JobsDialog", () => {
  it("shows a paused job and sends an approval only on click", async () => {
    render(<JobsDialog onClose={() => {}} />);

    expect((await screen.findAllByText("paused")).length).toBeGreaterThan(0);
    const approve = await screen.findByRole("button", { name: "Approve" }, { timeout: 3000 });
    expect(await screen.findByText("approval_required")).toBeInTheDocument();
    expect(vi.mocked(approveJob)).not.toHaveBeenCalled();
    await userEvent.click(approve);

    await waitFor(() => expect(vi.mocked(approveJob)).toHaveBeenCalledWith("job-1", true));
  });

  it("rejects with the explicit reject action", async () => {
    render(<JobsDialog onClose={() => {}} />);
    const reject = await screen.findByRole("button", { name: "Reject" });
    await userEvent.click(reject);
    await waitFor(() => expect(vi.mocked(approveJob)).toHaveBeenCalledWith("job-1", false));
  });

  it("offers delete only for a finished job", async () => {
    const finished = {
      ...detail,
      status: "completed",
      pending_approval: null,
      progress: { completed: 2, failed: 0, skipped: 0, total: 2 },
    } as unknown as Job;
    vi.mocked(fetchJobs).mockResolvedValue({
      jobs: [
        {
          ...summary,
          status: "completed",
          pending_approval: null,
        } as unknown as JobSummary,
      ],
      warnings: [],
    });
    vi.mocked(fetchJob).mockResolvedValue(finished);

    render(<JobsDialog onClose={() => {}} />);
    const remove = await screen.findByRole("button", { name: "Delete" });
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    await userEvent.click(remove);
    await waitFor(() => expect(vi.mocked(deleteJob)).toHaveBeenCalledWith("job-1"));
  });

  it("shows the empty state when there are no jobs", async () => {
    vi.mocked(fetchJobs).mockResolvedValue({ jobs: [], warnings: [] });
    render(<JobsDialog onClose={() => {}} />);
    expect(await screen.findByText("No workflow jobs yet.")).toBeInTheDocument();
  });
});
