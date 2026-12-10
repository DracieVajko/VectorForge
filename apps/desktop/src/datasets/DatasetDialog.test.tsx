import { cleanup, render, screen, waitFor } from "@testing-library/react";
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
  useWorkspace.setState({
    shapes: [
      {
        id: "shape-1",
        name: "shape",
        method: "demo",
        points: 0,
        svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect x="10" y="10" width="80" height="80" fill="#c81e28"/></svg>',
        visible: true,
        locked: false,
        dx: 0,
        dy: 0,
        color: "#c81e28",
      },
    ],
    canvas: { width: 100, height: 100 },
    sourceImage: "data:image/png;base64,AAAA",
  });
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
  cleanup();
  vi.clearAllMocks();
});

describe("DatasetDialog", () => {
  it("lists datasets and their samples", async () => {
    render(<DatasetDialog onClose={() => {}} />);

    expect((await screen.findAllByText("Logos")).length).toBeGreaterThan(0);
    expect(await screen.findByText("1 samples · ds-1")).toBeInTheDocument();
    expect(await screen.findByText("Convert this logo to editable SVG.")).toBeInTheDocument();
  });

  it("creates a dataset only on click", async () => {
    render(<DatasetDialog onClose={() => {}} />);
    await screen.findAllByText("Logos");
    expect(vi.mocked(createDataset)).not.toHaveBeenCalled();

    await userEvent.type(screen.getByPlaceholderText("Logo corpus"), "Icons");
    await userEvent.click(screen.getByRole("button", { name: "Create" }));

    await waitFor(() => expect(vi.mocked(createDataset)).toHaveBeenCalledWith("Icons"));
  });

  it("saves the current raster and composed SVG as a pair", async () => {
    render(<DatasetDialog onClose={() => {}} />);
    await screen.findAllByText("Logos");

    await userEvent.click(
      screen.getByRole("button", { name: "Save current raster + SVG" }),
    );

    await waitFor(() =>
      expect(vi.mocked(addDatasetSample)).toHaveBeenCalledWith(
        "ds-1",
        "data:image/png;base64,AAAA",
        expect.stringContaining("<svg"),
        "Convert this logo to clean, editable SVG.",
      ),
    );
  });

  it("generates an offline training bundle for the selected dataset", async () => {
    render(<DatasetDialog onClose={() => {}} />);
    await screen.findAllByText("Logos");

    await userEvent.click(screen.getByRole("button", { name: "Generate" }));

    await waitFor(() =>
      expect(vi.mocked(generateTraining)).toHaveBeenCalledWith("ds-1", {
        base_model: "unsloth/Qwen2.5-VL-7B-Instruct",
        epochs: 1,
      }),
    );
    expect((await screen.findAllByText(/train_unsloth.py/)).length).toBeGreaterThan(0);
  });
});
