// Fleet > Drivers (FR-FLEET-10..12) in the whole app: the list with operator and vehicle
// names, the status tabs and export; registering a driver with a default vehicle of the chosen
// operator; Register waiting for the operator list; and an operator account deactivating its
// own driver after a confirmation.
//
// Speed: like the Vehicles tests, these skip jsdom's slow visibility checks (D-095), and each
// test checks one thing, so none comes near the test timeout on a slow machine (D-107).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiSession } from "../../api/session";
import type { Driver } from "../../api/types";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse } from "../../test/fetch";
import { driver, fakeDrivers, operator, page } from "../../test/fleet";
import { vehicle } from "../../test/live";

type User = ReturnType<typeof userEvent.setup>;

const OPERATORS = [
  operator("operator-hanbit", "Hanbit Transit"),
  operator("operator-b", "Bada Bus"),
];
const VEHICLES = [vehicle("v1"), { ...vehicle("v2"), operator_id: "operator-b" }];

function driversBackend(drivers: Driver[], user = USERS.admin) {
  const fake = fakeDrivers(drivers);
  fakeBackend({
    user,
    extra: {
      ...fake.routes,
      "GET /api/v1/operators": () => jsonResponse(page(OPERATORS)),
      "GET /api/v1/vehicles": () => jsonResponse(page(VEHICLES)),
    },
  });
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

/** Open a select in the drawer and pick an option by its text. */
async function choose(user: User, form: HTMLElement, label: string, option: string) {
  await user.click(within(form).getByLabelText(label));
  const options = await screen.findAllByText(option, { selector: ".ant-select-item-option *" });
  await user.click(options.at(-1) as HTMLElement);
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

describe("DriversPage", () => {
  it("lists drivers with operator and vehicle names, filters by status and exports", async () => {
    const calls = driversBackend([
      driver("d1", "Driver One", { default_vehicle_id: "v1" }),
      driver("d2", "Driver Two", { operator_id: "operator-b", is_active: false }),
    ]);
    const user = setupUser();
    const { router } = renderAppAt("/fleet/drivers");

    const one = await rowWith("Driver One");
    for (const text of ["Hanbit Transit", "010-****-0001", "V1", "Active", "Oct 5, 2026"]) {
      expect(within(one).getByText(text)).toBeInTheDocument();
    }
    const two = await rowWith("Driver Two");
    expect(within(two).getByText("Bada Bus")).toBeInTheDocument();
    expect(within(two).getByText("Inactive")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Inactive", hidden: true }));
    await waitFor(() => expect(router.state.location.search).toBe("?is_active=false"));
    expect(calls.listQueries.at(-1)?.get("is_active")).toBe("false");
    await user.click(button(/Export to Excel/));
    expect(await screen.findByText("Saved drivers_DJ_20261010-0930.xlsx")).toBeInTheDocument();
    expect(calls.exportQueries[0]?.get("is_active")).toBe("false");
  });

  it("registers a driver with a default vehicle of the chosen operator", async () => {
    const calls = driversBackend([driver("d1", "Driver One", { default_vehicle_id: "v1" })]);
    const user = setupUser();
    renderAppAt("/fleet/drivers");
    await rowWith("Driver One");

    await user.click(button(/Register/));
    const form = await drawer("Register driver");
    await choose(user, form, "Operator", "Bada Bus");
    await fill(user, within(form).getByLabelText("Name"), "Driver Three");
    await fill(user, within(form).getByLabelText("Mobile"), "010-0000-0003");
    await choose(user, form, "Default vehicle", "V2"); // only Bada Bus's vehicle is offered
    await user.click(button("Save", form));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.created).toEqual([
      {
        fleet_type: "drt",
        operator_id: "operator-b",
        name: "Driver Three",
        phone: "010-0000-0003",
        default_vehicle_id: "v2",
        is_active: true,
      },
    ]);
  });

  it("keeps Register loading until the operator list has arrived (D-130)", async () => {
    let release = () => {};
    const arrived = new Promise<void>((resolve) => (release = resolve));
    const fake = fakeDrivers([driver("d1", "Driver One")]);
    fakeBackend({
      user: USERS.operator,
      extra: {
        ...fake.routes,
        "GET /api/v1/operators": async () => {
          await arrived;
          return jsonResponse(page([OPERATORS[0]]));
        },
        "GET /api/v1/vehicles": () => jsonResponse(page([VEHICLES[0]])),
      },
    });
    const user = setupUser();
    renderAppAt("/fleet/drivers");
    await rowWith("Driver One");

    const register = button(/Register/);
    expect(register).toHaveClass("ant-btn-loading");
    release();
    await waitFor(() => expect(register).not.toHaveClass("ant-btn-loading"));
    await user.click(register);
    const form = await drawer("Register driver");
    // the operator account's only operator is chosen for it
    expect(
      within(form).getByText("Hanbit Transit", { selector: ".ant-select-selection-item" }),
    ).toBeInTheDocument();
  });

  it("lets an operator account deactivate its own driver after a confirmation", async () => {
    const calls = driversBackend([driver("d1", "Driver One")], USERS.operator);
    const user = setupUser();
    renderAppAt("/fleet/drivers");

    await user.click(await rowWith("Driver One"));
    const details = await drawer("Driver Driver One");
    expect(within(details).getByLabelText("Mobile")).toHaveValue("010-****-0001");
    await user.click(button("Deactivate", details));
    const question = await screen.findByText(
      "The driver is no longer assigned to a vehicle in the live service. Past trips keep their driver.",
    );
    await user.click(button("Deactivate", question.closest(".ant-modal") as HTMLElement));

    expect(await screen.findByText("Driver One: Inactive")).toBeInTheDocument();
    expect(calls.updated).toEqual([{ id: "d1", body: { is_active: false } }]);
    expect(button("Activate", details)).toBeInTheDocument();
  });
});
