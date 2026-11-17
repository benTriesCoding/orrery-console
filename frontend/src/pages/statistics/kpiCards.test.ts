// The KPI cards show every requirements 6.3 KPI in the region's units and the user's language.
import { describe, expect, it } from "vitest";

import type { KpiSet } from "../../api/types";
import { DJ_EN, DJ_KO, norm, US_EN } from "../../test/formatContexts";
import { KPI_CARDS, KPI_GROUPS, type KpiKey } from "./kpiCards";

const KPIS: KpiSet = {
  region_id: "region-dj",
  period_start: "2026-10-03T15:00:00Z",
  period_end: "2026-10-10T15:00:00Z",
  calls: 1053,
  completed_trips: 782,
  riders_served: 970,
  cancellations: 224,
  no_shows: 47,
  distance_m: 2_889_805,
  avg_wait_s: 431,
  avg_expected_wait_cancelled_s: 190.6,
  detour_rate_distance_pct: 18.26,
  detour_rate_time_pct: 19.3,
  occupancy: 0.1796,
  pooling_ratio: 0.0281,
};

function shown(kpis: KpiSet, ctx = DJ_EN): Record<KpiKey, string> {
  return Object.fromEntries(
    KPI_CARDS.map((card) => [card.key, norm(card.value(kpis, ctx))]),
  ) as Record<KpiKey, string>;
}

describe("KPI_CARDS", () => {
  it("has the 12 KPIs of requirements 6.3, each in one of the groups", () => {
    expect(KPI_CARDS).toHaveLength(12);
    expect(new Set(KPI_CARDS.map((card) => card.key)).size).toBe(12);
    for (const card of KPI_CARDS) {
      expect(KPI_GROUPS).toContain(card.group);
    }
  });

  it("formats counts, distance, waits, rates and ratios", () => {
    expect(shown(KPIS)).toEqual({
      calls: "1,053",
      completedTrips: "782",
      ridersServed: "970",
      cancellations: "224",
      noShows: "47",
      distance: "2,889.8 km",
      avgWait: "7 min",
      avgExpectedWaitCancelled: "3 min",
      detourDistance: "18.3%",
      detourTime: "19.3%",
      occupancy: "0.18",
      poolingRatio: "2.8%",
    });
  });

  it("uses the region's distance unit and the user's language", () => {
    expect(shown(KPIS, US_EN).distance).toBe("1,795.6 mi");
    expect(shown(KPIS, DJ_KO).distance).toBe("2,889.8km");
    expect(shown(KPIS, DJ_KO).avgWait).toBe("7분");
  });

  it("shows a dash for values the server could not compute", () => {
    const empty = shown({
      ...KPIS,
      avg_wait_s: null,
      detour_rate_distance_pct: null,
      occupancy: null,
      pooling_ratio: null,
    });

    expect([empty.avgWait, empty.detourDistance, empty.occupancy, empty.poolingRatio]).toEqual([
      "–",
      "–",
      "–",
      "–",
    ]);
  });
});
