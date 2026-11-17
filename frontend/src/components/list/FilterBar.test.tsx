// The filter bar (FR-LIST-01): applied values come from the list state; Search and Enter
// submit, Reset clears. Filters the bar does not show (status tabs) keep their values.
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { applyLocale } from "../../i18n";
import { renderWithQuery } from "../../test/render";
import { FilterBar } from "./FilterBar";
import { parseListState } from "./listState";

const OPTIONS = { filterKeys: ["status", "tab"] };

function renderBar(url: string) {
  const onSearch = vi.fn();
  const onReset = vi.fn();
  renderWithQuery(
    <FilterBar
      state={parseListState(new URLSearchParams(url), OPTIONS)}
      onSearch={onSearch}
      onReset={onReset}
      selects={[
        {
          name: "status",
          label: "Status",
          options: [
            { value: "active", label: "Active" },
            { value: "inactive", label: "Inactive" },
          ],
        },
      ]}
      period={{ timeZone: "Asia/Seoul" }}
      searchFields={[{ value: "plate_number", label: "Plate number" }]}
    />,
  );
  return { onSearch, onReset };
}

beforeEach(() => {
  applyLocale("en");
});

describe("FilterBar", () => {
  it("shows the applied filters and submits them, edited, with Enter", async () => {
    const user = userEvent.setup();
    const { onSearch } = renderBar(
      "status=active&tab=open&date_from=2026-10-01&date_to=2026-10-03",
    );

    expect(screen.getByText("Active")).toBeInTheDocument();
    expect(screen.getByDisplayValue("2026-10-01")).toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: "Search for" }), "1003{Enter}");

    expect(onSearch).toHaveBeenCalledWith({
      filters: { status: "active", tab: "open" },
      dateFrom: "2026-10-01",
      dateTo: "2026-10-03",
      q: "1003",
      qField: undefined,
    });
  });

  it("offers the date presets and clears everything with Reset", async () => {
    const user = userEvent.setup();
    const { onReset } = renderBar("");

    await user.click(screen.getByRole("button", { name: /Reset/ }));
    await user.click(screen.getAllByRole("textbox")[0] as HTMLElement);

    expect(onReset).toHaveBeenCalledTimes(1);
    for (const preset of ["Today", "1 week", "1 month", "3 months"]) {
      expect(await screen.findByText(preset)).toBeInTheDocument();
    }
  });
});
