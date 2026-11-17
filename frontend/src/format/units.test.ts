import { describe, expect, it } from "vitest";

import { DJ_EN, DJ_KO, norm, US_EN } from "../test/formatContexts";
import {
  EMPTY_VALUE,
  formatDistance,
  formatDuration,
  formatFuelEfficiency,
  formatShortDistance,
  formatSpeed,
} from "./index";

describe("distance and speed", () => {
  it("uses kilometres or miles from the region", () => {
    expect(norm(formatDistance(12_340, DJ_EN))).toBe("12.3 km");
    expect(norm(formatDistance(12_340, US_EN))).toBe("7.7 mi");
    expect(norm(formatDistance(12_340, DJ_KO))).toBe("12.3km");
  });

  it("shows short distances in metres or feet", () => {
    expect(norm(formatShortDistance(500, DJ_EN))).toBe("500 m");
    expect(norm(formatShortDistance(500, US_EN))).toBe("1,640 ft");
    expect(formatShortDistance(null, DJ_EN)).toBe(EMPTY_VALUE);
  });

  it("converts metres per second to km/h or mph", () => {
    expect(norm(formatSpeed(8, DJ_EN))).toBe("29 km/h");
    expect(norm(formatSpeed(8, US_EN))).toBe("18 mph");
  });
});

describe("formatDuration", () => {
  it("uses seconds, minutes, or hours and minutes", () => {
    expect(norm(formatDuration(45, DJ_EN))).toBe("45 sec");
    expect(norm(formatDuration(725, DJ_EN))).toBe("12 min");
    expect(norm(formatDuration(3900, DJ_EN))).toBe("1 hr 5 min");
    expect(norm(formatDuration(7200, DJ_EN))).toBe("2 hr");
  });

  it("speaks Korean", () => {
    expect(norm(formatDuration(3900, DJ_KO))).toBe("1시간 5분");
  });

  it("shows a dash for missing or negative values", () => {
    expect(formatDuration(null, DJ_EN)).toBe(EMPTY_VALUE);
    expect(formatDuration(-5, DJ_EN)).toBe(EMPTY_VALUE);
  });
});

describe("formatFuelEfficiency", () => {
  it("uses the vehicle's own unit, whatever the region", () => {
    expect(norm(formatFuelEfficiency(9.54, "km_per_l", DJ_EN))).toBe("9.5 km/L");
    expect(norm(formatFuelEfficiency(5.2, "km_per_kwh", DJ_EN))).toBe("5.2 km/kWh");
    expect(norm(formatFuelEfficiency(98, "km_per_kg", DJ_EN))).toBe("98 km/kg");
    expect(norm(formatFuelEfficiency(31.2, "mpg", DJ_EN))).toBe("31.2 mpg");
    expect(formatFuelEfficiency(null, "mpg", DJ_EN)).toBe(EMPTY_VALUE);
  });
});
