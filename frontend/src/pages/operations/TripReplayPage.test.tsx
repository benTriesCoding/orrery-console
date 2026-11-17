// Operations > Trip history (map) (FR-OPS-05..09) in the whole app: a window opened from a
// link, with the summary, the timeline and the path's stops on the map; the playback (the
// vehicle on the map, a timeline entry moving the playhead, play and pause at 16x); choosing a
// vehicle with the operator filter; and a window without trips.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import type { LiveEvent, TripReplay } from "../../api/types";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend } from "../../test/backend";
import { jsonResponse } from "../../test/fetch";
import { operator, page, trip } from "../../test/fleet";
import { liveEvent, stop, vehicle } from "../../test/live";

type User = ReturnType<typeof userEvent.setup>;

/** The options of the select whose dropdown is open. */
const OPEN_OPTIONS =
  ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option";

const STOPS = [
  stop("stop-1", 36.37, 127.35),
  stop("stop-2", 36.372, 127.352),
  stop("stop-3", 36.368, 127.348),
];

function event(id: string, ts: string, changes: Partial<LiveEvent>): LiveEvent {
  return { ...liveEvent(id, ts), call_id: null, vehicle_id: "v1", ...changes };
}

const REPLAY: TripReplay = {
  vehicle_id: "v1",
  start: "2026-10-05T00:30:00Z",
  end: "2026-10-05T01:00:00Z",
  path: [
    { ts: "2026-10-05T00:31:00Z", lat: 36.37, lng: 127.35 },
    { ts: "2026-10-05T00:36:00Z", lat: 36.372, lng: 127.352 },
    { ts: "2026-10-05T00:40:00Z", lat: 36.372, lng: 127.352 },
    { ts: "2026-10-05T00:47:00Z", lat: 36.368, lng: 127.348 },
  ],
  trips: [
    trip("t1", {
      from_stop_id: "stop-1",
      to_stop_id: "stop-2",
      started_at: "2026-10-05T00:31:00Z",
      ended_at: "2026-10-05T00:36:00Z",
      distance_m: 1200,
      driver_id: "d1",
      driver_name: "Driver One",
    }),
    trip("t2", {
      from_stop_id: "stop-2",
      to_stop_id: "stop-3",
      started_at: "2026-10-05T00:40:00Z",
      ended_at: "2026-10-05T00:47:00Z",
      distance_m: 1500,
      driver_id: "d1",
      driver_name: "Driver One",
    }),
  ],
  events: [
    event("e1", "2026-10-05T00:31:00Z", {
      type: "vehicle_departed",
      stop_id: "stop-1",
      params: { stop: "STOP-1", next_stop: "STOP-2" },
    }),
    event("e2", "2026-10-05T00:36:00Z", { type: "vehicle_arrived", stop_id: "stop-2" }),
    event("e3", "2026-10-05T00:36:00Z", {
      type: "passenger_boarded",
      stop_id: "stop-2",
      passenger_ids: ["DJ000101"],
    }),
    event("e4", "2026-10-05T00:40:00Z", {
      type: "vehicle_departed",
      stop_id: "stop-2",
      params: { stop: "STOP-2", next_stop: "STOP-3" },
    }),
    event("e5", "2026-10-05T00:47:00Z", { type: "vehicle_arrived", stop_id: "stop-3" }),
  ],
  driver_ids: ["d1"],
  distance_m: 2700,
};

const EMPTY: TripReplay = { ...REPLAY, path: [], trips: [], events: [], driver_ids: [] };

/** The fake backend, answering the replay with `answer`; returns the replay queries asked. */
function replayBackend(answer: TripReplay = REPLAY): URLSearchParams[] {
  const asked: URLSearchParams[] = [];
  fakeBackend({
    extra: {
      "GET /api/v1/stops": () => jsonResponse({ ...page(STOPS), page_size: 100 }),
      "GET /api/v1/operators": () =>
        jsonResponse(
          page([operator("operator-hanbit", "Hanbit Transit"), operator("operator-b", "Bada Bus")]),
        ),
      "GET /api/v1/vehicles": () =>
        jsonResponse(page([vehicle("v1"), { ...vehicle("v2"), operator_id: "operator-b" }])),
      "GET /api/v1/trips/replay": (request) => {
        const params = new URL(request.url).searchParams;
        asked.push(params);
        return jsonResponse({ ...answer, vehicle_id: params.get("vehicle_id") });
      },
    },
  });
  return asked;
}

function setupUser(): User {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

/** Open a select of the filter bar and pick an option by its text. */
async function choose(user: User, label: string, option: string) {
  await user.click(screen.getByRole("combobox", { name: label, hidden: true }));
  const options = await screen.findAllByText(option, { selector: ".ant-select-item-option *" });
  await user.click(options.at(-1) as HTMLElement);
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("TripReplayPage", () => {
  it("shows a vehicle's window: summary, timeline and the stops of its path", async () => {
    const asked = replayBackend();
    const user = setupUser();
    renderAppAt("/operations/history/map?vehicle_id=v1&date=2026-10-05&start_time=09:30");

    expect(await screen.findByRole("heading", { name: "Trip history (map)" })).toBeInTheDocument();
    const timeline = await screen.findByRole("list", { name: "Timeline" });
    expect(Object.fromEntries(asked[0] ?? [])).toEqual({
      vehicle_id: "v1",
      date: "2026-10-05",
      start_time: "09:30",
      minutes: "30",
      region_id: "region-dj",
    });
    for (const text of ["V1", "Oct 5, 2026, 9:30 AM–10:00 AM", "Driver One", "2.7 km", "2"]) {
      expect(screen.getByText(text, { selector: ".ant-descriptions-item-content" })).toBeVisible();
    }
    const entries = within(timeline).getAllByRole("listitem");
    expect(entries).toHaveLength(5);
    expect(entries[0]).toHaveTextContent("9:31:00 AMDepartedV1STOP-1 · Stop stop-1to STOP-2");
    expect(entries[2]).toHaveTextContent("BoardedV1STOP-2 · Stop stop-2DJ000101");
    const map = screen.getByRole("region", { name: "Trip map" });
    await waitFor(() => expect(map.querySelectorAll(".orrery-replay-stop")).toHaveLength(3));
    const times = [...map.querySelectorAll(".orrery-replay-stop__time")].map(
      (el) => el.textContent,
    );
    expect(times).toEqual(["09:31", "09:36", "09:47"]);

    await user.click(entries[3] as HTMLElement);

    expect(entries[3]).toHaveAttribute("aria-current", "true");
    expect(entries[0]).not.toHaveAttribute("aria-current");
  });

  it("plays the window back: the vehicle on the map, the playhead and the speed", async () => {
    replayBackend();
    const user = setupUser();
    renderAppAt("/operations/history/map?vehicle_id=v1&date=2026-10-05&start_time=09:30");

    const timeline = await screen.findByRole("list", { name: "Timeline" });
    const map = screen.getByRole("region", { name: "Trip map" });
    await waitFor(() => expect(map.querySelector(".orrery-vehicle")).toHaveTextContent("V1"));
    const playhead = screen.getByRole("slider", { name: "Playback position", hidden: true });
    expect(playhead).toHaveAttribute("aria-valuetext", "9:30:00 AM");

    await user.click(within(timeline).getAllByRole("listitem")[3] as HTMLElement);
    expect(playhead).toHaveAttribute("aria-valuetext", "9:40:00 AM");

    await user.click(screen.getByText("16×"));
    // (In tests every Segmented shares one radio name, so the selected class is checked.)
    expect(screen.getByText("16×").closest("label")).toHaveClass("ant-segmented-item-selected");
    await user.click(screen.getByRole("button", { name: /Play/, hidden: true }));
    await waitFor(() => expect(playhead).not.toHaveAttribute("aria-valuetext", "9:40:00 AM"));
    await user.click(screen.getByRole("button", { name: /Pause/, hidden: true }));
    expect(screen.getByRole("button", { name: /Play/, hidden: true })).toBeInTheDocument();
  });

  it("asks for a vehicle first, offers the chosen operator's vehicles, and says when a window is empty", async () => {
    const asked = replayBackend(EMPTY);
    const user = setupUser();
    const { router } = renderAppAt("/operations/history/map");

    expect(
      await screen.findByText("Choose a vehicle and a time window, then select Show."),
    ).toBeInTheDocument();
    await choose(user, "Operator", "Bada Bus");
    await user.click(screen.getByRole("combobox", { name: "Vehicle", hidden: true }));
    await waitFor(() =>
      expect(
        [...document.querySelectorAll(OPEN_OPTIONS)].map((option) => option.textContent),
      ).toEqual(["V2"]),
    );
    await user.click(screen.getAllByText("V2", { selector: ".ant-select-item-option *" })[0]!);
    await user.click(screen.getByRole("button", { name: /Show/, hidden: true }));

    await waitFor(() => expect(asked).toHaveLength(1));
    const search = new URLSearchParams(router.state.location.search);
    expect(search.get("operator_id")).toBe("operator-b");
    expect(search.get("vehicle_id")).toBe("v2");
    expect(search.get("minutes")).toBe("30");
    expect(search.get("date")).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(search.get("start_time")).toMatch(/^\d{2}:\d{2}$/);
    expect(
      await screen.findByText("V2 has no trips or stop events in this window."),
    ).toBeInTheDocument();
  });
});
