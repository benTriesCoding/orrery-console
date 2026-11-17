// Date presets of the filter bar (FR-LIST-01): Today, 1 week, 1 month, 3 months, each ending
// today in the REGION's calendar (NFR-I18N-04), never the browser's. Dates are "YYYY-MM-DD".
import dayjs from "dayjs";

import { regionToday } from "../../format";
import type { DateRange } from "./listState";

export const PRESETS = ["today", "week", "month", "threeMonths"] as const;
export type PresetName = (typeof PRESETS)[number];

const FORMAT = "YYYY-MM-DD";

/** The range a preset stands for, ending on `today` (a region-local date). */
export function presetRange(name: PresetName, today: string): DateRange {
  const end = dayjs(today); // "YYYY-MM-DD" is read as that calendar day
  const start = {
    today: end,
    week: end.subtract(6, "day"),
    month: end.subtract(1, "month").add(1, "day"),
    threeMonths: end.subtract(3, "month").add(1, "day"),
  }[name];
  return { dateFrom: start.format(FORMAT), dateTo: end.format(FORMAT) };
}

/** Today in the region, as a one-day range (the Trip history default, FR-OPS-12). */
export function todayRange(timeZone: string, now: Date = new Date()): DateRange {
  return presetRange("today", regionToday(timeZone, now));
}
