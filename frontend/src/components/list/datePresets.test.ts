import { describe, expect, it } from "vitest";

import { presetRange, todayRange } from "./datePresets";

describe("date presets", () => {
  it("end today and reach back one week, one month or three months", () => {
    expect(presetRange("today", "2026-10-10")).toEqual({
      dateFrom: "2026-10-10",
      dateTo: "2026-10-10",
    });
    expect(presetRange("week", "2026-10-10").dateFrom).toBe("2026-10-04");
    expect(presetRange("month", "2026-10-10").dateFrom).toBe("2026-09-11");
    expect(presetRange("threeMonths", "2026-03-31").dateFrom).toBe("2026-01-01");
  });

  it("use the region's date, not the browser's", () => {
    const lateUtc = new Date("2026-10-09T16:30:00Z"); // already 10 Oct, 01:30 in Seoul

    expect(todayRange("Asia/Seoul", lateUtc)).toEqual({
      dateFrom: "2026-10-10",
      dateTo: "2026-10-10",
    });
    expect(todayRange("America/Los_Angeles", lateUtc).dateTo).toBe("2026-10-09");
  });
});
