import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import DatasetDialog from "./DatasetDialog";
import {
  addDatasetSample,
  createDataset,
  deleteDataset,
  deleteDatasetSample,
  exportDataset,
  fetchDataset,
  fetchDatasets,
  generateTraining,
} from "../services/api";
import { useWorkspace } from "../stores/workspace";
import { artwork, SOURCE } from "../test/artwork";
import { useUi } from "../stores/ui";
import type { Dataset, DatasetSummary } from "../services/api";

vi.mock("../services/api", () => ({
  fetchDatasets: vi.fn(),
  fetchDataset: vi.fn(),
  createDataset: vi.fn(),
  addDatasetSample: vi.fn(),
  deleteDatasetSample: vi.fn(),
  deleteDataset: vi.fn(),
  exportDataset: vi.fn(),
  generateTraining: vi.fn(),
}));

const summary = {
  id: "ds-1",
  name: "Logos",
  description: "",
  samples: 1,
  created_at: "2026-12-11T10:00:00Z",
  updated_at: "2026-12-11T10:00:00Z",
} as unknown as DatasetSummary;

const detail = {
  ...summary,
  samples: [
    {
      id: "sample-1",
      image: "images/sample-1.png",
      svg: "vectors/sample-1.svg",
      prompt: "Convert this logo to editable SVG.",
      width: 64,
      height: 64,
      created_at: "2026-12-11T10:00:00Z",
    },
  ],
} as unknown as Dataset;

beforeEach(() => {
  useWorkspace.getState().load(artwork(), SOURCE);
  vi.mocked(fetchDatasets).mockResolvedValue({ datasets: [summary], warnings: [] });
  vi.mocked(fetchDataset).mockResolvedValue(detail);
  vi.mocked(createDataset).mockResolvedValue({
    ...summary,
    id: "ds-2",
    samples: [],
  } as unknown as Dataset);
  vi.mocked(addDatasetSample).mockResolvedValue((detail.samples ?? [])[0]);
  vi.mocked(deleteDatasetSample).mockResolvedValue(undefined);
  vi.mocked(deleteDataset).mockResolvedValue(undefined);
  vi.mocked(exportDataset).mockResolvedValue({
    dataset_id: "ds-1",
    path: "/datasets/ds-1/dataset.jsonl",
    samples: 1,
    rows: [],
  });
  vi.mocked(generateTraining).mockResolvedValue({
    config_path: "/datasets/ds-1/training/config.json",
    script_path: "/datasets/ds-1/training/train_unsloth.py",
    requirements_path: "/datasets/ds-1/training/requirements.txt",
    config: {},
  } as never);
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("DatasetDialog", () => {
  it("creates a collection only with a name", async () => {
    render(<DatasetDialog onClose={vi.fn()} />);
    const create = screen.getByRole("button", { name: "Create" });
    expect(create).toBeDisabled();
    await userEvent.type(screen.getByLabelText("New collection"), "Icons");
    await userEvent.click(create);
    expect(createDataset).toHaveBeenCalledWith("Icons");
  });

  it("stores the opened picture with exactly what is on the canvas", async () => {
    render(<DatasetDialog onClose={vi.fn()} />);
    await userEvent.click(await screen.findByRole("button", { name: "Add the open picture" }));
    await waitFor(() => expect(addDatasetSample).toHaveBeenCalled());
    const [id, image, svg] = vi.mocked(addDatasetSample).mock.calls[0];
    expect([id, image]).toEqual(["ds-1", SOURCE.image]);
    expect(svg).toContain('fill="#ff0000"');
  });

  it("creates files and shows where they are", async () => {
    render(<DatasetDialog onClose={vi.fn()} />);
    await userEvent.click(await screen.findByText("Files for training"));
    await userEvent.click(screen.getByRole("button", { name: "Export pairs" }));
    expect(await screen.findByText("/datasets/ds-1/dataset.jsonl")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Create training script" }));
    expect(await screen.findByText("/datasets/ds-1/training/train_unsloth.py")).toBeInTheDocument();
  });

  it("deletes a collection only after a confirmation, a pair at once", async () => {
    render(<DatasetDialog onClose={vi.fn()} />);
    await userEvent.click(await screen.findByRole("button", { name: "Delete pair 1" }));
    expect(deleteDatasetSample).toHaveBeenCalledWith("ds-1", "sample-1");
    await userEvent.click(screen.getByRole("button", { name: "Delete collection" }));
    expect(deleteDataset).not.toHaveBeenCalled();
    useUi.getState().question!.answer("action");
    await waitFor(() => expect(deleteDataset).toHaveBeenCalledWith("ds-1"));
  });
});
