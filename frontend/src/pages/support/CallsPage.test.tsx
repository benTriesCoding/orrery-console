// Customer center > Calls (FR-CS-01..03) in the whole app: the list with its columns and the
// In progress tab in the URL; registering a call for a found passenger with the expected wait
// shown before confirming; cancelling a call with a reason; and the read-only view of a role
// that may only look (Register and Cancel are not offered).
//
// Speed: like the fleet page tests, these skip jsdom's slow visibility checks (D-095).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse } from "../../test/fetch";
import { stop } from "../../test/live";
import { call, fakeCalls, passenger } from "../../test/riders";

type User = ReturnType<typeof userEvent.setup>;

const STOPS = [
  stop("stop-1", 36.37, 127.35, { code: "DJ1", name: { en: "Science Gate", ko: "과학 정문" } }),
  stop("stop-2", 36.372, 127.352, { code: "DJ2", name: { en: "Market Lane", ko: "시장길" } }),
];
const RIDER = passenger("p1", "DJ000101");
const WAITING = call("c1", {
  status: "waiting_pickup",
  picked_up_at: null,
  pickup_window_from: "2026-10-10T00:10:00Z",
  pickup_window_until: "2026-10-10T00:20:00Z",
});

function callsBackend(user = USERS.counselor) {
  const fake = fakeCalls([WAITING], [RIDER]);
  fakeBackend({
    user,
    extra: {
      ...fake.routes,
      "GET /api/v1/stops": () => jsonResponse({ items: STOPS, total: 2, page: 1, page_size: 100 }),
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

async function drawer(title: string): Promise<HTMLElement> {
  const heading = await screen.findByText(title, {
    selector: ".ant-drawer-title, .ant-drawer-title *",
  });
  return heading.closest(".ant-drawer-content") as HTMLElement;
}

/** Open a select in the drawer and pick an option by its text. */
async function choose(user: User, form: HTMLElement, label: string, option: string | RegExp) {
  await user.click(within(form).getByLabelText(label));
  const options = await screen.findAllByText(option, { selector: ".ant-select-item-option *" });
  await user.click(options.at(-1) as HTMLElement);
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("CallsPage", () => {
  it("lists calls with the rider, vehicle and stops, and filters by tab", async () => {
    const calls = callsBackend();
    const user = setupUser();
    const { router } = renderAppAt("/support/calls");

    const row = await rowWith("Rider 101");
    for (const text of ["DJ000101", "1001", "Vehicle on its way", "00바1001", "V1", "App"]) {
      expect(within(row).getByText(text)).toBeInTheDocument();
    }
    expect(await within(row).findByText("DJ1 · Science Gate")).toBeInTheDocument();
    expect(within(row).getByText("Window 09:10–09:20")).toBeInTheDocument(); // D-194

    await user.click(screen.getByRole("tab", { name: "In progress", hidden: true }));
    await waitFor(() => expect(router.state.location.search).toBe("?stage=in_progress"));
    await waitFor(() => expect(calls.listQueries.at(-1)?.get("stage")).toBe("in_progress"));
  });

  it("registers a call after showing the expected wait", async () => {
    const calls = callsBackend();
    const user = setupUser();
    renderAppAt("/support/calls");
    await rowWith("Rider 101");

    await user.click(button(/Register call/));
    const form = await drawer("Register a call");
    await user.click(within(form).getAllByRole("combobox", { hidden: true })[0] as HTMLElement);
    await user.paste("DJ000101");
    const found = await screen.findAllByText(/DJ000101 · Rider 101/, {
      selector: ".ant-select-item-option *",
    });
    await user.click(found.at(-1) as HTMLElement);
    await choose(user, form, "Pickup stop", "DJ1 · Science Gate");
    await choose(user, form, "Drop-off stop", "DJ2 · Market Lane");
    await user.click(button("Check wait", form));

    expect(await within(form).findByText(/Expected wait about 5 min \(V1\)/)).toBeInTheDocument();
    expect(within(form).getByText(/pickup between 09:10 and 09:20/)).toBeInTheDocument();
    expect(calls.created).toEqual([]);
    await user.click(button("Register call", form));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    const body = {
      passenger_id: "p1",
      booking_type: "on_demand",
      channel: "phone",
      pickup_stop_id: "stop-1",
      dropoff_stop_id: "stop-2",
      party_size: 1,
      reserved_for: null,
    };
    expect(calls.estimates).toEqual([body]);
    expect(calls.created).toEqual([body]);
  });

  it("cancels a call with a reason", async () => {
    const calls = callsBackend();
    const user = setupUser();
    renderAppAt("/support/calls");

    await user.click(await rowWith("Rider 101"));
    const details = await drawer("Call of DJ000101");
    expect(within(details).getByText("09:10–09:20")).toBeInTheDocument();
    await user.click(button("Cancel call", details));
    const question = await screen.findByText("Cancel this call?");
    const modal = question.closest(".ant-modal-content") as HTMLElement;
    await choose(user, modal, "Cancel reason", "Duplicate call");
    await user.click(button("Cancel call", modal));

    expect(await screen.findByText("Call cancelled")).toBeInTheDocument();
    expect(calls.cancelled).toEqual([{ id: "c1", body: { reason: "duplicate" } }]);
    expect(await within(details).findByText("Cancelled by rider")).toBeInTheDocument();
  });

  it("offers neither Register nor Cancel to a role that may only look", async () => {
    callsBackend(USERS.region);
    const user = setupUser();
    renderAppAt("/support/calls");

    await user.click(await rowWith("Rider 101"));
    const details = await drawer("Call of DJ000101");

    expect(screen.queryByRole("button", { name: /Register call/, hidden: true })).toBeNull();
    expect(within(details).queryByRole("button", { name: "Cancel call", hidden: true })).toBeNull();
  });
});
