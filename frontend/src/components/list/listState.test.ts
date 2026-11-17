import { describe, expect, it } from "vitest";

import { listQuery, parseListState, searchChanges, withParams } from "./listState";

const OPTIONS = { filterKeys: ["status", "operator_id"] };

describe("list state in the URL", () => {
  it("reads paging, sort, search and filters, with defaults for anything missing or wrong", () => {
    const state = parseListState(
      new URLSearchParams(
        "page=3&page_size=50&sort=capacity:desc&q=DJ&q_field=plate&status=active",
      ),
      OPTIONS,
    );
    const fallback = parseListState(new URLSearchParams("page=-2&page_size=15"), OPTIONS);

    expect(state).toEqual({
      page: 3,
      pageSize: 50,
      sort: "capacity:desc",
      q: "DJ",
      qField: "plate",
      dateFrom: undefined,
      dateTo: undefined,
      filters: { status: "active", operator_id: undefined },
    });
    expect([fallback.page, fallback.pageSize]).toEqual([1, 20]);
  });

  it("uses the default period until the URL has a complete, valid one", () => {
    const options = {
      ...OPTIONS,
      defaultDates: () => ({ dateFrom: "2026-10-10", dateTo: "2026-10-10" }),
    };

    const none = parseListState(new URLSearchParams(), options);
    const half = parseListState(new URLSearchParams("date_from=2026-10-01"), options);
    const chosen = parseListState(
      new URLSearchParams("date_from=2026-10-01&date_to=2026-10-03"),
      options,
    );

    expect([none.dateFrom, none.dateTo]).toEqual(["2026-10-10", "2026-10-10"]);
    expect([half.dateFrom, half.dateTo]).toEqual(["2026-10-10", "2026-10-10"]);
    expect([chosen.dateFrom, chosen.dateTo]).toEqual(["2026-10-01", "2026-10-03"]);
  });

  it("a new search sets every filter, drops empty ones and goes back to page 1", () => {
    const before = new URLSearchParams("page=4&status=active&sort=capacity:asc");

    const after = withParams(
      before,
      searchChanges({ filters: { operator_id: "op-1" }, q: "  ", qField: "plate" }, OPTIONS),
    );

    expect(after.toString()).toBe("sort=capacity%3Aasc&operator_id=op-1");
  });

  it("turns the state into API query parameters", () => {
    const state = parseListState(
      new URLSearchParams(
        "q=DJ&q_field=plate&status=active&date_from=2026-10-01&date_to=2026-10-02",
      ),
      OPTIONS,
    );

    expect(listQuery(state)).toEqual({
      page: 1,
      page_size: 20,
      q: "DJ",
      q_field: "plate",
      status: "active",
      date_from: "2026-10-01",
      date_to: "2026-10-02",
    });
  });
});
