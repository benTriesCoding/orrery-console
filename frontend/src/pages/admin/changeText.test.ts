import { describe, expect, it } from "vitest";

import type { ScheduledChange } from "../../api/types";
import { failureText, summaryText } from "./changeText";

const t = ((key: string, params?: Record<string, unknown>) =>
  params ? `${key} ${JSON.stringify(params)}` : key) as unknown as Parameters<
  typeof summaryText
>[1];

function change(changes: Partial<ScheduledChange>): ScheduledChange {
  return {
    id: "c1",
    region_id: "region-dj",
    created_at: "2026-10-23T00:00:00Z",
    updated_at: "2026-10-23T00:00:00Z",
    change_type: "schedule",
    file_name: "f",
    apply_at: "2026-10-24T00:00:00Z",
    reason: "r",
    status: "scheduled",
    summary: {},
    ...changes,
  };
}

describe("changeText", () => {
  it("sums up what a change holds by its type", () => {
    expect(
      summaryText(change({ summary: { operator_name: "Hanbit", blocks: 8, vehicles: 2 } }), t),
    ).toBe('admin:changes.summary.schedule {"operator":"Hanbit","blocks":8,"vehicles":2}');
    expect(
      summaryText(change({ change_type: "service_areas", summary: { areas_created: 1 } }), t),
    ).toBe('admin:changes.summary.service_areas {"created":1,"updated":0}');
    expect(summaryText(change({ change_type: "stops" }), t)).toBe("");
  });

  it("explains known failures and names unknown ones", () => {
    expect(failureText("unknown_vehicle", t)).toBe("admin:changes.failure.unknown_vehicle");
    expect(failureText("quota", t)).toBe('admin:changes.failure.other {"code":"quota"}');
  });
});
