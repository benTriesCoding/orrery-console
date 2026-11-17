// Operations > Trip history (list) (FR-OPS-10..14) in the whole app: today by default,
// a vehicle chosen from a link, the columns, search with a date preset, the passenger
// links (FR-OPS-13), the route icon that opens the trip on the map, and export.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiSession } from "../../api/session";
import { presetRange } from "../../components/list/datePresets";
import { regionToday } from "../../format";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse } from "../../test/fetch";
import { fakeFleet, operator, page, trip } from "../../test/fleet";
import { stop, vehicle } from "../../test/live";

function tripBackend(user = USERS.admin) {
  const fleet = fakeFleet({
    operators: [operator("operator-hanbit", "Hanbit Transit")],
    vehicles: [vehicle("v1"), vehicle("v2")],
    trips: [
      trip("t1"),
      trip("t2", {
        started_at: "2026-10-10T01:00:00Z",
        ended_at: "2026-10-10T01:20:00Z",
        driver_name: null,
        passenger_ids: [],
        distance_m: 1500,
      }),
    ],
  });
  fakeBackend({
    user,
    extra: {
      ...fleet.routes,
      "GET /api/v1/stops": () =>
        jsonResponse(page([stop("stop-1", 36.37, 127.35), stop("stop-2", 36.372, 127.352)])),
    },
  });
  return fleet.calls;
}

/** The table row that shows a text. */
async function rowWith(text: string): Promise<HTMLElement> {
  return (await screen.findByText(text, { selector: "td, td *" })).closest("tr") as HTMLElement;
}

/** Ant Design's styles make jsdom's visibility checks slow; these tests skip them. */
function setupUser() {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

afterEach(() => {
  Reflect.deleteProperty(URL, "createObjectURL");
  Reflect.deleteProperty(URL, "revokeObjectURL");
});

describe("TripHistoryPage", () => {
  it("shows today's trips of the vehicle in the link, with every column", async () => {
    const calls = tripBackend();
    renderAppAt("/operations/history?vehicle_id=v1");
    const today = regionToday("Asia/Seoul");

    const row = await rowWith("9:10 AM – 9:25 AM");
    for (const text of [
      "V1",
      "Oct 10, 2026",
      "Hanbit Transit",
      "Test Driver",
      "4.2 km",
      "STOP-1 · Stop stop-1",
      "STOP-2 · Stop stop-2",
      "DJ000101",
    ]) {
      expect(within(row).getByText(text)).toBeInTheDocument();
    }
    const noDriver = await rowWith("10:00 AM – 10:20 AM");
    expect(within(noDriver).getByText("1.5 km")).toBeInTheDocument();
    expect(within(noDriver).getAllByText("–")).toHaveLength(2); // no driver, no passengers
    expect(Object.fromEntries(calls.tripQueries.at(-1) ?? [])).toEqual({
      page: "1",
      page_size: "20",
      vehicle_id: "v1",
      date_from: today,
      date_to: today,
      region_id: "region-dj",
    });
    expect(within(row).getByRole("link", { name: "Route", hidden: true })).toHaveAttribute(
      "href",
      "/operations/history/map?operator_id=operator-hanbit&vehicle_id=v1&date=2026-10-10" +
        "&start_time=09%3A10&minutes=30",
    );

    expect(within(row).getByRole("link", { name: "DJ000101", hidden: true })).toHaveAttribute(
      "href",
      "/passengers?q=DJ000101&q_field=public_id&open=DJ000101",
    );
  });

  it("searches a period chosen with a preset, then exports the same list", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:test"), revokeObjectURL: vi.fn() });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const calls = tripBackend();
    const user = setupUser();
    const { router } = renderAppAt("/operations/history");
    await rowWith("Test Driver");
    const week = presetRange("week", regionToday("Asia/Seoul"));

    await user.click(screen.getAllByLabelText("Period")[0] as HTMLElement);
    await user.click(await screen.findByText("1 week"));
    await user.type(screen.getByLabelText("Search for"), "DJ000101{Enter}");

    await waitFor(() =>
      expect(router.state.location.search).toBe(
        `?q=DJ000101&date_from=${week.dateFrom}&date_to=${week.dateTo}`,
      ),
    );
    await user.click(screen.getByRole("button", { name: /Export to Excel/, hidden: true }));

    expect(await screen.findByText("Saved trips_DJ_20261010-0930.xlsx")).toBeInTheDocument();
    expect(Object.fromEntries(calls.exportQueries[0] ?? [])).toMatchObject({
      q: "DJ000101",
      date_from: week.dateFrom,
      date_to: week.dateTo,
    });
  });

  it("has no export for a counselor", async () => {
    tripBackend(USERS.counselor);
    renderAppAt("/operations/history");

    await rowWith("Test Driver");

    expect(screen.queryByRole("button", { name: /Export to Excel/, hidden: true })).toBeNull();
  });
});
