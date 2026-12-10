import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ModelCenterDialog from "./ModelCenterDialog";
import { fetchHardware, fetchModels, installModel, removeModel } from "../services/api";

vi.mock("../services/api", () => ({
  fetchHardware: vi.fn(),
  fetchModels: vi.fn(),
  installModel: vi.fn(),
  removeModel: vi.fn(),
}));

const hardware = {
  cpu: "Test CPU",
  cores: 4,
  ram_gb: 16,
  gpus: [],
  npu: false,
  storage_free_gb: 100,
  max_vram_gb: 0,
} as never;

const catalogObject = {
  available: [
    {
      id: "vision.test",
      name: "Test Vision",
      category: "vision",
      capabilities: ["vision.understanding"],
      license: "MIT",
      size_bytes: 1024,
    },
  ],
  compatible: ["vision.test"],
  installed: [],
  installed_error: null,
  warnings: [],
};
const catalog = catalogObject as never;

beforeEach(() => {
  vi.mocked(fetchHardware).mockResolvedValue(hardware);
  vi.mocked(fetchModels).mockResolvedValue(catalog);
  vi.mocked(installModel).mockResolvedValue({
    id: "vision.test",
    path: "/models/vision.test/model.bin",
    sha256: "0",
    size_bytes: 1024,
    installed_at: "now",
  });
  vi.mocked(removeModel).mockResolvedValue(undefined);
});

describe("ModelCenterDialog", () => {
  it("installs a model only on an explicit click", async () => {
    render(<ModelCenterDialog onClose={() => {}} />);
    const button = await screen.findByRole("button", { name: "Install" });
    expect(vi.mocked(installModel)).not.toHaveBeenCalled();

    await userEvent.click(button);

    expect(vi.mocked(installModel)).toHaveBeenCalledWith("vision.test");
  });

  it("removes an installed model", async () => {
    const installed = {
      ...catalogObject,
      installed: [
        {
          id: "vision.test",
          path: "/models/vision.test/model.bin",
          sha256: "0",
          size_bytes: 1024,
          installed_at: "now",
        },
      ],
    } as never;
    vi.mocked(fetchModels).mockResolvedValue(installed);

    render(<ModelCenterDialog onClose={() => {}} />);
    const button = await screen.findByRole("button", { name: "Remove" });
    await userEvent.click(button);

    expect(vi.mocked(removeModel)).toHaveBeenCalledWith("vision.test");
  });
});
