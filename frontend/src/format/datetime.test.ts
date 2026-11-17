import { describe, expect, it } from "vitest";

import { DJ_EN, DJ_KO, norm, US_EN } from "../test/formatContexts";
import {
  EMPTY_VALUE,
  formatContextFor,
  formatDateTime,
  formatLocalDate,
  formatShortLocalDate,
  regionTimeToUtc,
  regionToday,
  timeZoneLabel,
  toRegionDate,
} from "./index";

// 15:30 UTC on 8 October = 00:30 on 9 October in Seoul = 08:30 on 8 October in Los Angeles.
const INSTANT = "2026-10-08T15:30:00Z";

describe("formatDateTime", () => {
  it("shows a UTC timestamp in the region's timezone, not the computer's", () => {
    expect(norm(formatDateTime(INSTANT, DJ_EN))).toBe("Oct 9, 2026, 12:30 AM");
    expect(norm(formatDateTime(INSTANT, US_EN))).toBe("Oct 8, 2026, 8:30 AM");
  });

  it("uses the user's language", () => {
    expect(norm(formatDateTime(INSTANT, DJ_KO))).toBe("2026. 10. 9. 오전 12:30");
  });

  it("supports date-only and time-only styles", () => {
    expect(norm(formatDateTime(INSTANT, DJ_EN, { style: "date" }))).toBe("Oct 9, 2026");
    expect(norm(formatDateTime(INSTANT, DJ_EN, { style: "time" }))).toBe("12:30 AM");
    expect(norm(formatDateTime(INSTANT, DJ_EN, { style: "timeSeconds" }))).toBe("12:30:00 AM");
  });

  it("can label the timezone, following daylight saving time", () => {
    expect(norm(formatDateTime(INSTANT, DJ_EN, { showZone: true }))).toBe(
      "Oct 9, 2026, 12:30 AM GMT+9",
    );
    expect(timeZoneLabel(US_EN, new Date("2026-07-01T12:00:00Z"))).toBe("PDT");
    expect(timeZoneLabel(US_EN, new Date("2026-01-15T12:00:00Z"))).toBe("PST");
  });

  it("shows a dash for missing or invalid values", () => {
    expect(formatDateTime(null, DJ_EN)).toBe(EMPTY_VALUE);
    expect(formatDateTime("not a date", DJ_EN)).toBe(EMPTY_VALUE);
  });
});

describe("region-local dates", () => {
  it("finds the region's calendar date of a timestamp", () => {
    expect(toRegionDate(INSTANT, "Asia/Seoul")).toBe("2026-10-09");
    expect(toRegionDate(INSTANT, "America/Los_Angeles")).toBe("2026-10-08");
  });

  it("knows 'today' in the region", () => {
    expect(regionToday("Asia/Seoul", new Date(INSTANT))).toBe("2026-10-09");
  });

  it("formats a YYYY-MM-DD date without shifting it", () => {
    expect(norm(formatLocalDate("2026-10-09", DJ_EN))).toBe("Oct 9, 2026");
    expect(norm(formatLocalDate("2026-10-09", US_EN))).toBe("Oct 9, 2026");
    expect(norm(formatLocalDate("2026-10-09", DJ_KO))).toBe("2026. 10. 9.");
    expect(formatLocalDate("09/10/2026", DJ_EN)).toBe(EMPTY_VALUE);
  });

  it("formats a YYYY-MM-DD date as a short day and month for chart axes", () => {
    expect(norm(formatShortLocalDate("2026-10-09", DJ_EN))).toBe("Oct 9");
    expect(norm(formatShortLocalDate("2026-10-09", DJ_KO))).toBe("10월 9일");
    expect(formatShortLocalDate(null, DJ_EN)).toBe(EMPTY_VALUE);
  });
});

describe("formatContextFor", () => {
  it("takes timezone, unit, currency and country from the region", () => {
    const region = {
      timezone: "Asia/Seoul",
      distance_unit: "km" as const,
      currency: "KRW",
      country_code: "KR",
    };
    expect(formatContextFor(region, "ko")).toEqual(DJ_KO);
  });
});

describe("regionTimeToUtc", () => {
  it("reads a date and time in the region's timezone", () => {
    expect(regionTimeToUtc("2026-10-09", "00:30", "Asia/Seoul")).toBe("2026-10-08T15:30:00.000Z");
    expect(regionTimeToUtc("2026-10-08", "08:30", "America/Los_Angeles")).toBe(
      "2026-10-08T15:30:00.000Z",
    );
  });

  it("uses the offset of the day itself (daylight saving time)", () => {
    // Los Angeles: UTC-7 in summer, UTC-8 from 1 November 2026.
    expect(regionTimeToUtc("2026-11-02", "08:30", "America/Los_Angeles")).toBe(
      "2026-11-02T16:30:00.000Z",
    );
  });
});
