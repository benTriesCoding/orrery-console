// The Statistics charts' rows (FR-STAT-04, D-140): shares, the pooled share, the 24 hours and
// the busiest one, and the day labels in the user's language.
import { describe, expect, it } from "vitest";

import { DJ_EN, DJ_KO, norm } from "../../test/formatContexts";
import { statsCharts } from "../../test/stats";
import {
  busiestHour,
  dayRows,
  hourRows,
  OUTCOME_COLORS,
  OUTCOMES,
  outcomeRows,
  pooledShare,
  totalCalls,
} from "./chartData";

const CHARTS = statsCharts({
  outcomes: { completed: 6, cancelled_rider: 2, no_show: 1, open: 1 },
  pooled: 3,
  solo: 3,
  hours: { 8: 4, 9: 4, 17: 2 },
  daily: [
    { day: "2026-10-04", calls: 3, completed: 2 },
    { day: "2026-10-05", calls: 7, completed: 4 },
  ],
});

describe("chartData", () => {
  it("gives every outcome in a fixed order with its share", () => {
    const rows = outcomeRows(CHARTS);
    expect(rows.map((row) => row.outcome)).toEqual(OUTCOMES);
    expect(rows.map((row) => [row.calls, row.share])).toEqual([
      [6, 0.6],
      [2, 0.2],
      [0, 0],
      [1, 0.1],
      [1, 0.1],
    ]);
    expect(totalCalls(CHARTS)).toBe(10);
    expect(outcomeRows(statsCharts()).every((row) => row.share === 0)).toBe(true);
  });

  it("gives each outcome its own colour", () => {
    expect(new Set(OUTCOMES.map((outcome) => OUTCOME_COLORS[outcome])).size).toBe(5);
  });

  it("gives the pooled share of completed calls, or nothing without them", () => {
    expect(pooledShare(CHARTS)).toBe(0.5);
    expect(pooledShare(statsCharts())).toBeNull();
  });

  it("lists 24 hours and finds the earliest busiest one", () => {
    const rows = hourRows(CHARTS);
    expect(rows).toHaveLength(24);
    expect(rows[8]).toEqual({ hour: 8, label: "08", calls: 4 });
    expect(busiestHour(rows)?.hour).toBe(8);
    expect(busiestHour(hourRows(statsCharts()))).toBeNull();
  });

  it("labels the days in the user's language", () => {
    expect(dayRows(CHARTS, DJ_EN).map((row) => norm(row.label))).toEqual(["Oct 4", "Oct 5"]);
    expect(dayRows(CHARTS, DJ_KO).map((row) => norm(row.label))).toEqual(["10월 4일", "10월 5일"]);
    expect(dayRows(CHARTS, DJ_EN)[1]).toMatchObject({ day: "2026-10-05", calls: 7, completed: 4 });
  });
});
