// Fleet > Operators (FR-FLEET-07..09) in the whole app: the list with its columns, licence
// download and export; registering an operator with a licence file (a file that is too large
// is refused first); and an operator account editing its own operator with a masked phone.
//
// Speed: like the Vehicles tests, these skip jsdom's slow visibility checks (D-095).
import { screen, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiSession } from "../../api/session";
import type { Operator } from "../../api/types";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { fakeOperators, NEW_OPERATOR_ID, operator } from "../../test/fleet";

type User = ReturnType<typeof userEvent.setup>;

const HANBIT: Operator = {
  ...operator("operator-hanbit", "Hanbit Transit"),
  phone: "042-555-0100",
  license_file_url: "local:00000000000000000000000000000001.pdf",
};

function operatorsBackend(operators: Operator[], user = USERS.admin) {
  const fake = fakeOperators(operators);
  fakeBackend({ user, extra: fake.routes });
  return fake.calls;
}

function setupUser(): User {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

function button(name: string | RegExp, container: HTMLElement = document.body): HTMLElement {
  return within(container).getByRole("button", { name, hidden: true });
}

async function rowWith(text: string): Promise<HTMLElement> {
  return (await screen.findByText(text, { selector: "td, td *" })).closest("tr") as HTMLElement;
}

async function fill(user: User, field: HTMLElement, text: string) {
  await user.clear(field);
  await user.click(field);
  await user.paste(text);
}

async function drawer(title: string): Promise<HTMLElement> {
  const heading = await screen.findByText(title, {
    selector: ".ant-drawer-title, .ant-drawer-title *",
  });
  return heading.closest(".ant-drawer-content") as HTMLElement;
}

function pdf(name: string, size = 64): File {
  return new File([new Uint8Array(size)], name, { type: "application/pdf" });
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
  Object.assign(URL, { createObjectURL: vi.fn(() => "blob:test"), revokeObjectURL: vi.fn() });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
});

afterEach(() => {
  Reflect.deleteProperty(URL, "createObjectURL");
  Reflect.deleteProperty(URL, "revokeObjectURL");
});

describe("OperatorsPage", () => {
  it("lists operators, downloads a licence, and registers an operator with its licence", async () => {
    const calls = operatorsBackend([HANBIT]);
    const append = vi.spyOn(FormData.prototype, "append");
    const user = setupUser();
    renderAppAt("/fleet/operators");

    const row = await rowWith("Hanbit Transit");
    for (const text of ["1 Test-ro (fictional)", "042-555-0100", "000-00-00000", "Oct 5, 2026"]) {
      expect(within(row).getByText(text)).toBeInTheDocument();
    }
    await user.click(button(/Download/, row));
    expect(await screen.findByText("Saved license_operator-hanbit.pdf")).toBeInTheDocument();
    expect(screen.queryByText("Hanbit Transit", { selector: ".ant-drawer-title *" })).toBeNull();

    await user.click(button(/Register/));
    const form = await drawer("Register operator");
    await fill(user, within(form).getByLabelText("Name"), "Saebit Mobility");
    await fill(user, within(form).getByLabelText("Address"), "7 Test-ro (fictional)");
    await fill(user, within(form).getByLabelText("Phone"), "042-555-0107");
    await fill(user, within(form).getByLabelText("Business registration no."), "000-00-00007");
    // The file chooser is replaced after each choice, so it is looked up each time.
    const chooser = () => form.querySelector("input[type=file]") as HTMLInputElement;
    await user.upload(chooser(), pdf("too-big.pdf", 5 * 1024 * 1024 + 1));
    expect(await within(form).findByText("The file can be at most 5 MB.")).toBeInTheDocument();
    await user.upload(chooser(), pdf("licence.pdf"));
    expect(await within(form).findByText("Selected: licence.pdf")).toBeInTheDocument();
    await user.click(button("Save", form));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.created).toEqual([
      {
        fleet_type: "drt",
        name: "Saebit Mobility",
        address: "7 Test-ro (fictional)",
        phone: "042-555-0107",
        business_reg_no: "000-00-00007",
      },
    ]);
    expect(calls.uploads).toEqual([NEW_OPERATOR_ID]);
    expect(append).toHaveBeenCalledWith("file", expect.objectContaining({ name: "licence.pdf" }));
    expect(await rowWith("Saebit Mobility")).toBeInTheDocument();
  });

  it("lets an operator account edit its own operator without retyping the masked phone", async () => {
    const own = { ...operator("operator-hanbit", "Hanbit Transit"), phone: "042-***-0100" };
    const calls = operatorsBackend([own], USERS.operator);
    const user = setupUser();
    renderAppAt("/fleet/operators");

    await user.click(await rowWith("Hanbit Transit"));
    const details = await drawer("Operator Hanbit Transit");
    expect(screen.queryByRole("button", { name: /Register/, hidden: true })).toBeNull();
    expect(within(details).getByLabelText("Phone")).toHaveValue("042-***-0100");
    expect(within(details).getByText("No file")).toBeInTheDocument();
    await fill(user, within(details).getByLabelText("Name"), "Hanbit Transit Co.");
    await user.click(button("Save", details));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.updated).toEqual([
      { id: "operator-hanbit", body: { name: "Hanbit Transit Co." } },
    ]);
    expect(calls.uploads).toEqual([]);
  });
});
