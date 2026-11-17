// The Routes layer (FR-DASH-02, D-191): along the roads when the vehicle's current route has
// a road path, straight lines between the stops otherwise.
import { render, waitFor } from "@testing-library/react";
import { type LatLng, type Map as LeafletMap, Polyline } from "leaflet";
import { describe, expect, it } from "vitest";

import type { VehicleLiveState } from "../../api/types";
import { AppConfigContext } from "../../app/appConfig";
import { MapView } from "../../components/MapView";
import { META_CONFIG } from "../../test/fetch";
import { liveState, stop } from "../../test/live";
import type { RoutePath } from "../routePaths";
import { RoutesLayer } from "./RoutesLayer";

const STOPS = new Map([
  ["s1", stop("s1", 36.372, 127.352)],
  ["s2", stop("s2", 36.374, 127.356)],
]);
const ROAD: RoutePath = {
  key: "s1>s2",
  points: [
    [36.37, 127.35],
    [36.37, 127.352],
    [36.372, 127.352],
    [36.372, 127.356],
    [36.374, 127.356],
  ],
};

async function drawnLines(states: VehicleLiveState[], roadPaths?: Map<string, RoutePath>) {
  let map: LeafletMap | null = null;
  render(
    <AppConfigContext.Provider value={META_CONFIG}>
      <MapView
        viewport={{ center: [36.37, 127.35], zoom: 14 }}
        label="Map"
        onMap={(m) => (map = m)}
      >
        <RoutesLayer states={states} stopsById={STOPS} roadPaths={roadPaths} />
      </MapView>
    </AppConfigContext.Provider>,
  );
  await waitFor(() => expect(map).not.toBeNull());
  const lines: [number, number][][] = [];
  map!.eachLayer((layer) => {
    if (layer instanceof Polyline) {
      lines.push((layer.getLatLngs() as LatLng[]).map((p) => [p.lat, p.lng]));
    }
  });
  return lines;
}

const v1 = liveState("v1", {
  status: "in_service",
  lat: 36.37,
  lng: 127.351,
  planned_stop_ids: ["s1", "s2"],
});

describe("RoutesLayer", () => {
  it("follows the road path from where the vehicle is now", async () => {
    const lines = await drawnLines([v1], new Map([["v1", ROAD]]));
    expect(lines).toEqual([[[36.37, 127.351], ...ROAD.points.slice(1)]]);
  });

  it("draws straight lines without a road path, or with one for another route", async () => {
    const straight = [
      [36.37, 127.351],
      [36.372, 127.352],
      [36.374, 127.356],
    ];
    expect(await drawnLines([v1])).toEqual([straight]);
    const old = new Map([["v1", { ...ROAD, key: "s0>s1" }]]);
    expect(await drawnLines([v1], old)).toEqual([straight]);
  });
});
