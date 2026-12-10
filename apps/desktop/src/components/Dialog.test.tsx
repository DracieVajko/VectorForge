import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import Dialog from "./Dialog";

describe("Dialog", () => {
  it("renders the title and content", () => {
    render(
      <Dialog title="Model Center" onClose={() => {}}>
        <p>choose a model</p>
      </Dialog>,
    );
    expect(screen.getByRole("dialog", { name: "Model Center" })).toBeInTheDocument();
    expect(screen.getByText("choose a model")).toBeInTheDocument();
  });

  it("closes on Escape", async () => {
    const onClose = vi.fn();
    render(
      <Dialog title="Settings" onClose={onClose}>
        <p>body</p>
      </Dialog>,
    );
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("closes on a backdrop click but not on content", async () => {
    const onClose = vi.fn();
    const { container } = render(
      <Dialog title="Settings" onClose={onClose}>
        <button type="button">inside</button>
      </Dialog>,
    );
    await userEvent.click(screen.getByRole("button", { name: "inside" }));
    expect(onClose).not.toHaveBeenCalled();
    await userEvent.click(container.firstElementChild as HTMLElement);
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
