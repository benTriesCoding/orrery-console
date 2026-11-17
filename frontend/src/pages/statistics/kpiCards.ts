// The KPI cards of the Statistics page (FR-STAT-02): every KPI of requirements 6.3, in three groups,
// each with the formatter that shows it in the region's units (NFR-I18N-03/05). The texts are
// "statistics:kpi.<key>.label" and ".definition"; the same names head the Excel file.
import type { KpiSet } from "../../api/types";
import {
  type FormatContext,
  formatDistance,
  formatDuration,
  formatNumber,
  formatPercent,
} from "../../format";

export const KPI_GROUPS = ["demand", "service", "efficiency"] as const;
export type KpiGroup = (typeof KPI_GROUPS)[number];

export type KpiKey =
  | "calls"
  | "completedTrips"
  | "ridersServed"
  | "cancellations"
  | "noShows"
  | "distance"
  | "avgWait"
  | "avgExpectedWaitCancelled"
  | "detourDistance"
  | "detourTime"
  | "occupancy"
  | "poolingRatio";

export interface KpiCardDef {
  key: KpiKey;
  group: KpiGroup;
  value: (kpis: KpiSet, ctx: FormatContext) => string;
  /** The card shows "statistics:unit.<note>" under the value. */
  note?: "ridersPerVehicle";
}

/** A percentage the API sends as a number of percent (e.g. 18.3), not as a ratio. */
function percentValue(pct: number | null | undefined, ctx: FormatContext): string {
  return formatPercent(typeof pct === "number" ? pct / 100 : pct, ctx);
}

export const KPI_CARDS: readonly KpiCardDef[] = [
  { key: "calls", group: "demand", value: (k, ctx) => formatNumber(k.calls, ctx) },
  {
    key: "completedTrips",
    group: "demand",
    value: (k, ctx) => formatNumber(k.completed_trips, ctx),
  },
  { key: "ridersServed", group: "demand", value: (k, ctx) => formatNumber(k.riders_served, ctx) },
  { key: "cancellations", group: "demand", value: (k, ctx) => formatNumber(k.cancellations, ctx) },
  { key: "noShows", group: "demand", value: (k, ctx) => formatNumber(k.no_shows, ctx) },
  { key: "distance", group: "service", value: (k, ctx) => formatDistance(k.distance_m, ctx, 1) },
  { key: "avgWait", group: "service", value: (k, ctx) => formatDuration(k.avg_wait_s, ctx) },
  {
    key: "avgExpectedWaitCancelled",
    group: "service",
    value: (k, ctx) => formatDuration(k.avg_expected_wait_cancelled_s, ctx),
  },
  {
    key: "detourDistance",
    group: "efficiency",
    value: (k, ctx) => percentValue(k.detour_rate_distance_pct, ctx),
  },
  {
    key: "detourTime",
    group: "efficiency",
    value: (k, ctx) => percentValue(k.detour_rate_time_pct, ctx),
  },
  {
    key: "occupancy",
    group: "efficiency",
    value: (k, ctx) => formatNumber(k.occupancy, ctx, { maximumFractionDigits: 2 }),
    note: "ridersPerVehicle",
  },
  {
    key: "poolingRatio",
    group: "efficiency",
    value: (k, ctx) => formatPercent(k.pooling_ratio, ctx),
  },
];
