// Date-and-time pickers in the region's wall-clock time (NFR-I18N-04), whatever the browser's
// timezone: a publish window (D-153), when a scheduled change applies (FR-ADM-01).
import dayjs, { type Dayjs } from "dayjs";

import { regionTimeToUtc, toRegionDate, toRegionTime } from "./datetime";

/** A UTC timestamp as the region's wall-clock time, for a date-and-time picker. */
export function toWallClock(value: string | null | undefined, timeZone: string): Dayjs | null {
  if (!value) {
    return null;
  }
  return dayjs(`${toRegionDate(value, timeZone)}T${toRegionTime(value, timeZone)}`);
}

/** A picked wall-clock time in the region back to UTC (ISO 8601). */
export function fromWallClock(value: Dayjs | null | undefined, timeZone: string): string | null {
  if (!value) {
    return null;
  }
  return regionTimeToUtc(value.format("YYYY-MM-DD"), value.format("HH:mm"), timeZone);
}
