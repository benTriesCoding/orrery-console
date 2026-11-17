import { describe, expect, it } from "vitest";

import type { Stop } from "../../api/types";
import { serviceArea, stop } from "../../test/live";
import {
  areaAt,
  changedStop,
  contains,
  newStopValues,
  stopValues,
  suggestCode,
  toStopIn,
} from "./stopForm";

const STOP: Stop = stop("s1", 36.37, 127.35, {
  code: "DJ1",
  name: { ko: "과학 정문", en: "Science Gate" },
});

describe("stopForm", () => {
  it("suggests the next code like the region's others", () => {
    expect(suggestCode(["DJ1", "DJ2", "DJ10", "X7"])).toBe("DJ11");
    expect(suggestCode([])).toBe("1");
  });

  it("knows which boundary a point is in", () => {
    const area = serviceArea("a1"); // a square around 127.34-127.36, 36.36-36.38
    const green = serviceArea("g1", "green_zone");

    expect(contains(area.geometry, [127.35, 36.37])).toBe(true);
    expect(contains(area.geometry, [127.4, 36.37])).toBe(false);
    expect(areaAt([green, area], { lat: 36.37, lng: 127.35 })).toBe("a1");
    expect(areaAt([area], { lat: 36.5, lng: 127.35 })).toBeNull();
  });

  it("turns a stop into form values and back without changes", () => {
    expect(changedStop(STOP, stopValues(STOP))).toEqual({});
  });

  it("sends only what changed, a cleared label as none and no area as null", () => {
    const values = {
      ...stopValues({ ...STOP, direction_label: { en: "north" }, service_area_id: "a1" }),
      "direction_label.en": "",
      lat: 36.38,
      service_area_id: "",
      status: "inactive" as const,
    };

    expect(
      changedStop({ ...STOP, direction_label: { en: "north" }, service_area_id: "a1" }, values),
    ).toEqual({
      direction_label: null,
      lat: 36.38,
      status: "inactive",
      service_area_id: null,
    });
  });

  it("builds a new stop from where the map was clicked", () => {
    const values = { ...newStopValues({ lat: 36.1, lng: 127.2 }, "DJ41", "a1"), "name.ko": " 새 " };

    expect(toStopIn(values)).toEqual({
      fleet_type: "drt",
      code: "DJ41",
      name: { ko: "새" },
      direction_label: null,
      lat: 36.1,
      lng: 127.2,
      call_type: "both",
      category: "new",
      status: "temporary",
      service_area_id: "a1",
    });
  });
});
