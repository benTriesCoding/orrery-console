// Test helper: the Statistics charts as GET /stats/charts answers (invented numbers, C-2).
// Without arguments every count is zero; days are "YYYY-MM-DD" in the region's calendar.
import type { CallOutcome, StatsCharts } from "../api/types";

const TS = "2026-10-05T00:00:00Z";

interface ChartCounts {
  outcomes?: Partial<Record<CallOutcome, number>>;
  pooled?: number;
  solo?: number;
  /** Calls per hour of the day, e.g. { 8: 12 }. */
  hours?: Record<number, number>;
  daily?: { day: string; calls: number; completed: number }[];
}

export function statsCharts({
  outcomes = {},
  pooled = 0,
  solo = 0,
  hours = {},
  daily = [{ day: "2026-10-05", calls: 0, completed: 0 }],
}: ChartCounts = {}): StatsCharts {
  const order: CallOutcome[] = [
    "completed",
    "cancelled_rider",
    "cancelled_system",
    "no_show",
    "open",
  ];
  return {
    region_id: "region-dj",
    period_start: TS,
    period_end: TS,
    outcomes: order.map((outcome) => ({ outcome, calls: outcomes[outcome] ?? 0 })),
    pooled,
    solo,
    by_hour: Array.from({ length: 24 }, (_, hour) => ({ hour, calls: hours[hour] ?? 0 })),
    daily,
  };
}
