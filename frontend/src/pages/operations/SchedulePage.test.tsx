// Operations > Schedule (FR-OPS-01..03) in the whole app: the version in effect with its header
// and a weekday's chart, switching weekday and view (kept in the URL), and an operator account
// whose operator has no schedule yet.
//
// Speed: these skip jsdom's slow visibility checks (D-095) and each checks one thing (D-107).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import type { Schedule, ScheduleBlock, ScheduleVersion } from "../../api/types";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse } from "../../test/fetch";
import { operator, page } from "../../test/fleet";
import { vehicle } from "../../test/live";

const TS = "2026-01-01T00:00:00Z";

function version(id: string, effectiveFrom: string, changes: Partial<ScheduleVersion> = {}) {
  return {
    id,
    created_at: TS,
    updated_at: TS,
    region_id: "region-dj",
    fleet_type: "drt",
    operator_id: "operator-hanbit",
    effective_from: effectiveFrom,
    timezone: "Asia/Seoul",
    source_file_name: `schedule-${id}.xlsx`,
    registered_at: TS,
    status: "active",
    ...changes,
  } satisfies ScheduleVersion;
}

function block(id: string, weekday: number, start: string, end: string, kind: string) {
  return {
    id,
    created_at: TS,
    updated_at: TS,
    region_id: "region-dj",
    schedule_id: "current",
    vehicle_id: "v1",
    weekday,
    start_time: start,
    end_time: end,
    kind: kind as ScheduleBlock["kind"],
  } satisfies ScheduleBlock;
}

const CURRENT = version("current", "2026-01-01");
const OLDER = version("older", "2025-06-01", { status: "superseded" });
const SCHEDULE: Schedule = {
  ...CURRENT,
  blocks: [
    block("b1", 0, "06:30", "11:00", "in_service"),
    block("b2", 0, "11:00", "12:00", "break"),
    block("b3", 1, "22:00", "25:30", "reserved_service"),
  ],
};

/** Fake schedules: the two versions (or none) and the schedule in effect; records the days asked. */
function scheduleBackend(versions: ScheduleVersion[], user = USERS.admin) {
  const asked: URLSearchParams[] = [];
  fakeBackend({
    user,
    extra: {
      "GET /api/v1/operators": () => jsonResponse(page([operator("operator-hanbit", "Hanbit")])),
      "GET /api/v1/vehicles": () => jsonResponse(page([vehicle("v1"), vehicle("v2")])),
      "GET /api/v1/schedules": (request) => {
        asked.push(new URL(request.url).searchParams);
        return jsonResponse(versions);
      },
      "GET /api/v1/schedules/current": (request) => {
        asked.push(new URL(request.url).searchParams);
        return jsonResponse(SCHEDULE);
      },
    },
  });
  return asked;
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("SchedulePage", () => {
  it("shows the version in effect with its header and a weekday's chart", async () => {
    const asked = scheduleBackend([CURRENT, OLDER]);
    renderAppAt("/operations/schedule?weekday=0");

    const chart = await screen.findByRole("figure", { name: "Schedule for Monday", hidden: true });

    expect(within(chart).getByLabelText("In service, 06:30–11:00")).toBeInTheDocument();
    expect(within(chart).getByLabelText("Break, 11:00–12:00")).toBeInTheDocument();
    expect(within(chart).getByText("No service")).toBeInTheDocument(); // V2 has no blocks
    expect(screen.getByText("schedule-current.xlsx")).toBeInTheDocument();
    expect(screen.getByText("Jan 1, 2026 · in effect today")).toBeInTheDocument();
    expect(screen.getByText("Reserved service")).toBeInTheDocument(); // in the legend
    const day = asked.find((params) => params.has("on"));
    expect(day?.get("on")).toBe("2026-01-01");
    expect(day?.get("operator_id")).toBe("operator-hanbit");
  });

  it("switches weekday and view and keeps both in the URL", async () => {
    scheduleBackend([CURRENT]);
    const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
    const { router } = renderAppAt("/operations/schedule?weekday=0");
    await screen.findByRole("figure", { name: "Schedule for Monday", hidden: true });

    await user.click(screen.getByRole("tab", { name: "Tue", hidden: true }));
    await user.click(screen.getByText("Table", { selector: ".ant-segmented-item-label" }));

    await waitFor(() => expect(router.state.location.search).toBe("?view=table&weekday=1"));
    const table = await screen.findByRole("table", { name: "Schedule for Tuesday", hidden: true });
    expect(within(table).getByText("22:00")).toBeInTheDocument();
    expect(within(table).getByText("01:30 (+1 day)")).toBeInTheDocument();
    expect(within(table).getByText("Reserved service")).toBeInTheDocument();
  });

  it("tells an operator account when its operator has no schedule yet", async () => {
    const asked = scheduleBackend([], USERS.operator);
    renderAppAt("/operations/schedule");

    expect(await screen.findByText("This operator has no schedule yet.")).toBeInTheDocument();
    expect(asked[0]?.get("operator_id")).toBe("operator-hanbit");
  });
});
