// Dates and times (NFR-I18N-03/04). The API sends UTC timestamps (ISO 8601); they are shown
// in the region's timezone with the user's language. Region-local calendar dates
// ("YYYY-MM-DD", e.g. date_from/date_to filters) are shown as they are, never shifted.
import { EMPTY_VALUE, type FormatContext } from "./context";
import { dateTimeFormat } from "./intlCache";

export type DateTimeStyle = "datetime" | "date" | "time" | "timeSeconds";

const STYLES: Record<DateTimeStyle, Intl.DateTimeFormatOptions> = {
  datetime: { dateStyle: "medium", timeStyle: "short" },
  date: { dateStyle: "medium" },
  time: { timeStyle: "short" },
  timeSeconds: { timeStyle: "medium" },
};

const LOCAL_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

function toDate(value: string | Date | null | undefined): Date | null {
  if (value === null || value === undefined || value === "") {
    return null;
  }
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** Short name of the region's timezone at a moment, e.g. "GMT+9" or "PDT" (DST-aware). */
export function timeZoneLabel(ctx: FormatContext, at: Date = new Date()): string {
  const parts = dateTimeFormat(ctx.locale, {
    timeZone: ctx.timeZone,
    timeZoneName: "short",
  }).formatToParts(at);
  return parts.find((part) => part.type === "timeZoneName")?.value ?? ctx.timeZone;
}

/**
 * A UTC timestamp in the region's timezone, e.g. "Oct 9, 2026, 12:30 AM" / "2026. 10. 9. 오전 12:30".
 * showZone appends the zone name where it could be ambiguous (NFR-I18N-04).
 */
export function formatDateTime(
  value: string | Date | null | undefined,
  ctx: FormatContext,
  { style = "datetime", showZone = false }: { style?: DateTimeStyle; showZone?: boolean } = {},
): string {
  const date = toDate(value);
  if (!date) {
    return EMPTY_VALUE;
  }
  const text = dateTimeFormat(ctx.locale, { ...STYLES[style], timeZone: ctx.timeZone }).format(
    date,
  );
  return showZone ? `${text} ${timeZoneLabel(ctx, date)}` : text;
}

/** A region-local calendar date "YYYY-MM-DD", in the user's language (no timezone shift). */
export function formatLocalDate(value: string | null | undefined, ctx: FormatContext): string {
  const match = value ? LOCAL_DATE.exec(value) : null;
  if (!match) {
    return EMPTY_VALUE;
  }
  const [, year, month, day] = match;
  const date = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)));
  return dateTimeFormat(ctx.locale, { dateStyle: "medium", timeZone: "UTC" }).format(date);
}

/** A region-local calendar date as a short day and month, e.g. "Oct 5" or "10월 5일" (axes). */
export function formatShortLocalDate(value: string | null | undefined, ctx: FormatContext): string {
  const match = value ? LOCAL_DATE.exec(value) : null;
  if (!match) {
    return EMPTY_VALUE;
  }
  const [, year, month, day] = match;
  const date = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)));
  return dateTimeFormat(ctx.locale, { month: "short", day: "numeric", timeZone: "UTC" }).format(
    date,
  );
}

/** The region-local calendar date ("YYYY-MM-DD") of a UTC timestamp. */
export function toRegionDate(value: string | Date, timeZone: string): string {
  const date = toDate(value);
  if (!date) {
    throw new RangeError(`Not a valid date: ${String(value)}`);
  }
  const parts = dateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const get = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((part) => part.type === type)?.value ?? "";
  return `${get("year")}-${get("month")}-${get("day")}`;
}

/** The region-local wall-clock time ("HH:mm", 24-hour) of a UTC timestamp. */
export function toRegionTime(value: string | Date, timeZone: string): string {
  const date = toDate(value);
  if (!date) {
    throw new RangeError(`Not a valid date: ${String(value)}`);
  }
  const parts = dateTimeFormat("en-GB", {
    timeZone,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(date);
  const get = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((part) => part.type === type)?.value ?? "00";
  return `${get("hour")}:${get("minute")}`;
}

/** How far the region's wall clock is ahead of UTC at an instant, in milliseconds. */
function zoneOffsetMs(instant: number, timeZone: string): number {
  const parts = dateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(instant));
  const get = (type: Intl.DateTimeFormatPartTypes) =>
    Number(parts.find((part) => part.type === type)?.value ?? 0);
  const wall = Date.UTC(get("year"), get("month") - 1, get("day"), get("hour"), get("minute"));
  return wall - Math.floor(instant / 60_000) * 60_000;
}

/**
 * A region-local date and wall-clock time ("YYYY-MM-DD", "HH:mm") as a UTC ISO timestamp,
 * e.g. a reservation time typed in the region's time (NFR-I18N-04), whatever the browser's
 * timezone. A time skipped by a daylight-saving change moves forward by the change.
 */
export function regionTimeToUtc(date: string, time: string, timeZone: string): string {
  const [year = 0, month = 1, day = 1] = date.split("-").map(Number);
  const [hour = 0, minute = 0] = time.split(":").map(Number);
  const wall = Date.UTC(year, month - 1, day, hour, minute);
  let instant = wall - zoneOffsetMs(wall, timeZone);
  instant = wall - zoneOffsetMs(instant, timeZone); // again, in case the offset changed
  return new Date(instant).toISOString();
}

/** Today's date in the region ("YYYY-MM-DD"), e.g. for the default "Today" filter. */
export function regionToday(timeZone: string, now: Date = new Date()): string {
  return toRegionDate(now, timeZone);
}
