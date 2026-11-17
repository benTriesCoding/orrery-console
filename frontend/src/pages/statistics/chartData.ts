// The Statistics charts' data and colours (FR-STAT-04, D-140), kept apart from the components
// so they can be tested on their own. The charts draw what the server counted (D-138); this
// file only turns it into rows: shares of the total, hour labels, short day labels.
//
// Colours follow the entity on every chart: the five outcomes take the first five categorical
// slots in a fixed order (checked for colour-vision deficiency, adjacent pairs including the
// donut's wrap-around); "completed" is the same blue wherever it appears; all calls are a
// neutral grey; the pooling ring is blue on a lighter blue track. Text never takes these
// colours; each chart also has a table view (the three lighter hues are below 3:1 contrast).
import type { CallOutcome, StatsCharts } from "../../api/types";
import { type FormatContext, formatShortLocalDate } from "../../format";

export const OUTCOMES: readonly CallOutcome[] = [
  "completed",
  "cancelled_rider",
  "cancelled_system",
  "no_show",
  "open",
];

export const OUTCOME_COLORS: Record<CallOutcome, string> = {
  completed: "#2a78d6",
  cancelled_rider: "#eb6834",
  cancelled_system: "#1baf7a",
  no_show: "#eda100",
  open: "#e87ba4",
};
/** Every call, whatever its outcome: a neutral grey, so it never reads as one outcome. */
export const ALL_CALLS_COLOR = "#898781";
export const POOLED_COLOR = OUTCOME_COLORS.completed;
/** The rest of the pooling ring: a lighter step of the same blue. */
export const SOLO_COLOR = "#b7d3f6";
export const GRID_COLOR = "#e1e0d9";
export const AXIS_COLOR = "#c3c2b7";

export interface OutcomeRow {
  outcome: CallOutcome;
  calls: number;
  /** Share of all calls, 0 to 1 (0 when there are no calls). */
  share: number;
}

export function outcomeRows(charts: StatsCharts): OutcomeRow[] {
  const total = charts.outcomes.reduce((sum, item) => sum + item.calls, 0);
  return OUTCOMES.map((outcome) => {
    const calls = charts.outcomes.find((item) => item.outcome === outcome)?.calls ?? 0;
    return { outcome, calls, share: total > 0 ? calls / total : 0 };
  });
}

export function totalCalls(charts: StatsCharts): number {
  return charts.outcomes.reduce((sum, item) => sum + item.calls, 0);
}

/** Share of completed calls that were pooled; null without completed calls. */
export function pooledShare(charts: StatsCharts): number | null {
  const completed = charts.pooled + charts.solo;
  return completed > 0 ? charts.pooled / completed : null;
}

export interface HourRow {
  hour: number;
  /** "00" to "23". */
  label: string;
  calls: number;
}

export function hourRows(charts: StatsCharts): HourRow[] {
  return Array.from({ length: 24 }, (_, hour) => ({
    hour,
    label: String(hour).padStart(2, "0"),
    calls: charts.by_hour.find((item) => item.hour === hour)?.calls ?? 0,
  }));
}

/** The busiest hour (the earliest when several tie); null when there are no calls. */
export function busiestHour(rows: readonly HourRow[]): HourRow | null {
  return rows.reduce<HourRow | null>(
    (best, row) => (row.calls > 0 && (!best || row.calls > best.calls) ? row : best),
    null,
  );
}

export interface DayRow {
  /** Region-local date "YYYY-MM-DD". */
  day: string;
  /** Short label for the axis, e.g. "Oct 5" or "10월 5일". */
  label: string;
  calls: number;
  completed: number;
}

export function dayRows(charts: StatsCharts, ctx: FormatContext): DayRow[] {
  return charts.daily.map((item) => ({
    day: item.day,
    label: formatShortLocalDate(item.day, ctx),
    calls: item.calls,
    completed: item.completed,
  }));
}
