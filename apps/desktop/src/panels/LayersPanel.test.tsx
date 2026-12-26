import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it } from "vitest";

import { useWorkspace } from "../stores/workspace";
import { artwork, shape } from "../test/artwork";
import LayersPanel from "./LayersPanel";

const layers = () => useWorkspace.getState().artwork!.shapes;

beforeEach(() => {
  useWorkspace.getState().load(artwork(shape(), shape({ id: "b", name: "Circle" })), null);
  render(<LayersPanel />);
});

it("lists the top layer first and counts them", () => {
  expect(screen.getByText("2 layers")).toBeInTheDocument();
  const items = within(screen.getByRole("list")).getAllByRole("listitem");
  expect(items[0]).toHaveTextContent("Circle");
});

it("hides and locks one layer only", async () => {
  await userEvent.click(screen.getByRole("button", { name: "Hide Circle" }));
  await userEvent.click(screen.getByRole("button", { name: "Lock Circle" }));
  expect(layers()[1]).toMatchObject({ visible: false, locked: true });
  expect(layers()[0]).toMatchObject({ visible: true, locked: false });
});

it("renames, reorders, annotates and deletes the chosen layer", async () => {
  await userEvent.click(screen.getByRole("button", { name: "Circle" }));
  await userEvent.type(screen.getByLabelText("Name"), "!");
  expect(layers()[1].name).toBe("Circle!");
  await userEvent.click(screen.getByRole("button", { name: "Backward" }));
  expect(layers()[0].id).toBe("b");
  await userEvent.click(screen.getByText("Note"));
  await userEvent.selectOptions(screen.getByLabelText("What it is"), "logo");
  await userEvent.type(screen.getByLabelText("Text of the note"), "main mark");
  await userEvent.tab();
  expect(useWorkspace.getState().artwork!.notes[0]).toMatchObject({ layer_id: "b", kind: "logo", text: "main mark" });
  await userEvent.click(screen.getByRole("button", { name: "Delete" }));
  expect(layers()).toHaveLength(1);
  expect(useWorkspace.getState().artwork!.notes).toHaveLength(0);
});
