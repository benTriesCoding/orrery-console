// Road paths for the Routes layer (D-191): asked for once per vehicle and route, kept, and
// trimmed to where the vehicle is now.
import { renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { VehicleLiveState } from "../api/types";
import { jsonResponse, routeFetch } from "../test/fetch";
import { liveState } from "../test/live";
import type { LatLngTuple } from "./derive";
import { BATCH, RETRY_MS, routeKey, trimToPosition, useRoutePaths } from "./routePaths";

afterEach(() => {
  vi.useRealTimers();
});

// An L-shaped path: 300 m east, then 300 m north.
const PATH: LatLngTuple[] = [
  [36.37, 127.35],
  [36.37, 127.3525],
  [36.37, 127.35335],
  [36.3727, 127.35335],
];
// [36.37, 127.35], [36.37, 127.3525], as simulator/geo.py encode_polyline writes it.
const ENCODED = "oo~|Eo`hhW?sN";

describe("routeKey", () => {
  it("joins the planned stops in order", () => {
    expect(routeKey(["s1", "s2"])).toBe("s1>s2");
    expect(routeKey(undefined)).toBe("");
  });
});

describe("trimToPosition", () => {
  it("drops what the vehicle has driven", () => {
    expect(trimToPosition(PATH, [36.37, 127.351])).toEqual([[36.37, 127.351], ...PATH.slice(1)]);
    expect(trimToPosition(PATH, [36.371, 127.35335])).toEqual([[36.371, 127.35335], PATH[3]]);
  });

  it("keeps a path that comes back past the same place", () => {
    const loop: LatLngTuple[] = [
      [36.37, 127.35],
      [36.37, 127.352],
      [36.3702, 127.352],
      [36.3702, 127.3501],
    ];
    // At the start: the first piece, even though the last one passes 22 m away.
    expect(trimToPosition(loop, [36.37, 127.3502])).toHaveLength(4);
  });

  it("starts from the nearest piece when the vehicle is off the path", () => {
    expect(trimToPosition(PATH, [36.3715, 127.354])).toEqual([[36.3715, 127.354], PATH[3]]);
  });
});

function driving(id: string, planned: string[]): VehicleLiveState {
  return liveState(id, {
    status: "in_service",
    planned_stop_ids: planned,
    next_stop_id: planned[0],
  });
}

describe("useRoutePaths", () => {
  it("asks once for the vehicles without a path and keeps the answer", async () => {
    const fetchMock = routeFetch({
      "GET /api/v1/live/routes": (request) => {
        const ids = new URL(request.url).searchParams.getAll("vehicle_id");
        return jsonResponse(
          ids.map((id) => ({ vehicle_id: id, planned_stop_ids: ["s1", "s2"], path: ENCODED })),
        );
      },
    });
    const states = [driving("v1", ["s1", "s2"]), driving("v2", ["s1", "s2"]), liveState("v3")];
    const { result, rerender } = renderHook(({ list }) => useRoutePaths("region-dj", list, true), {
      initialProps: { list: states },
    });

    await waitFor(() => expect(result.current.size).toBe(2));
    expect(result.current.get("v1")).toEqual({
      key: "s1>s2",
      points: [
        [36.37, 127.35],
        [36.37, 127.3525],
      ],
    });
    const url = new URL(fetchMock.mock.calls[0]![0].url);
    expect(url.searchParams.get("region_id")).toBe("region-dj");
    expect(url.searchParams.getAll("vehicle_id")).toEqual(["v1", "v2"]); // v3 has no plans

    rerender({ list: states.map((state) => ({ ...state, lat: state.lat + 0.001 })) });
    expect(fetchMock).toHaveBeenCalledTimes(1); // moving does not ask again
  });

  it("asks again when a vehicle's route changes, and only for that vehicle", async () => {
    const fetchMock = routeFetch({
      "GET /api/v1/live/routes": (request) => {
        const ids = new URL(request.url).searchParams.getAll("vehicle_id");
        const planned = ids.length === 1 ? ["s2", "s3"] : ["s1", "s2"];
        return jsonResponse(
          ids.map((id) => ({ vehicle_id: id, planned_stop_ids: planned, path: ENCODED })),
        );
      },
    });
    const first = [driving("v1", ["s1", "s2"]), driving("v2", ["s1", "s2"])];
    const { result, rerender } = renderHook(({ list }) => useRoutePaths("region-dj", list, true), {
      initialProps: { list: first },
    });
    await waitFor(() => expect(result.current.size).toBe(2));

    rerender({ list: [driving("v1", ["s2", "s3"]), first[1]!] });
    await waitFor(() => expect(result.current.get("v1")?.key).toBe("s2>s3"));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(new URL(fetchMock.mock.calls[1]![0].url).searchParams.getAll("vehicle_id")).toEqual([
      "v1",
    ]);
  });

  it("asks for nothing when switched off", () => {
    const fetchMock = routeFetch({});
    const { result } = renderHook(() => useRoutePaths("region-dj", [driving("v1", ["s1"])], false));
    expect(fetchMock).not.toHaveBeenCalled();
    expect(result.current.size).toBe(0);
  });

  it("keeps straight lines after a failure and tries again later", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const fetchMock = routeFetch({}); // every request: 404
    const states = [driving("v1", ["s1"])];
    const { result, rerender } = renderHook(({ list }) => useRoutePaths("region-dj", list, true), {
      initialProps: { list: states },
    });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(result.current.size).toBe(0);

    rerender({ list: [...states] });
    expect(fetchMock).toHaveBeenCalledTimes(1); // not again at once
    vi.advanceTimersByTime(RETRY_MS + 1);
    rerender({ list: [driving("v1", ["s1", "s9"])] }); // the route changed meanwhile
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  });
});

describe("useRoutePaths with many vehicles", () => {
  it("asks in batches and does not ask again for vehicles the answer leaves out", async () => {
    const fetchMock = routeFetch({
      "GET /api/v1/live/routes": (request) => {
        const ids = new URL(request.url).searchParams.getAll("vehicle_id");
        const known = ids.filter((id) => id !== "v7"); // v7 is not simulated
        return jsonResponse(
          known.map((id) => ({ vehicle_id: id, planned_stop_ids: ["s1"], path: ENCODED })),
        );
      },
    });
    const states = Array.from({ length: BATCH * 2 + 1 }, (_, n) => driving(`v${n}`, ["s1"]));
    const { result, rerender } = renderHook(({ list }) => useRoutePaths("region-dj", list, true), {
      initialProps: { list: states },
    });

    await waitFor(() => expect(result.current.size).toBe(BATCH * 2));
    expect(fetchMock).toHaveBeenCalledTimes(3);
    const sizes = fetchMock.mock.calls.map(
      ([request]) => new URL(request.url).searchParams.getAll("vehicle_id").length,
    );
    expect(sizes).toEqual([BATCH, BATCH, 1]);

    vi.spyOn(Date, "now").mockReturnValue(Date.now() + RETRY_MS * 2);
    rerender({ list: [...states] });
    expect(fetchMock).toHaveBeenCalledTimes(3); // v7 was answered (without a path)
  });
});
