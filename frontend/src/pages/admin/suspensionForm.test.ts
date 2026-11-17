// The suspension form's values, request body and texts (FR-ADM-02).
import { beforeEach, describe, expect, it } from "vitest";

import type { ServiceSuspension } from "../../api/types";
import { formatContextFor } from "../../format";
import { applyLocale, i18n } from "../../i18n";
import { REGION_DJ } from "../../test/backend";
import {
  formField,
  newSuspensionValues,
  periodText,
  suspensionValues,
  targetText,
  timeText,
  toSuspensionIn,
  weekdaysText,
} from "./suspensionForm";

const t = i18n.t.bind(i18n);
const TS = "2026-10-23T00:00:00Z";

function suspension(changes: Partial<ServiceSuspension> = {}): ServiceSuspension {
  return {
    id: "s1",
    region_id: "region-dj",
    created_at: TS,
    updated_at: TS,
    title: "Festival",
    scope_type: "stop",
    target_ids: ["stop-5", "stop-7"],
    inactive_type: "all_service",
    date_from: "2026-10-24",
    date_to: "2026-10-24",
    time_from: null,
    time_to: null,
    weekdays: [],
    status: "planned",
    ...changes,
  };
}

beforeEach(() => applyLocale("en"));

describe("suspension form", () => {
  it("starts with the whole region today, and sends no targets or times it does not need", () => {
    const values = { ...newSuspensionValues("2026-10-23"), title: "  Storm  ", weekdays: [4, 0] };

    expect(toSuspensionIn({ ...values, target_ids: ["stale"] })).toEqual({
      title: "Storm",
      scope_type: "region",
      target_ids: [],
      inactive_type: "all_service",
      date_from: "2026-10-23",
      date_to: "2026-10-23",
      time_from: null,
      time_to: null,
      weekdays: [0, 4],
    });
    const edited = suspensionValues(suspension({ time_from: "22:00", time_to: "26:00" }));
    expect(toSuspensionIn(edited)).toMatchObject({
      target_ids: ["stop-5", "stop-7"],
      time_from: "22:00",
      time_to: "26:00",
    });
  });

  it("puts a server error on the field it belongs to", () => {
    expect(formField("target_ids.1")).toBe("target_ids");
    expect(formField("weekdays.0")).toBe("weekdays");
    expect(formField("date_to")).toBe("date_to");
  });

  it("describes the period, time window, weekdays and targets", () => {
    const ctx = formatContextFor(REGION_DJ, "en");
    const names = {
      service_area: new Map<string, string>(),
      stop: new Map([["stop-5", "DJ5 Market"]]),
      vehicle: new Map<string, string>(),
    };

    expect(periodText(suspension(), ctx)).toBe("Oct 24, 2026");
    expect(periodText(suspension({ date_to: "2026-10-26" }), ctx)).toBe(
      "Oct 24, 2026 – Oct 26, 2026",
    );
    expect(timeText(suspension(), t)).toBe("All day");
    expect(timeText(suspension({ time_from: "22:00", time_to: "26:00" }), t)).toBe("22:00–26:00");
    expect(weekdaysText([], t)).toBe("Every day");
    expect(weekdaysText([2, 0], t)).toBe("Mon, Wed");
    expect(targetText(suspension(), names, t)).toBe("DJ5 Market, stop-7");
    expect(targetText(suspension(), names, t, 1)).toBe("DJ5 Market +1");
    expect(targetText(suspension({ scope_type: "region", target_ids: [] }), names, t)).toBe(
      "Whole region",
    );
  });
});
