// The list table (FR-LIST-03): numbered rows, total, server paging and sorting, row click,
// row checkboxes (FR-LIST-08), and the error state with Retry (FR-SHELL-08).
import { useQuery } from "@tanstack/react-query";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../../api/problem";
import { applyLocale } from "../../i18n";
import { renderWithQuery } from "../../test/render";
import { DataTable } from "./DataTable";
import { parseListState } from "./listState";

interface Bus {
  id: string;
  name: string;
  seats: number;
}

const BUSES: Bus[] = Array.from({ length: 20 }, (_, index) => ({
  id: `bus-${index + 1}`,
  name: `Bus ${index + 1}`,
  seats: 10 + index,
}));

function Buses({
  load,
  url = "",
  onPage = vi.fn(),
  onSort = vi.fn(),
  onRowClick,
  checked,
}: {
  load: () => Promise<{ items: Bus[]; total: number }>;
  url?: string;
  onPage?: (page: number, size: number) => void;
  onSort?: (sort: string | undefined) => void;
  onRowClick?: (bus: Bus) => void;
  checked?: { ids: string[]; onChange: (ids: string[]) => void };
}) {
  const query = useQuery({ queryKey: ["buses", url], queryFn: load });
  return (
    <DataTable<Bus>
      label="Buses"
      query={query}
      state={parseListState(new URLSearchParams(url), { filterKeys: [] })}
      columns={[
        { key: "name", title: "Name", dataIndex: "name" },
        { key: "seats", title: "Seats", dataIndex: "seats", sorter: true },
      ]}
      onPage={onPage}
      onSort={onSort}
      onRowClick={onRowClick}
      checked={checked && { ...checked, rowLabel: (bus) => `Check ${bus.name}` }}
    />
  );
}

beforeEach(() => {
  applyLocale("en");
});

describe("DataTable", () => {
  it("numbers the rows from the page's first one and shows the total", async () => {
    renderWithQuery(
      <Buses url="page=2" load={() => Promise.resolve({ items: BUSES, total: 45 })} />,
    );

    const first = await screen.findByRole("row", { name: /Bus 1 / });
    expect(within(first).getByText("21")).toBeInTheDocument();
    expect(screen.getByText("45 items")).toBeInTheDocument();
  });

  it("asks for another page, a sort order, or a row", async () => {
    const user = userEvent.setup();
    const onPage = vi.fn();
    const onSort = vi.fn();
    const onRowClick = vi.fn();
    renderWithQuery(
      <Buses
        load={() => Promise.resolve({ items: BUSES, total: 45 })}
        onPage={onPage}
        onSort={onSort}
        onRowClick={onRowClick}
      />,
    );

    await user.click(await screen.findByTitle("2"));
    await user.click(screen.getByRole("columnheader", { name: "Seats" }));
    await user.click(screen.getByText("Bus 3"));

    expect(onPage).toHaveBeenCalledWith(2, 20);
    expect(onSort).toHaveBeenCalledWith("seats:asc");
    expect(onRowClick).toHaveBeenCalledWith(BUSES[2]);
  });

  it("shows a translated error with Retry", async () => {
    const user = userEvent.setup();
    const load = vi
      .fn()
      .mockRejectedValueOnce(new ApiError(0, "network", null))
      .mockResolvedValue({ items: BUSES.slice(0, 1), total: 1 });
    renderWithQuery(<Buses load={load} />);

    await user.click(await screen.findByRole("button", { name: "Retry" }));

    expect(await screen.findByText("Bus 1")).toBeInTheDocument();
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("checks rows with their own checkbox, without opening them", async () => {
    const user = userEvent.setup();
    const onRowClick = vi.fn();
    const onChange = vi.fn();
    renderWithQuery(
      <Buses
        load={() => Promise.resolve({ items: BUSES.slice(0, 3), total: 3 })}
        onRowClick={onRowClick}
        checked={{ ids: ["bus-2"], onChange }}
      />,
    );

    const box = await screen.findByRole("checkbox", { name: "Check Bus 1" });
    expect(screen.getByRole("checkbox", { name: "Check Bus 2" })).toBeChecked();
    await user.click(box);

    expect(onChange).toHaveBeenLastCalledWith(["bus-2", "bus-1"]);
    expect(onRowClick).not.toHaveBeenCalled();
    await user.click(screen.getByText("Bus 3"));
    expect(onRowClick).toHaveBeenCalledWith(BUSES[2]);
  });
});
