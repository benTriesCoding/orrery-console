// What the live layers show: rider counts per stop, planned routes, area outlines.
import { describe, expect, it } from "vitest";

import { call, liveState, serviceArea, stop } from "../test/live";
import { areaPositions, destinations, plannedRoute, waitingRiders } from "./derive";

describe("live map data", () => {
  it("counts riders waiting at pickup stops and riders on board by drop-off stop", () => {
    const calls = [
      { ...call("c1", "requested"), party_size: 2 },
      { ...call("c2", "waiting_pickup"), party_size: 1 },
      { ...call("c3", "on_board"), party_size: 3 },
      { ...call("c4", "assigned"), pickup_stop_id: "stop-9" },
    ];

    expect(waitingRiders(calls)).toEqual(
      new Map([
        ["stop-1", 3],
        ["stop-9", 1],
      ]),
    );
    expect(destinations(calls)).toEqual(new Map([["stop-2", 3]]));
  });

  it("draws a planned route from the vehicle through its known upcoming stops", () => {
    const stops = new Map([
      ["s1", stop("s1", 36.1, 127.1)],
      ["s2", stop("s2", 36.2, 127.2)],
    ]);
    const state = liveState("v1", {
      lat: 36.0,
      lng: 127.0,
      planned_stop_ids: ["s1", "gone", "s2"],
    });

    expect(plannedRoute(state, stops)).toEqual([
      [36.0, 127.0],
      [36.1, 127.1],
      [36.2, 127.2],
    ]);
  });

  it("turns GeoJSON [lng, lat] outlines into Leaflet [lat, lng] positions", () => {
    const [polygon] = areaPositions(serviceArea("a1").geometry);

    expect(polygon?.[0]?.[0]).toEqual([36.36, 127.34]);
    expect(areaPositions({ type: "MultiPolygon", coordinates: [[[[1, 2]]], [[[3, 4]]]] })).toEqual([
      [[[2, 1]]],
      [[[4, 3]]],
    ]);
  });
});
