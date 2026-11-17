// The live dashboard on Home: the region's map with its layers, connected live for the current
// region (FR-DASH-01, FR-DASH-03, FR-DASH-09), the popover of a clicked vehicle (FR-DASH-04),
// the Real-time panel with Track (FR-DASH-06), the event log with click-to-highlight
// (FR-DASH-07/08), the toolbar that changes what the map shows (FR-DASH-02) and the Key stats
// panel (FR-DASH-05). Stops and vehicles paused by a suspension in effect are greyed
// (FR-ADM-03).
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse } from "../../test/fetch";
import {
  call,
  FakeWebSocket,
  kpis,
  liveEvent,
  liveState,
  serviceArea,
  snapshotMessage,
  stop,
  vehicle,
} from "../../test/live";

const STOPS = [
  stop("stop-1", 36.37, 127.35),
  stop("stop-2", 36.372, 127.352, { call_type: "reservation" }),
  stop("stop-3", 36.368, 127.348, { status: "inactive" }),
];

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

/** An option in the open select dropdown (vehicle markers carry the same titles). */
function dropdownOption(title: string): Promise<HTMLElement> {
  return waitFor(() => {
    const option = document.querySelector<HTMLElement>(
      `.ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option[title="${title}"]`,
    );
    expect(option).not.toBeNull();
    return option as HTMLElement;
  });
}

function backendWithStops() {
  fakeBackend({
    user: USERS.counselor,
    extra: {
      "GET /api/v1/stops": () =>
        jsonResponse({ items: STOPS, total: STOPS.length, page: 1, page_size: 100 }),
      "GET /api/v1/service-areas": () =>
        jsonResponse({ items: [serviceArea("area-1")], total: 1, page: 1, page_size: 100 }),
    },
  });
}

describe("DashboardPage", () => {
  it("shows the region's map live, a vehicle's popover, the Real-time panel and the event log", async () => {
    backendWithStops();
    renderAppAt("/");

    expect(await screen.findByRole("heading", { name: "Live dashboard" })).toBeInTheDocument();
    const map = screen.getByRole("region", { name: "Live map" });
    expect(map).toHaveTextContent("Test tiles"); // attribution from /meta/config
    expect(screen.getByText("Connecting…")).toBeInTheDocument();
    expect(screen.getByText("Legend")).toBeInTheDocument();
    await waitFor(() => expect(map.querySelectorAll(".orrery-stop")).toHaveLength(3));
    expect(map.querySelector(".orrery-stop--inactive")).not.toBeNull();

    const socket = FakeWebSocket.latest();
    expect(socket.url).toContain("/api/v1/live/ws?region_id=region-dj");
    act(() =>
      socket.receive(
        snapshotMessage({
          vehicles: [vehicle("v1"), vehicle("v2")],
          live_states: [
            liveState("v1", {
              status: "in_service",
              driver_id: "driver-1",
              onboard_count: 1,
              assigned_waiting_count: 2,
              next_stop_id: "stop-2",
            }),
            liveState("v2"),
          ],
          active_calls: [call("c1", "requested"), call("c2", "on_board")],
          recent_events: [
            {
              ...liveEvent("e1"),
              type: "vehicle_arrived",
              vehicle_id: "v1",
              stop_id: "stop-2",
              params: { vehicle: "V1", stop: "STOP-2" },
            },
          ],
        }),
      ),
    );

    expect(screen.getByText("Live", { selector: ".ant-badge-status-text" })).toBeInTheDocument();
    const labels = [...map.querySelectorAll(".orrery-vehicle__label")].map((el) => el.textContent);
    expect(labels.sort()).toEqual(["V1", "V2"]);
    expect(map.querySelector(".orrery-badge--waiting")).toHaveTextContent("1");
    expect(map.querySelector(".orrery-badge--destination")).toHaveTextContent("1");

    await userEvent.click(screen.getByTitle("V1"));
    const popover = await waitFor(() => {
      const element = map.querySelector<HTMLElement>(".orrery-vehicle-popover");
      expect(element).not.toBeNull();
      return element as HTMLElement;
    });
    for (const text of ["V1", "00가0000", "Test Driver", "In service", "1 / 8", "2"]) {
      expect(popover).toHaveTextContent(text);
    }
    expect(popover).toHaveTextContent("STOP-2 · Stop stop-2");
    expect(screen.getByRole("link", { name: "Trip history" })).toHaveAttribute(
      "href",
      "/operations/history?vehicle_id=v1",
    );

    const realtime = screen.getByRole("list", { name: "Real-time" });
    const rows = within(realtime).getAllByRole("listitem");
    expect(rows.map((row) => row.textContent)).toEqual([
      "V1Live1 on board · 2 waitingTrack",
      "V2Live0 on board · 0 waitingTrack",
    ]);
    await userEvent.click(within(realtime).getByRole("button", { name: "Track V1 on the map" }));
    const stop = within(realtime).getByRole("button", { name: "Stop tracking V1" });
    expect(stop).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(stop);
    expect(within(realtime).getByRole("button", { name: "Track V1 on the map" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );

    // Event log: newest first, region time (09:00 in Seoul), click highlights vehicle and stop.
    act(() =>
      socket.receive({
        type: "event",
        ts: "2026-10-05T00:00:05Z",
        data: { ...liveEvent("e2", "2026-10-05T00:00:05Z"), params: { party_size: 1 } },
      }),
    );
    const log = screen.getByRole("list", { name: "Event log" });
    const events = within(log).getAllByRole("listitem");
    // \s also matches the narrow no-break space some ICU versions put before AM/PM.
    expect(events.map((row) => row.textContent?.replace(/\s/g, " "))).toEqual([
      "9:00:05 AMNew call for 1 rider: – → –",
      "9:00:00 AMV1 arrived at STOP-2",
    ]);
    await userEvent.click(events[1] as HTMLElement);
    expect(events[1]).toHaveAttribute("aria-current", "true");
    expect(map.querySelector(".orrery-highlight--vehicle")).not.toBeNull();
    expect(map.querySelector(".orrery-highlight--stop")).not.toBeNull();
  });

  it("greys the stops and vehicles a suspension in effect pauses", async () => {
    fakeBackend({
      user: USERS.counselor,
      extra: {
        "GET /api/v1/stops": () =>
          jsonResponse({ items: STOPS, total: STOPS.length, page: 1, page_size: 100 }),
        "GET /api/v1/suspensions/in-effect": () =>
          jsonResponse([
            {
              id: "s1",
              region_id: "region-dj",
              created_at: "2026-10-23T00:00:00Z",
              updated_at: "2026-10-23T00:00:00Z",
              title: "Night market",
              scope_type: "stop",
              target_ids: ["stop-1"],
              inactive_type: "all_service",
              date_from: "2026-10-23",
              date_to: "2026-10-23",
              status: "active",
            },
            {
              id: "s2",
              region_id: "region-dj",
              created_at: "2026-10-23T00:00:00Z",
              updated_at: "2026-10-23T00:00:00Z",
              title: "Repairs",
              scope_type: "vehicle",
              target_ids: ["v2"],
              inactive_type: "all_service",
              date_from: "2026-10-23",
              date_to: "2026-10-23",
              status: "active",
            },
          ]),
      },
    });
    renderAppAt("/");
    const map = await screen.findByRole("region", { name: "Live map" });
    act(() =>
      FakeWebSocket.latest().receive(snapshotMessage({ vehicles: [vehicle("v1"), vehicle("v2")] })),
    );

    await waitFor(() =>
      expect(map.querySelectorAll(".orrery-stop.orrery-suspended")).toHaveLength(1),
    );
    expect(map.querySelectorAll(".orrery-stop")).toHaveLength(3);
    const greyed = [...map.querySelectorAll(".orrery-vehicle.orrery-suspended")];
    expect(greyed.map((element) => element.textContent)).toEqual(["V2"]);
  });

  it("finds a stop, switches layers off and hides chosen vehicles from the toolbar", async () => {
    backendWithStops();
    renderAppAt("/");
    const map = await screen.findByRole("region", { name: "Live map" });
    await waitFor(() => expect(map.querySelectorAll(".orrery-stop")).toHaveLength(3));
    act(() =>
      FakeWebSocket.latest().receive(snapshotMessage({ vehicles: [vehicle("v1"), vehicle("v2")] })),
    );

    // Search by part of the Korean name; the map marks the stop with its English name.
    await userEvent.type(screen.getByRole("combobox", { name: "Find a stop" }), "정류장 stop-2");
    await userEvent.click(await dropdownOption("STOP-2 · Stop stop-2"));
    expect(map.querySelector(".leaflet-tooltip")).toHaveTextContent("Stop stop-2");

    await userEvent.click(screen.getByRole("checkbox", { name: "Stops" }));
    expect(map.querySelectorAll(".orrery-stop")).toHaveLength(0);

    expect(screen.getByText("2 of 2 vehicles")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("combobox", { name: "Vehicles shown" }));
    await userEvent.click(await dropdownOption("V1"));
    const labels = [...map.querySelectorAll(".orrery-vehicle__label")].map((el) => el.textContent);
    expect(labels).toEqual(["V2"]);
    expect(screen.getByText("1 of 2 vehicles")).toBeInTheDocument();
  });

  it("shows key stats for today, updated live by kpi_tick, and for this week", async () => {
    const periods: (string | null)[] = [];
    fakeBackend({
      user: USERS.counselor,
      extra: {
        "GET /api/v1/stats/kpis": (request) => {
          const period = new URL(request.url).searchParams.get("period");
          periods.push(period);
          return period === "week"
            ? jsonResponse({ ...kpis(80), completed_trips: 61 })
            : jsonResponse({
                ...kpis(12),
                completed_trips: 9,
                avg_wait_s: 420,
                distance_m: 35_400,
              });
        },
      },
    });
    renderAppAt("/");

    const panel = await screen.findByRole("tabpanel", { name: "Today" });
    await waitFor(() => expect(panel).toHaveTextContent("Calls12"));
    expect(panel).toHaveTextContent("Calls completed9");
    expect(panel).toHaveTextContent("Average wait7 min");
    expect(panel).toHaveTextContent("Distance35 km");

    act(() => FakeWebSocket.latest().receive(snapshotMessage()));
    act(() =>
      FakeWebSocket.latest().receive({
        type: "kpi_tick",
        ts: "2026-10-05T00:00:30Z",
        data: kpis(15),
      }),
    );
    expect(panel).toHaveTextContent("Calls15");

    await userEvent.click(screen.getByRole("tab", { name: "This week" }));
    const week = await screen.findByRole("tabpanel", { name: "This week" });
    await waitFor(() => expect(week).toHaveTextContent("Calls80"));
    expect(periods).toEqual(["today", "week"]);
  });
});
