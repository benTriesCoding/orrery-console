// Smooth vehicle movement and turning (FR-DASH-03), and safe marker labels.
import { afterEach, describe, expect, it, vi } from "vitest";

import { between, glideTo, type MovableMarker } from "./animate";
import type { LatLngTuple } from "./derive";
import { nextAngle, vehicleIcon } from "./icons";

function fakeMarker(at: LatLngTuple): MovableMarker & { path: LatLngTuple[] } {
  let position = at;
  const path: LatLngTuple[] = [];
  return {
    path,
    getLatLng: () => ({ lat: position[0], lng: position[1] }),
    setLatLng: (to: LatLngTuple) => {
      position = to;
      path.push(to);
    },
  };
}

afterEach(() => {
  vi.useRealTimers();
});

describe("marker movement", () => {
  it("eases between two positions", () => {
    expect(between([0, 0], [10, 20], 0)).toEqual([0, 0]);
    expect(between([0, 0], [10, 20], 0.5)).toEqual([5, 10]);
    expect(between([0, 0], [10, 20], 1)).toEqual([10, 20]);
  });

  it("glides over several frames, ends exactly on the target, and can be stopped", () => {
    vi.useFakeTimers({ toFake: ["requestAnimationFrame", "cancelAnimationFrame"] });
    const marker = fakeMarker([0, 0]);

    glideTo(marker, [1, 1], 900);
    vi.advanceTimersByTime(1_000);

    expect(marker.path.length).toBeGreaterThan(10);
    expect(marker.path.at(-1)).toEqual([1, 1]);

    const stopped = fakeMarker([0, 0]);
    const stop = glideTo(stopped, [1, 1], 900);
    vi.advanceTimersByTime(100);
    stop();
    vi.advanceTimersByTime(1_000);
    expect(stopped.getLatLng().lat).toBeLessThan(1);
  });

  it("turns the short way round", () => {
    expect(nextAngle(350, 10)).toBe(370);
    expect(nextAngle(10, 350)).toBe(-10);
    expect(nextAngle(0, 90)).toBe(90);
  });

  it("escapes vehicle names in the marker", () => {
    const html = String(vehicleIcon('<b onclick="x">DJ01</b>', "idle", 0).options.html);

    expect(html).toContain("&lt;b onclick=&quot;x&quot;&gt;DJ01&lt;/b&gt;");
    expect(html).not.toContain("<b");
  });
});
