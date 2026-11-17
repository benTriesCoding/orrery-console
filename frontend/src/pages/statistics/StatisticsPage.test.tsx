// Statistics (FR-STAT-01..05) in the whole app: the last 7 days by default, every KPI card
// with its definition on hover, a preset search and the export; the four charts with their
// legends, captions and table views; the operator filter for the cards, the charts and the
// export; operators see their own fleet's figures, no operator filter and no export.
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { KpiSet, StatsCharts } from "../../api/types";
import { apiSession } from "../../api/session";
import { presetRange } from "../../components/list/datePresets";
import { regionToday } from "../../format";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse } from "../../test/fetch";
import { operator, page } from "../../test/fleet";
import { kpis } from "../../test/live";
import { statsCharts } from "../../test/stats";

const FIGURES: KpiSet = {
  ...kpis(1053),
  completed_trips: 782,
  distance_m: 2_889_805,
  avg_wait_s: 431,
  pooling_ratio: 0.0281,
};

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

function statsBackend(user = USERS.admin, charts: StatsCharts = statsCharts()) {
  const queries: URLSearchParams[] = [];
  const chartQueries: URLSearchParams[] = [];
  const exports: URLSearchParams[] = [];
  fakeBackend({
    user,
    extra: {
      "GET /api/v1/stats/kpis": (request) => {
        queries.push(new URL(request.url).searchParams);
        return jsonResponse(FIGURES);
      },
      "GET /api/v1/stats/charts": (request) => {
        chartQueries.push(new URL(request.url).searchParams);
        return jsonResponse(charts);
      },
      "GET /api/v1/operators": () =>
        jsonResponse(
          page([operator("operator-hanbit", "Hanbit Transit"), operator("operator-b", "Bada Bus")]),
        ),
      "GET /api/v1/stats/kpis/export": (request) => {
        exports.push(new URL(request.url).searchParams);
        return new Response(new Blob(["xlsx"]), {
          status: 200,
          headers: {
            "Content-Disposition": 'attachment; filename="statistics_DJ_20261010-0930.xlsx"',
          },
        });
      },
    },
  });
  return { queries, chartQueries, exports };
}

/** The card of a chart, found by its title. */
async function chartCard(title: string): Promise<HTMLElement> {
  return (await screen.findByText(title, { selector: ".ant-card-head-title" })).closest(
    ".ant-card",
  ) as HTMLElement;
}

/** Ant Design's styles make jsdom's visibility checks slow; these tests skip them. */
function setupUser() {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

afterEach(() => {
  Reflect.deleteProperty(URL, "createObjectURL");
  Reflect.deleteProperty(URL, "revokeObjectURL");
});

describe("StatisticsPage", () => {
  it("shows the last 7 days as KPI cards with definitions, then exports a preset", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:test"), revokeObjectURL: vi.fn() });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const calls = statsBackend();
    const user = setupUser();
    const { router } = renderAppAt("/statistics");
    const today = regionToday("Asia/Seoul");
    const week = presetRange("week", today);

    expect(await screen.findByText("1,053")).toBeInTheDocument();
    expect(Object.fromEntries(calls.queries.at(-1) ?? [])).toEqual({
      date_from: week.dateFrom,
      date_to: week.dateTo,
      region_id: "region-dj",
    });
    for (const label of ["Calls", "Completed trips", "Pooling ratio", "Detour rate (time)"]) {
      expect(screen.getByText(label)).toBeInTheDocument();
    }
    expect(screen.getByText("2.8%")).toBeInTheDocument();
    expect(screen.getByText("7 min")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Efficiency", hidden: true })).toBeInTheDocument();

    await user.hover(screen.getByText("Pooling ratio"));
    expect(
      await screen.findByText(
        "Share of completed calls that shared the vehicle with at least one other call.",
        undefined,
        // Ant Design shows a tooltip after a short delay; under a full parallel run on the
        // owner's laptop the default 1 s was not always enough.
        { timeout: 5_000 },
      ),
    ).toBeInTheDocument();

    await user.click(screen.getAllByLabelText("Period")[0] as HTMLElement);
    await user.click(await screen.findByText("Today"));
    await user.click(screen.getByRole("button", { name: /Search/, hidden: true }));
    await waitFor(() =>
      expect(router.state.location.search).toBe(`?date_from=${today}&date_to=${today}`),
    );
    // The page has asked for the new period (so it shows it) before exporting it.
    await waitFor(() => expect(calls.queries.at(-1)?.get("date_from")).toBe(today));
    await user.click(screen.getByRole("button", { name: /Export to Excel/, hidden: true }));

    expect(await screen.findByText("Saved statistics_DJ_20261010-0930.xlsx")).toBeInTheDocument();
    expect(Object.fromEntries(calls.exports[0] ?? [])).toEqual({
      date_from: today,
      date_to: today,
      region_id: "region-dj",
    });
  });

  it("tells an operator the figures are their own fleet's, without filter or export", async () => {
    statsBackend(USERS.operator);
    renderAppAt("/statistics");

    expect(await screen.findByText("1,053")).toBeInTheDocument();
    expect(screen.getByText("Figures for your operator's vehicles only.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Operator")).toBeNull();
    expect(screen.queryByRole("button", { name: /Export to Excel/, hidden: true })).toBeNull();
    expect(await screen.findByText("No calls in this period.")).toBeInTheDocument();
  });

  it("draws the four charts with legends, captions and a table view", async () => {
    const calls = statsBackend(USERS.admin, CHARTS);
    const user = setupUser();
    renderAppAt("/statistics");

    const outcomes = await chartCard("Calls by outcome");
    expect(within(outcomes).getByText("10 calls in the period")).toBeInTheDocument();
    expect(within(outcomes).getByText("6 (60%)")).toBeInTheDocument();
    expect(within(outcomes).getByText("Cancelled by rider")).toBeInTheDocument();

    const pooling = await chartCard("Pooling ratio");
    expect(within(pooling).getByText("Of 6 completed calls")).toBeInTheDocument();
    expect(within(pooling).getByText("50%")).toBeInTheDocument();
    const hours = await chartCard("Calls by hour of day");
    expect(within(hours).getByText("Busiest: 08:00–09:00 (4 calls)")).toBeInTheDocument();
    const daily = await chartCard("Daily trend");
    expect(within(daily).getByText("Completed")).toBeInTheDocument();
    expect(calls.chartQueries.at(-1)?.get("region_id")).toBe("region-dj");

    await user.click(within(outcomes).getByText("Table"));
    const rider = within(outcomes)
      .getByText("Cancelled by rider", { selector: "td, td *" })
      .closest("tr") as HTMLElement;
    expect(within(rider).getByText("2")).toBeInTheDocument();
    expect(within(rider).getByText("20%")).toBeInTheDocument();
    await user.click(within(daily).getByText("Table"));
    expect(within(daily).getByText("Oct 5", { selector: "td, td *" })).toBeInTheDocument();
  });

  it("narrows the cards, the charts and the export to one operator", async () => {
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:test"), revokeObjectURL: vi.fn() });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const calls = statsBackend();
    const user = setupUser();
    const { router } = renderAppAt("/statistics");
    await screen.findByText("1,053");

    await user.click(screen.getAllByLabelText("Operator")[0] as HTMLElement);
    const options = await screen.findAllByText("Bada Bus", {
      selector: ".ant-select-item-option *",
    });
    await user.click(options.at(-1) as HTMLElement);
    await user.click(screen.getByRole("button", { name: /Search/, hidden: true }));

    await waitFor(() => expect(router.state.location.search).toContain("operator_id=operator-b"));
    await waitFor(() => expect(calls.queries.at(-1)?.get("operator_id")).toBe("operator-b"));
    await waitFor(() => expect(calls.chartQueries.at(-1)?.get("operator_id")).toBe("operator-b"));
    await user.click(screen.getByRole("button", { name: /Export to Excel/, hidden: true }));
    await screen.findByText("Saved statistics_DJ_20261010-0930.xlsx");
    expect(calls.exports[0]?.get("operator_id")).toBe("operator-b");
  });
});
