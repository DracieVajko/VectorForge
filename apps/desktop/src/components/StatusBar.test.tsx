import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { checkSidecarHealth } from "../services/api";
import StatusBar from "./StatusBar";

vi.mock("../services/api", () => ({
  checkSidecarHealth: vi.fn(),
}));

const health = vi.mocked(checkSidecarHealth);

describe("StatusBar", () => {
  it("shows the sidecar as online after a successful health check", async () => {
    health.mockResolvedValue({ status: "ok" } as never);
    render(<StatusBar />);
    expect(await screen.findByText(/Sidecar: online/)).toBeInTheDocument();
  });

  it("shows the sidecar as offline when the health check fails", async () => {
    health.mockRejectedValue(new Error("connection refused"));
    render(<StatusBar />);
    expect(await screen.findByText(/Sidecar: offline/)).toBeInTheDocument();
  });
});
