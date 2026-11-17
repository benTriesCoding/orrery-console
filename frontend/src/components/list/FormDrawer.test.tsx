// The form drawer (FR-LIST-06): field errors from the server next to their fields, a toast
// on success, and a warning before unsaved changes are thrown away.
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App as AntApp, Form, Input } from "antd";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../../api/problem";
import { applyLocale } from "../../i18n";
import { renderWithQuery } from "../../test/render";
import { FormDrawer } from "./FormDrawer";

interface Values {
  plate_number: string;
}

function PlateForm({
  onSubmit,
  onClose,
}: {
  onSubmit: (values: Values) => Promise<unknown>;
  onClose: () => void;
}) {
  const [form] = Form.useForm<Values>();
  return (
    <FormDrawer<Values>
      open
      title="Vehicle"
      form={form}
      initialValues={{ plate_number: "00바1001" }}
      fields={["plate_number"]}
      onSubmit={onSubmit}
      onClose={onClose}
    >
      <Form.Item name="plate_number" label="Plate number" rules={[{ required: true }]}>
        <Input />
      </Form.Item>
    </FormDrawer>
  );
}

function renderForm(onSubmit: (values: Values) => Promise<unknown>) {
  const onClose = vi.fn();
  renderWithQuery(
    <AntApp>
      <PlateForm onSubmit={onSubmit} onClose={onClose} />
    </AntApp>,
  );
  return { onClose };
}

beforeEach(() => {
  applyLocale("en");
});

describe("FormDrawer", () => {
  it("shows the server's field error under the field and stays open", async () => {
    const user = userEvent.setup();
    const taken = new ApiError(422, "validation", {
      type: "urn:orrery:problem:validation",
      title: "Validation failed",
      status: 422,
      errors: [{ field: "plate_number", message: "taken", code: "plate_taken" }],
    });
    const { onClose } = renderForm(() => Promise.reject(taken));

    await user.click(await screen.findByRole("button", { name: "Save" }));

    expect(
      await screen.findByText("This plate number is already registered in this region."),
    ).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("confirms a save with a toast and closes", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn(() => Promise.resolve());
    const { onClose } = renderForm(onSubmit);

    await user.clear(await screen.findByLabelText("Plate number"));
    await user.type(screen.getByLabelText("Plate number"), "00바1002");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(onSubmit).toHaveBeenCalledWith({ plate_number: "00바1002" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("closes at once when nothing was changed", async () => {
    const user = userEvent.setup();
    const { onClose } = renderForm(() => Promise.resolve());

    await user.click(await screen.findByLabelText("Plate number"));
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("The changes in this form have not been saved.")).toBeNull();
  });

  it("asks before throwing away unsaved changes", async () => {
    const user = userEvent.setup();
    const { onClose } = renderForm(() => Promise.resolve());

    await user.type(await screen.findByLabelText("Plate number"), "9");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(
      await screen.findByText("The changes in this form have not been saved."),
    ).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Discard" }));

    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
