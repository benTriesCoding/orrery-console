// Administration > Service suspensions (FR-ADM-02) in the whole app: the list with its texts
// and tabs, registering a suspension of some stops (with a server error on a target), editing,
// an ended suspension read-only, and a region official, who only looks.
//
// Speed: these skip jsdom's slow visibility checks (D-095) and each checks one thing (D-107).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import type { ServiceSuspension } from "../../api/types";
import { regionToday } from "../../format";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse } from "../../test/fetch";
import { page } from "../../test/fleet";
import { stop } from "../../test/live";

const TS = "2026-10-23T00:00:00Z";

/** The region's date `days` from today, as "YYYY-MM-DD". The form refuses an end date that
 * has passed, so the active suspension must stay in the future whenever the tests run. */
function daysFromToday(days: number): string {
  const today = Date.parse(`${regionToday("Asia/Seoul")}T00:00:00Z`);
  return new Date(today + days * 86_400_000).toISOString().slice(0, 10);
}

function suspension(id: string, changes: Partial<ServiceSuspension>): ServiceSuspension {
  return {
    id,
    region_id: "region-dj",
    created_at: TS,
    updated_at: TS,
    title: `Title ${id}`,
    scope_type: "region",
    target_ids: [],
    inactive_type: "all_service",
    date_from: "2026-10-24",
    date_to: "2026-10-24",
    time_from: null,
    time_to: null,
    weekdays: [],
    status: "planned",
    created_by_name: "Demo Admin",
    ...changes,
  };
}

const SUSPENSIONS = [
  suspension("market", {
    title: "Night market",
    scope_type: "stop",
    target_ids: ["stop-5"],
    inactive_type: "reservation",
    time_from: "22:00",
    time_to: "26:00",
    weekdays: [4, 5],
  }),
  suspension("storm", { title: "Storm", status: "active", date_to: "2026-10-26" }),
  // Active whenever the tests run, for the edit test (Storm's end date is fixed and past).
  suspension("works", {
    title: "Bridge works",
    status: "active",
    date_from: daysFromToday(-1),
    date_to: daysFromToday(3),
  }),
  suspension("old", { title: "Old works", status: "ended", date_from: "2026-09-01" }),
];

const STOPS = [stop("stop-5", 36.37, 127.35, { code: "DJ5" })];

interface Calls {
  listQueries: URLSearchParams[];
  created: unknown[];
  updated: unknown[];
}

function suspensionsBackend(user = USERS.admin, failTarget = false): Calls {
  const calls: Calls = { listQueries: [], created: [], updated: [] };
  fakeBackend({
    user,
    extra: {
      "GET /api/v1/suspensions": (request) => {
        const params = new URL(request.url).searchParams;
        calls.listQueries.push(params);
        const status = params.get("status");
        return jsonResponse(page(SUSPENSIONS.filter((item) => !status || item.status === status)));
      },
      "POST /api/v1/suspensions": async (request) => {
        const body = (await request.json()) as Partial<ServiceSuspension>;
        calls.created.push(body);
        if (failTarget) {
          return jsonResponse(
            {
              type: "urn:orrery:problem:validation",
              title: "Validation failed",
              status: 422,
              errors: [
                {
                  field: "target_ids.0",
                  message: "Not one of this region's",
                  code: "unknown_target",
                },
              ],
            },
            422,
          );
        }
        return jsonResponse(suspension("new", body), 201);
      },
      "PATCH /api/v1/suspensions/works": async (request) => {
        const body = (await request.json()) as Partial<ServiceSuspension>;
        calls.updated.push(body);
        return jsonResponse({ ...SUSPENSIONS[2], ...body });
      },
      "GET /api/v1/stops": () => jsonResponse(page(STOPS)),
    },
  });
  return calls;
}

function setupUser() {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

async function rowWith(text: string): Promise<HTMLElement> {
  return (await screen.findByText(text, { selector: "td, td *" })).closest("tr") as HTMLElement;
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("SuspensionsPage", () => {
  it("lists suspensions with what, which calls, when and who", async () => {
    suspensionsBackend();
    renderAppAt("/admin/suspensions");

    const market = await rowWith("Night market");
    for (const text of ["Planned", "Stops", "Reservations", "Oct 24, 2026", "22:00–26:00"]) {
      expect(within(market).getByText(text)).toBeInTheDocument();
    }
    expect(within(market).getByText("Fri, Sat")).toBeInTheDocument();
    expect(within(market).getByText("Demo Admin")).toBeInTheDocument();
    expect(await within(market).findByText("DJ5 Stop stop-5")).toBeInTheDocument();
    const storm = await rowWith("Storm");
    expect(within(storm).getByText("Oct 24, 2026 – Oct 26, 2026")).toBeInTheDocument();
    expect(within(storm).getAllByText("Whole region")).toHaveLength(2);
    expect(within(storm).getByText("All day")).toBeInTheDocument();
    expect(within(storm).getByText("Every day")).toBeInTheDocument();
  });

  it("filters by tab", async () => {
    const calls = suspensionsBackend();
    const user = setupUser();
    const { router } = renderAppAt("/admin/suspensions");
    await rowWith("Storm");

    await user.click(screen.getByRole("tab", { name: "Ended" }));

    await waitFor(() => expect(calls.listQueries.at(-1)?.get("status")).toBe("ended"));
    expect(router.state.location.search).toBe("?status=ended");
    expect(screen.queryByText("Storm")).not.toBeInTheDocument();
  });

  it("registers a suspension of chosen stops and shows a target the server refused", async () => {
    const calls = suspensionsBackend(USERS.admin, true);
    const user = setupUser();
    renderAppAt("/admin/suspensions");
    await rowWith("Storm");

    await user.click(screen.getByText("Register suspension", { selector: "button *" }));
    const drawer = await screen.findByRole("dialog");
    await user.type(within(drawer).getByLabelText("Title"), "Market night");
    await user.click(within(drawer).getByLabelText("Stops"));
    await user.click(within(drawer).getByLabelText("Reservations"));
    await user.click(within(drawer).getByRole("combobox", { name: "Stops to suspend" }));
    const option = await waitFor(() => {
      const element = document.querySelector<HTMLElement>(
        '.ant-select-item-option[title="DJ5 Stop stop-5"]',
      );
      expect(element).not.toBeNull();
      return element as HTMLElement;
    });
    await user.click(option);
    await user.click(within(drawer).getByLabelText("Fri"));
    await user.type(within(drawer).getByLabelText("From (HH:MM)"), "22:00");
    await user.type(within(drawer).getByLabelText("Until (HH:MM)"), "26:00");
    await user.click(within(drawer).getByText("Register suspension", { selector: "button *" }));

    await waitFor(() => expect(calls.created).toHaveLength(1));
    const today = regionToday("Asia/Seoul");
    expect(calls.created[0]).toEqual({
      title: "Market night",
      scope_type: "stop",
      target_ids: ["stop-5"],
      inactive_type: "reservation",
      date_from: today,
      date_to: today,
      time_from: "22:00",
      time_to: "26:00",
      weekdays: [4],
    });
    expect(
      await within(drawer).findByText("Choose service areas, stops or vehicles of this region."),
    ).toBeInTheDocument();
  });

  it("checks the time window in the browser", async () => {
    const calls = suspensionsBackend();
    const user = setupUser();
    renderAppAt("/admin/suspensions");
    await rowWith("Storm");

    await user.click(screen.getByText("Register suspension", { selector: "button *" }));
    const drawer = await screen.findByRole("dialog");
    await user.type(within(drawer).getByLabelText("Title"), "Half a window");
    await user.type(within(drawer).getByLabelText("From (HH:MM)"), "22:00");
    await user.click(within(drawer).getByText("Register suspension", { selector: "button *" }));

    expect(
      await within(drawer).findByText("Give both times, or neither (all day)."),
    ).toBeInTheDocument();
    expect(calls.created).toHaveLength(0);
  });

  it("edits an active suspension and shows an ended one read-only", async () => {
    const calls = suspensionsBackend();
    const user = setupUser();
    renderAppAt("/admin/suspensions");

    await user.click(await rowWith("Bridge works"));
    const drawer = await screen.findByRole("dialog", { name: /Edit suspension: Bridge works/ });
    const title = within(drawer).getByLabelText("Title");
    await user.clear(title);
    await user.type(title, "Bridge works, phase 2");
    await user.click(within(drawer).getByText("Save", { selector: "button *" }));
    await waitFor(() => expect(calls.updated).toHaveLength(1));
    expect(calls.updated[0]).toMatchObject({
      title: "Bridge works, phase 2",
      scope_type: "region",
    });

    await user.click(await rowWith("Old works"));
    const ended = await screen.findByRole("dialog", { name: /Suspension: Old works/ });
    expect(within(ended).getByText(/has ended/)).toBeInTheDocument();
    expect(within(ended).queryByText("Save", { selector: "button *" })).not.toBeInTheDocument();
  });

  it("lets region officials look but not register or edit", async () => {
    suspensionsBackend(USERS.region);
    const user = setupUser();
    renderAppAt("/admin/suspensions");

    await user.click(await rowWith("Storm"));
    expect(
      screen.queryByText("Register suspension", { selector: "button *" }),
    ).not.toBeInTheDocument();
    const drawer = await screen.findByRole("dialog", { name: /Suspension: Storm/ });
    expect(within(drawer).queryByText("Save", { selector: "button *" })).not.toBeInTheDocument();
  });
});
