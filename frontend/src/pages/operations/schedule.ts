// The Schedule page's pure helpers (FR-OPS-01..03): the chart's time axis (05:00-25:00; service
// times may pass midnight, "25:00" = 01:00 the next morning), where a block sits on it, the
// weekdays (0 = Monday, as the API), the version to show by default, and the page's settings
// in the URL (operator, version, view, weekday), so a schedule view can be bookmarked.
import type {
  ScheduleBlock,
  ScheduleBlockKind,
  SchedulePreview,
  ScheduleVersion,
} from "../../api/types";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

/** The chart's time axis in minutes after midnight: 05:00 to 25:00 (requirement FR-OPS-03). */
export const AXIS_START = 5 * 60;
export const AXIS_END = 25 * 60;
/** Hours labelled on the axis: every two hours from 05:00 to 25:00. */
export const AXIS_HOURS = Array.from({ length: 11 }, (_, index) => 5 + index * 2);

/** 0 = Monday ... 6 = Sunday. */
export const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6] as const;

export const SCHEDULE_VIEWS = ["chart", "table"] as const;
export type ScheduleView = (typeof SCHEDULE_VIEWS)[number];

/** Block kinds in legend order: the kinds of service first, then breaks and preparation. */
export const BLOCK_KINDS: ScheduleBlockKind[] = [
  "in_service",
  "reserved_service",
  "route_reservation",
  "fixed_route",
  "break",
  "prep_wrapup",
];

/** Block colours (original palette; the legend and the tooltips say the kind in words). */
export const BLOCK_COLORS: Record<ScheduleBlockKind, string> = {
  in_service: "#16A34A", // green, like vehicles in service on the live map
  reserved_service: "#4F46E5", // indigo, like reservation stops
  route_reservation: "#7C3AED", // violet
  fixed_route: "#0891B2", // cyan
  break: "#D97706", // amber, like vehicles on a break
  prep_wrapup: "#94A3B8", // slate
};

/** "HH:MM" (00:00-29:59) as minutes after the service day's midnight. */
export function minutesOf(time: string): number {
  const [hours = "0", minutes = "0"] = time.split(":");
  return Number(hours) * 60 + Number(minutes);
}

/** Where a block sits on the axis, as percentages of its width; null if fully outside it. */
export function blockBox(start: string, end: string): { left: number; width: number } | null {
  const from = Math.max(minutesOf(start), AXIS_START);
  const to = Math.min(minutesOf(end), AXIS_END);
  if (to <= from) {
    return null;
  }
  const span = AXIS_END - AXIS_START;
  return { left: ((from - AXIS_START) / span) * 100, width: ((to - from) / span) * 100 };
}

/** A service time as a clock time, e.g. "25:30" -> 01:30 on the next day. */
export function clockTime(time: string): { time: string; nextDay: boolean } {
  const total = minutesOf(time);
  const day = 24 * 60;
  const inDay = total % day;
  const text = `${String(Math.floor(inDay / 60)).padStart(2, "0")}:${String(inDay % 60).padStart(2, "0")}`;
  return { time: text, nextDay: total >= day };
}

/** The weekday (0 = Monday) of a calendar date "YYYY-MM-DD". */
export function weekdayOf(localDate: string): number {
  const [year, month, day] = localDate.split("-").map(Number);
  const sundayFirst = new Date(Date.UTC(year ?? 1970, (month ?? 1) - 1, day ?? 1)).getUTCDay();
  return (sundayFirst + 6) % 7;
}

/** A weekday's name in a language, e.g. weekdayName(0, "en", "short") -> "Mon". */
export function weekdayName(weekday: number, locale: string, style: "short" | "long"): string {
  // 2026-10-05 was a Monday; adding the weekday gives a date with that weekday.
  const date = new Date(Date.UTC(2026, 9, 5 + weekday));
  return new Intl.DateTimeFormat(locale, { weekday: style, timeZone: "UTC" }).format(date);
}

/**
 * The version in effect on `today` (versions come newest first): the newest whose effective
 * date is not after today; if every version starts later, the earliest.
 */
export function versionInEffect(
  versions: readonly ScheduleVersion[],
  today: string,
): ScheduleVersion | undefined {
  return versions.find((version) => version.effective_from <= today) ?? versions.at(-1);
}

/** The blocks of one weekday, grouped by vehicle, each vehicle's blocks in time order. */
export function blocksByVehicle(
  blocks: readonly ScheduleBlock[],
  weekday: number,
): Map<string, ScheduleBlock[]> {
  const grouped = new Map<string, ScheduleBlock[]>();
  for (const block of blocks) {
    if (block.weekday === weekday) {
      grouped.set(block.vehicle_id, [...(grouped.get(block.vehicle_id) ?? []), block]);
    }
  }
  for (const list of grouped.values()) {
    list.sort((a, b) => minutesOf(a.start_time) - minutesOf(b.start_time));
  }
  return grouped;
}

/** What the page shows; missing values use the defaults (own operator, version in effect...). */
export interface ScheduleSettings {
  operatorId?: string;
  versionId?: string;
  view: ScheduleView;
  weekday?: number;
}

export function readScheduleSettings(params: URLSearchParams): ScheduleSettings {
  const view = params.get("view");
  const weekday = Number(params.get("weekday") ?? "x");
  return {
    operatorId: params.get("operator_id") || undefined,
    versionId: params.get("version") || undefined,
    view: view === "table" ? "table" : "chart",
    weekday: Number.isInteger(weekday) && weekday >= 0 && weekday <= 6 ? weekday : undefined,
  };
}

export function scheduleSearch(settings: ScheduleSettings): URLSearchParams {
  const params = new URLSearchParams();
  if (settings.operatorId) {
    params.set("operator_id", settings.operatorId);
  }
  if (settings.versionId) {
    params.set("version", settings.versionId);
  }
  if (settings.view !== "chart") {
    params.set("view", settings.view);
  }
  if (settings.weekday !== undefined) {
    params.set("weekday", String(settings.weekday));
  }
  return params;
}

// ---------------------------------------------------------------- schedule upload (11.4)

/** A checked file's blocks as schedule blocks, for the week view (FR-OPS-04). */
export function previewBlocks(preview: SchedulePreview): ScheduleBlock[] {
  return preview.blocks.map((block) => ({
    id: `row-${block.row}`,
    region_id: "",
    schedule_id: "",
    created_at: "",
    updated_at: "",
    vehicle_id: block.vehicle_id,
    weekday: block.weekday,
    start_time: block.start_time,
    end_time: block.end_time,
    kind: block.kind,
  }));
}

const COLUMN_KEYS = ["vehicle", "weekday", "start", "end", "kind"] as const;

/** "Row 12 – Start: …" for a field error rows.12.start; other errors as they are. */
export function rowProblem(field: string, message: string, t: Translate): string {
  const match = /^rows\.(\d+)\.(\w+)$/.exec(field);
  const column = match?.[2] as (typeof COLUMN_KEYS)[number] | undefined;
  if (!match || !column || !COLUMN_KEYS.includes(column)) {
    return message;
  }
  return t("operations:upload.problem", {
    row: Number(match[1]),
    column: t(`operations:upload.column.${column}`),
    message,
  });
}
