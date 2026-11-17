// Fleet > Vehicles (FR-FLEET-01..06) in the whole app: the list with filters, status tabs and
// export; registering with browser- and server-side checks; editing; status actions; the
// last 20 trips; and what a read-only role sees.
//
// Speed: Ant Design adds many style sheets, and jsdom is slow to work out whether an element
// is visible. So these tests skip that check (pointerEventsCheck, hidden: true) for elements
// that are plainly on screen, and fill fields by pasting instead of typing letter by letter.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, REGION_DJ, USERS } from "../../test/backend";
import { jsonResponse, problemResponse } from "../../test/fetch";
import { fakeFleet, operator, page, trip } from "../../test/fleet";
import { stop, vehicle } from "../../test/live";

type User = ReturnType<typeof userEvent.setup>;

const OPERATORS = [
  operator("operator-hanbit", "Hanbit Transit"),
  operator("operator-b", "Bada Bus"),
];
const DAEJEON_PLATES = "^([가-힣]{2})?\\d{2,3}[가-힣]\\d{4}$";

function fleetBackend(options: Parameters<typeof fakeFleet>[0] = {}, user = USERS.admin) {
  const fleet = fakeFleet({
    operators: OPERATORS,
    vehicles: [
      vehicle("v1"),
      { ...vehicle("v2"), operator_id: "operator-b", status: "maintenance" },
    ],
    ...options,
  });
  fakeBackend({
    user,
    regions: [{ ...REGION_DJ, plate_pattern: DAEJEON_PLATES }],
    extra: {
      ...fleet.routes,
      "GET /api/v1/stops": () =>
        jsonResponse(page([stop("stop-1", 36.37, 127.35), stop("stop-2", 36.372, 127.352)])),
    },
  });
  return fleet.calls;
}

function setupUser(): User {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

/** A button by its name, without the slow visibility check. */
function button(name: string | RegExp, container: HTMLElement = document.body): HTMLElement {
  return within(container).getByRole("button", { name, hidden: true });
}

/** The table row that shows a text. */
async function rowWith(text: string): Promise<HTMLElement> {
  return (await screen.findByText(text, { selector: "td, td *" })).closest("tr") as HTMLElement;
}

/** Replace a field's text at once. */
async function fill(user: User, field: HTMLElement, text: string) {
  await user.clear(field);
  await user.click(field);
  await user.paste(text);
}

/** Fill the register form (fuel and unit keep their defaults: electric, km/kWh). */
async function fillVehicle(
  user: User,
  form: HTMLElement,
  { plate, seats }: { plate: string; seats: string },
) {
  await fill(user, within(form).getByLabelText("Name"), "DJ09");
  await fill(user, within(form).getByLabelText("Plate number"), plate);
  await fill(user, within(form).getByLabelText("Model"), "Test Van");
  await fill(user, within(form).getByLabelText("Model year"), "2025");
  await fill(user, within(form).getByLabelText("Seats"), seats);
  await fill(user, within(form).getByLabelText("Fuel efficiency"), "1.1");
}

/** The open drawer with this title. */
async function drawer(title: string): Promise<HTMLElement> {
  const heading = await screen.findByText(title, {
    selector: ".ant-drawer-title, .ant-drawer-title *",
  });
  return heading.closest(".ant-drawer-content") as HTMLElement;
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

afterEach(() => {
  Reflect.deleteProperty(URL, "createObjectURL");
  Reflect.deleteProperty(URL, "revokeObjectURL");
});

describe("VehiclesPage", () => {
  it("lists vehicles, filters them by status tab and search, and exports the filtered list", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:test"), revokeObjectURL: vi.fn() });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const calls = fleetBackend();
    const user = setupUser();
    const { router } = renderAppAt("/fleet/vehicles");

    const row = await rowWith("V1");
    for (const text of [
      "Hanbit Transit",
      "00가0000",
      "Test Van",
      "2025",
      "Electric",
      "5 km/kWh",
      "Active",
    ]) {
      expect(within(row).getByText(text)).toBeInTheDocument();
    }
    expect(within(await rowWith("V2")).getByText("Bada Bus")).toBeInTheDocument();
    expect(screen.getByText("2 items")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Maintenance", hidden: true }));
    await waitFor(() => expect(router.state.location.search).toBe("?status=maintenance"));
    await user.type(screen.getByLabelText("Search for"), "1001{Enter}");

    await waitFor(() => expect(router.state.location.search).toBe("?status=maintenance&q=1001"));
    await waitFor(() =>
      expect(Object.fromEntries(calls.vehicleQueries.at(-1) ?? [])).toEqual({
        page: "1",
        page_size: "20",
        q: "1001",
        status: "maintenance",
        region_id: "region-dj",
      }),
    );

    await user.click(button(/Export to Excel/));
    expect(await screen.findByText("Saved vehicles_DJ_20261010-0930.xlsx")).toBeInTheDocument();
    expect(calls.exportQueries[0]?.get("status")).toBe("maintenance");
  });

  it("checks the register form in the browser before sending it", async () => {
    const calls = fleetBackend({ operators: OPERATORS.slice(0, 1) });
    const user = setupUser();
    renderAppAt("/fleet/vehicles");

    await rowWith("V1");
    await user.click(button(/Register/));
    const form = await drawer("Register vehicle");
    await fillVehicle(user, form, { plate: "AB-1234", seats: "61" });
    await user.click(button("Save", form));

    expect(
      await within(form).findByText("This plate number does not match the region's format."),
    ).toBeInTheDocument();
    expect(within(form).getByText("Must be at most 60.")).toBeInTheDocument();
    expect(calls.created).toEqual([]);
  });

  it("shows the server's field error, then registers the vehicle", async () => {
    let answers = 0;
    const calls = fleetBackend({
      operators: OPERATORS.slice(0, 1),
      createResponse: () =>
        answers++ === 0
          ? problemResponse(422, "validation", {
              errors: [{ field: "plate_number", message: "taken", code: "plate_taken" }],
            })
          : undefined,
    });
    const user = setupUser();
    renderAppAt("/fleet/vehicles");

    await rowWith("V1");
    await user.click(button(/Register/));
    const form = await drawer("Register vehicle");
    await fillVehicle(user, form, { plate: "00바1009", seats: "12" });
    await user.click(button("Save", form));
    expect(
      await within(form).findByText("This plate number is already registered in this region."),
    ).toBeInTheDocument();

    await fill(user, within(form).getByLabelText("Plate number"), "00바1010");
    await user.click(button("Save", form));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.created.at(-1)).toEqual({
      operator_id: "operator-hanbit", // the only operator is chosen already
      display_name: "DJ09",
      plate_number: "00바1010",
      model: "Test Van",
      model_year: 2025,
      capacity: 12,
      wheelchair_spaces: 0,
      fuel_type: "electric",
      fuel_efficiency: 1.1,
      fuel_efficiency_unit: "km_per_kwh",
      fleet_type: "drt",
    });
    expect(await rowWith("DJ09")).toBeInTheDocument();
  });

  it("opens a vehicle with its last 20 trips and saves only what changed", async () => {
    const calls = fleetBackend({ trips: [trip("t1")] });
    const user = setupUser();
    renderAppAt("/fleet/vehicles");

    await user.click(await rowWith("V1"));
    const details = await drawer("Vehicle V1");
    expect(within(details).getByLabelText("Seats")).toHaveValue("8");
    expect(await within(details).findByText("STOP-1 → STOP-2")).toBeInTheDocument();
    expect(within(details).getByText("4.2 km")).toBeInTheDocument();
    expect(within(details).getByText("Open in Trip history")).toHaveAttribute(
      "href",
      "/operations/history?vehicle_id=v1",
    );
    expect(Object.fromEntries(calls.tripQueries[0] ?? [])).toMatchObject({
      vehicle_id: "v1",
      page_size: "20",
      sort: "started_at:desc",
    });

    await fill(user, within(details).getByLabelText("Seats"), "12");
    await user.click(button("Save", details));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.updated).toEqual([{ id: "v1", body: { capacity: 12 } }]);
  });

  it("deactivates a vehicle after a confirmation", async () => {
    const calls = fleetBackend();
    const user = setupUser();
    renderAppAt("/fleet/vehicles");

    await user.click(await rowWith("V1"));
    const details = await drawer("Vehicle V1");
    await user.click(button("Deactivate", details));
    const question = await screen.findByText(
      "The vehicle leaves the live map, and calls assigned to it are cancelled.",
    );
    const dialog = question.closest(".ant-modal") as HTMLElement;
    expect(dialog).toHaveTextContent("Deactivate V1?");
    await user.click(button("Deactivate", dialog));

    expect(await screen.findByText("V1: Inactive")).toBeInTheDocument();
    expect(calls.statuses).toEqual([{ id: "v1", status: "inactive" }]);
    expect(button("Activate", details)).toBeInTheDocument();
    expect(within(details).getByText("Inactive")).toBeInTheDocument();
  });

  it("is read-only for a region official: export, but no register, save or status actions", async () => {
    fleetBackend({}, USERS.region);
    const user = setupUser();
    renderAppAt("/fleet/vehicles");

    await user.click(await rowWith("V1"));
    const details = await drawer("Vehicle V1");

    expect(button(/Export to Excel/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Register/, hidden: true })).toBeNull();
    expect(within(details).getByLabelText("Seats")).toBeDisabled();
    expect(within(details).queryByRole("button", { name: "Save", hidden: true })).toBeNull();
    expect(within(details).queryByRole("button", { name: "Deactivate", hidden: true })).toBeNull();
  });
});
