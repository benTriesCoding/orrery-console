import { describe, expect, it } from "vitest";

import { vehicle } from "../../test/live";
import {
  changedFields,
  defaultEfficiencyUnit,
  latestModelYear,
  platePattern,
  vehicleValues,
} from "./vehicleForm";

const DAEJEON = "^([가-힣]{2})?\\d{2,3}[가-힣]\\d{4}$"; // the demo region's pattern

describe("vehicle form", () => {
  it("checks plates against the region's pattern, when it has a readable one", () => {
    const pattern = platePattern(DAEJEON);

    expect(pattern?.test("00바1001")).toBe(true);
    expect(pattern?.test("대전123가4567")).toBe(true);
    expect(pattern?.test("AB-1234")).toBe(false);
    expect(platePattern("x|y")?.test("xy")).toBe(false); // the whole plate must match
    expect(platePattern(null)).toBeNull();
    expect(platePattern("(unclosed")).toBeNull();
  });

  it("allows model years up to next year in the region's calendar", () => {
    const newYearInSeoul = new Date("2026-12-31T15:30:00Z"); // 1 Jan 2027, 00:30 in Seoul

    expect(latestModelYear("Asia/Seoul", newYearInSeoul)).toBe(2028);
    expect(latestModelYear("Europe/London", newYearInSeoul)).toBe(2027);
  });

  it("sends only the fields that changed", () => {
    const stored = vehicle("v1");
    const values = { ...vehicleValues(stored), capacity: 12, model: "Test Van" };

    expect(changedFields(stored, values)).toEqual({ capacity: 12 });
    expect(changedFields(stored, vehicleValues(stored))).toEqual({});
  });
});

describe("defaultEfficiencyUnit", () => {
  it("follows the fuel, and the region's distance unit for liquid fuels", () => {
    expect(defaultEfficiencyUnit("electric", "mi")).toBe("km_per_kwh");
    expect(defaultEfficiencyUnit("hydrogen", "km")).toBe("km_per_kg");
    expect(defaultEfficiencyUnit("cng", "mi")).toBe("km_per_kg");
    expect(defaultEfficiencyUnit("gasoline", "mi")).toBe("mpg");
    expect(defaultEfficiencyUnit("hybrid", "mi")).toBe("mpg");
    expect(defaultEfficiencyUnit("diesel", "km")).toBe("km_per_l");
    expect(defaultEfficiencyUnit("lpg", "km")).toBe("km_per_l");
  });
});
