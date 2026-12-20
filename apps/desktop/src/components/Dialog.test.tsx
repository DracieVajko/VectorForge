import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import Dialog from "./Dialog";

afterEach(() => {
  cleanup();
});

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

  it("moves focus into the dialog and traps Tab between its controls", async () => {
    render(
      <Dialog title="Settings" onClose={() => {}}>
        <button type="button">first</button>
        <button type="button">last</button>
      </Dialog>,
    );
    const dialog = screen.getByRole("dialog", { name: "Settings" });
    expect(dialog).toHaveFocus();

    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Close dialog" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "first" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "last" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Close dialog" })).toHaveFocus();

    await userEvent.tab({ shift: true });
    expect(screen.getByRole("button", { name: "last" })).toHaveFocus();
  });

  it("restores focus to the opener when it closes", async () => {
    function Harness() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>
            open dialog
          </button>
          {open && (
            <Dialog title="Settings" onClose={() => setOpen(false)}>
              <button type="button">inside</button>
            </Dialog>
          )}
        </>
      );
    }
    render(<Harness />);
    const opener = screen.getByRole("button", { name: "open dialog" });
    await userEvent.click(opener);
    expect(screen.getByRole("dialog")).toHaveFocus();
    await userEvent.click(screen.getByRole("button", { name: "Close dialog" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });
});
