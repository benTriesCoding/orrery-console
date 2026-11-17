// Trip replay helpers: the default window, reading the URL, the API query, the link from the
// trip list, the stops for the map, the drivers for the summary, and the playback position.
import { describe, expect, it } from "vitest";

import { toRegionTime } from "../../format";
import { trip } from "../../test/fleet";
import { liveEvent, stop } from "../../test/live";
import {
  advancePlayhead,
  defaultWindow,
  driverNames,
  positionAt,
  readReplayFilters,
  replayLink,
  replayQuery,
  replaySearch,
  stopVisits,
} from "./replay";

const SEOUL = "Asia/Seoul";
const AFTERNOON = new Date("2026-10-10T07:57:00Z"); // 16:57 in Seoul

describe("the window", () => {
  it("ends about now by default, on a 5-minute mark, and never starts the day before", () => {
    expect(toRegionTime("2026-10-10T07:57:41Z", SEOUL)).toBe("16:57");
    expect(defaultWindow(SEOUL, AFTERNOON)).toEqual({ date: "2026-10-10", startTime: "16:25" });
    expect(defaultWindow(SEOUL, AFTERNOON, 60)).toEqual({ date: "2026-10-10", startTime: "15:55" });
    const justAfterMidnight = new Date("2026-10-10T15:10:00Z"); // 00:10 on the 11th
    expect(defaultWindow(SEOUL, justAfterMidnight)).toEqual({
      date: "2026-10-11",
      startTime: "00:00",
    });
  });

  it("reads the URL, replacing what is missing or wrong with the defaults", () => {
    const given = new URLSearchParams(
      "operator_id=op&vehicle_id=v1&date=2026-10-05&start_time=09:30&minutes=60",
    );
    const wrong = new URLSearchParams("date=5.10.2026&start_time=9h&minutes=7");

    const filters = readReplayFilters(given, SEOUL, AFTERNOON);

    expect(filters).toEqual({
      operatorId: "op",
      vehicleId: "v1",
      date: "2026-10-05",
      startTime: "09:30",
      minutes: 60,
    });
    expect(replaySearch(filters).toString()).toBe(given.toString());
    expect(replayQuery(filters)).toEqual({
      vehicle_id: "v1",
      date: "2026-10-05",
      start_time: "09:30",
      minutes: 60,
    });
    const fallback = readReplayFilters(wrong, SEOUL, AFTERNOON);
    expect(fallback).toEqual({
      operatorId: undefined,
      vehicleId: undefined,
      date: "2026-10-10",
      startTime: "16:25",
      minutes: 30,
    });
    expect(replayQuery(fallback)).toBeNull(); // nothing to show without a vehicle
  });

  it("opens a trip of the list on its vehicle from the trip's start", () => {
    const link = replayLink(trip("t1", { started_at: "2026-10-10T00:10:42Z" }), SEOUL);

    expect(link).toBe(
      "/operations/history/map?operator_id=operator-hanbit&vehicle_id=v1&date=2026-10-10" +
        "&start_time=09%3A10&minutes=30",
    );
  });
});

describe("what the map and the summary show", () => {
  it("marks each stop once, with the time the vehicle first got there", () => {
    const stops = new Map([
      ["stop-1", stop("stop-1", 36.37, 127.35)],
      ["stop-2", stop("stop-2", 36.38, 127.36)],
    ]);
    const events = [
      { ...liveEvent("e1", "2026-10-10T00:10:00Z"), stop_id: "stop-1" },
      { ...liveEvent("e2", "2026-10-10T00:11:00Z"), stop_id: "stop-1" },
      { ...liveEvent("e3", "2026-10-10T00:15:00Z"), stop_id: "stop-2" },
      { ...liveEvent("e4", "2026-10-10T00:16:00Z"), stop_id: "unknown" },
    ];

    const visits = stopVisits(events, stops);

    expect(visits.map((visit) => [visit.stop.id, visit.ts])).toEqual([
      ["stop-1", "2026-10-10T00:10:00Z"],
      ["stop-2", "2026-10-10T00:15:00Z"],
    ]);
  });

  it("names the drivers in the order they drove", () => {
    const trips = [
      trip("t1", { driver_id: "d2", driver_name: "Second" }),
      trip("t2", { driver_id: "d1", driver_name: "First" }),
    ];

    expect(driverNames({ driver_ids: ["d1", "d2", "d3"], trips })).toEqual([
      "First",
      "Second",
      "d3",
    ]);
  });
});

describe("playback", () => {
  const PATH = [
    { ts: "2026-10-05T00:31:00Z", lat: 36.37, lng: 127.35 },
    { ts: "2026-10-05T00:36:00Z", lat: 36.38, lng: 127.35 }, // north
    { ts: "2026-10-05T00:40:00Z", lat: 36.38, lng: 127.35 }, // waits at the stop
    { ts: "2026-10-05T00:47:00Z", lat: 36.38, lng: 127.36 }, // east
  ];
  const at = (time: string) => Date.parse(`2026-10-05T${time}Z`);

  it("moves along the path in proportion to the time", () => {
    const halfway = positionAt(PATH, at("00:33:30"));

    expect(halfway?.position[0]).toBeCloseTo(36.375, 6);
    expect(halfway?.position[1]).toBeCloseTo(127.35, 6);
    expect(halfway?.headingDeg).toBeCloseTo(0, 1);
    expect(positionAt(PATH, at("00:43:30"))?.headingDeg).toBeCloseTo(90, 0);
  });

  it("waits at the ends and between trips, keeping the last heading", () => {
    expect(positionAt(PATH, at("00:20:00"))).toEqual({ position: [36.37, 127.35], headingDeg: 0 });
    const waiting = positionAt(PATH, at("00:38:00"));
    expect(waiting?.position).toEqual([36.38, 127.35]);
    expect(waiting?.headingDeg).toBeCloseTo(0, 1);
    const after = positionAt(PATH, at("00:59:00"));
    expect(after?.position).toEqual([36.38, 127.36]);
    expect(after?.headingDeg).toBeCloseTo(90, 0);
    expect(positionAt([], at("00:31:00"))).toBeNull();
  });

  it("advances the playhead by the speed and stops at the end", () => {
    const start = at("00:30:00");
    const end = at("01:00:00");

    expect(advancePlayhead(start, 1000, 1, end)).toBe(start + 1000);
    expect(advancePlayhead(start, 1000, 16, end)).toBe(start + 16_000);
    expect(advancePlayhead(end - 5000, 1000, 8, end)).toBe(end);
    expect(advancePlayhead(start, -50, 4, end)).toBe(start);
  });
});
