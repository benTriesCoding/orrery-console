// Passengers (FR-PAX-01..03) in the whole app: the list with masked contact data, a filter in
// the URL and export; the drawer with the calls, inquiries and an audited "Show contact details"
// for administrators (not offered to counselors); and a link that opens a passenger.
//
// Speed: like the fleet page tests, these skip jsdom's slow visibility checks (D-095).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { call, fakePassengers, inquiry, passenger } from "../../test/riders";
import { passengerLink } from "./links";

type User = ReturnType<typeof userEvent.setup>;

const RIDERS = [
  passenger("p1", "DJ000101"),
  passenger("p2", "DJ000102", { is_minor: true, signup_type: "staff_registered", email: null }),
];

function passengersBackend(user = USERS.admin) {
  const fake = fakePassengers(
    RIDERS,
    [
      call("c1", { passenger_id: "p1", status: "completed" }),
      call("c2", { passenger_id: "p1", status: "cancelled_rider", vehicle_name: null }),
    ],
    [inquiry("q1", { passenger_id: "p1" })],
  );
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

async function drawer(title: string): Promise<HTMLElement> {
  const heading = await screen.findByText(title, {
    selector: ".ant-drawer-title, .ant-drawer-title *",
  });
  return heading.closest(".ant-drawer-content") as HTMLElement;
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

describe("PassengersPage", () => {
  it("lists passengers with masked contacts, filters by minor and exports", async () => {
    const calls = passengersBackend();
    const user = setupUser();
    const { router } = renderAppAt("/passengers");

    const first = await rowWith("DJ000101");
    for (const text of ["Rider 101", "N", "App (phone)", "ri***@example.com", "010-****-1001"]) {
      expect(within(first).getByText(text)).toBeInTheDocument();
    }
    const second = await rowWith("DJ000102");
    expect(within(second).getByText("Y")).toBeInTheDocument();
    expect(within(second).getByText("Registered by staff")).toBeInTheDocument();

    await user.click(screen.getAllByLabelText("Minor")[0] as HTMLElement);
    const options = await screen.findAllByText("Y", { selector: ".ant-select-item-option *" });
    await user.click(options.at(-1) as HTMLElement);
    await user.type(screen.getByLabelText("Search for"), "{Enter}");
    await waitFor(() => expect(router.state.location.search).toBe("?is_minor=true"));
    await waitFor(() => expect(calls.listQueries.at(-1)?.get("is_minor")).toBe("true"));
    await user.click(button(/Export to Excel/));
    expect(await screen.findByText("Saved passengers_DJ_20261010-0930.xlsx")).toBeInTheDocument();
  });

  it("shows the call history and reveals the contact for administrators", async () => {
    const calls = passengersBackend();
    const user = setupUser();
    renderAppAt("/passengers");

    await user.click(await rowWith("DJ000101"));
    const details = await drawer("Passenger DJ000101");
    expect(await within(details).findByText("Cancelled by rider")).toBeInTheDocument();
    expect(within(details).getByText("Completed")).toBeInTheDocument();
    expect(within(details).getByText("ri***@example.com")).toBeInTheDocument();
    expect(await within(details).findByText("Lost umbrella")).toBeInTheDocument();
    await user.click(button(/Show contact details/, details));

    expect(await within(details).findByText("rider.one@example.com")).toBeInTheDocument();
    expect(within(details).getByText(/This was recorded in the audit log/)).toBeInTheDocument();
    expect(calls.revealed).toEqual(["p1"]);
  });

  it("offers no reveal to counselors, and opens a passenger from a link", async () => {
    passengersBackend(USERS.counselor);
    renderAppAt(passengerLink("DJ000102"));

    const details = await drawer("Passenger DJ000102");
    expect(
      within(details).queryByRole("button", { name: /Show contact details/, hidden: true }),
    ).toBeNull();
    expect(within(details).getByText("Registered by staff")).toBeInTheDocument();
  });
});
