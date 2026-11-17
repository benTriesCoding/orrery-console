// The Schedule page's helpers: the chart's axis, service times past midnight, weekdays, the
// version in effect and the settings in the URL.
import { describe, expect, it } from "vitest";

import type { ScheduleBlock, ScheduleVersion } from "../../api/types";
import {
  blockBox,
  blocksByVehicle,
  clockTime,
  readScheduleSettings,
  scheduleSearch,
  versionInEffect,
  weekdayName,
  weekdayOf,
  previewBlocks,
  rowProblem,
} from "./schedule";

function version(id: string, effectiveFrom: string): ScheduleVersion {
  return {
    id,
    created_at: "2026-08-25T00:00:00Z",
    updated_at: "2026-08-25T00:00:00Z",
    region_id: "region-dj",
    fleet_type: "drt",
    operator_id: "operator-hanbit",
    effective_from: effectiveFrom,
    timezone: "Asia/Seoul",
    registered_at: "2026-08-25T00:00:00Z",
    status: "active",
  };
}

function block(id: string, vehicleId: string, weekday: number, start: string, end: string) {
  return {
    id,
    created_at: "2026-08-25T00:00:00Z",
    updated_at: "2026-08-25T00:00:00Z",
    region_id: "region-dj",
    schedule_id: "schedule-1",
    vehicle_id: vehicleId,
    weekday,
    start_time: start,
    end_time: end,
    kind: "in_service",
  } satisfies ScheduleBlock;
}

describe("schedule helpers", () => {
  it("places blocks on the 05:00-25:00 axis, cutting off what lies outside", () => {
    expect(blockBox("05:00", "25:00")).toEqual({ left: 0, width: 100 });
    expect(blockBox("15:00", "17:00")).toEqual({ left: 50, width: 10 });
    expect(blockBox("04:00", "06:00")).toEqual({ left: 0, width: 5 });
    expect(blockBox("24:00", "27:00")).toEqual({ left: 95, width: 5 });
    expect(blockBox("03:00", "04:30")).toBeNull();
  });

  it("turns service times past midnight into the next day's clock time", () => {
    expect(clockTime("06:05")).toEqual({ time: "06:05", nextDay: false });
    expect(clockTime("25:30")).toEqual({ time: "01:30", nextDay: true });
    expect(clockTime("24:00")).toEqual({ time: "00:00", nextDay: true });
  });

  it("numbers weekdays from Monday and names them in the user's language", () => {
    expect(weekdayOf("2026-10-05")).toBe(0); // a Monday
    expect(weekdayOf("2026-10-11")).toBe(6); // a Sunday
    expect(weekdayName(0, "en", "short")).toBe("Mon");
    expect(weekdayName(6, "en", "long")).toBe("Sunday");
    expect(weekdayName(0, "ko", "short")).toBe("월");
  });

  it("picks the version in effect, or the earliest when all start later", () => {
    const versions = [
      version("v3", "2026-12-01"),
      version("v2", "2026-09-01"),
      version("v1", "2026-03-01"),
    ];

    expect(versionInEffect(versions, "2026-10-16")?.id).toBe("v2");
    expect(versionInEffect(versions, "2026-12-01")?.id).toBe("v3");
    expect(versionInEffect(versions, "2026-01-01")?.id).toBe("v1");
    expect(versionInEffect([], "2026-10-16")).toBeUndefined();
  });

  it("groups one weekday's blocks by vehicle in time order", () => {
    const grouped = blocksByVehicle(
      [
        block("b1", "v1", 0, "12:00", "13:00"),
        block("b2", "v1", 0, "06:00", "11:00"),
        block("b3", "v2", 1, "06:00", "11:00"),
      ],
      0,
    );

    expect([...grouped.keys()]).toEqual(["v1"]);
    expect(grouped.get("v1")?.map((item) => item.id)).toEqual(["b2", "b1"]);
  });

  it("keeps its settings in the URL, leaving out the defaults", () => {
    const settings = { operatorId: "op-1", versionId: "v2", view: "table" as const, weekday: 5 };
    const search = scheduleSearch(settings);

    expect(search.toString()).toBe("operator_id=op-1&version=v2&view=table&weekday=5");
    expect(readScheduleSettings(search)).toEqual(settings);
    expect(scheduleSearch({ view: "chart" }).toString()).toBe("");
    expect(readScheduleSettings(new URLSearchParams("view=map&weekday=9"))).toEqual({
      operatorId: undefined,
      versionId: undefined,
      view: "chart",
      weekday: undefined,
    });
  });
});

describe("schedule upload", () => {
  it("turns a checked file into blocks for the week view", () => {
    const blocks = previewBlocks({
      file_name: "f.xlsx",
      operator_id: "o",
      vehicles: 1,
      blocks: [
        {
          row: 7,
          vehicle_id: "v1",
          vehicle_name: "DJ01",
          weekday: 2,
          start_time: "06:00",
          end_time: "25:00",
          kind: "in_service",
        },
      ],
    });

    expect(blocks).toEqual([
      expect.objectContaining({ id: "row-7", vehicle_id: "v1", weekday: 2, end_time: "25:00" }),
    ]);
  });

  it("names a row's problem by its row and column", () => {
    const t = ((key: string, params?: Record<string, unknown>) =>
      key === "operations:upload.problem"
        ? `Row ${String(params?.row)} – ${String(params?.column)}: ${String(params?.message)}`
        : key) as unknown as Parameters<typeof rowProblem>[2];

    expect(rowProblem("rows.12.start", "Bad.", t)).toBe(
      "Row 12 – operations:upload.column.start: Bad.",
    );
    expect(rowProblem("file", "Not a template.", t)).toBe("Not a template.");
  });
});
