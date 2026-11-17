// Which stops and vehicles the live map greys for the suspensions in effect (FR-ADM-03).
import { describe, expect, it } from "vitest";

import type { ServiceSuspension } from "../../api/types";
import { stop } from "../../test/live";
import { suspendedOnMap } from "./suspended";

function suspension(
  title: string,
  scope_type: ServiceSuspension["scope_type"],
  target_ids: string[] = [],
): ServiceSuspension {
  return {
    id: title,
    region_id: "region-dj",
    created_at: "2026-10-23T00:00:00Z",
    updated_at: "2026-10-23T00:00:00Z",
    title,
    scope_type,
    target_ids,
    inactive_type: "all_service",
    date_from: "2026-10-23",
    date_to: "2026-10-23",
    status: "active",
  };
}

const STOPS = [
  stop("stop-1", 36.37, 127.35, { service_area_id: "area-1" }),
  stop("stop-2", 36.372, 127.352),
];

describe("suspendedOnMap", () => {
  it("pauses stops by area and by name, and vehicles by name", () => {
    const found = suspendedOnMap(
      [
        suspension("Park works", "service_area", ["area-1"]),
        suspension("Market", "stop", ["stop-1"]),
        suspension("Repairs", "vehicle", ["v2"]),
      ],
      STOPS,
      ["v1", "v2"],
    );

    expect([...found.stops]).toEqual([["stop-1", ["Park works", "Market"]]]);
    expect([...found.vehicles]).toEqual([["v2", ["Repairs"]]]);
  });

  it("pauses everything for the whole region", () => {
    const found = suspendedOnMap([suspension("Storm", "region")], STOPS, ["v1"]);

    expect([...found.stops.keys()]).toEqual(["stop-1", "stop-2"]);
    expect(found.vehicles.get("v1")).toEqual(["Storm"]);
  });
});
