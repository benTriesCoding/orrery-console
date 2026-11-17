// The table of a list page (FR-LIST-03): server-side paging (10/20/50/100 rows), sortable
// columns, the total count, and a running "No." column. Loading, "No data" and errors with
// Retry follow FR-SHELL-08. Clicking a row (or Enter on it) opens it (FR-LIST-05); a page
// that selects rows instead (Stops: the row's stop on the map) marks one with selectedId.
// A page with bulk actions (FR-LIST-08) passes `checked`: a checkbox column (before No.)
// whose clicks never open the row.
//
// A column is sortable when it has `sorter: true`; its `key` is the API's sort field.
import type { UseQueryResult } from "@tanstack/react-query";
import { type CheckboxProps, Table } from "antd";
import type { ColumnsType, ColumnType } from "antd/es/table";
import type { SorterResult, SortOrder } from "antd/es/table/interface";
import type { KeyboardEvent, MouseEvent } from "react";

import { useT } from "../../i18n/useT";
import { ErrorState } from "../states/ErrorState";
import { PAGE_SIZES, type ListState } from "./listState";

const SORT_DIRECTIONS: SortOrder[] = ["ascend", "descend"];

interface PageOf<T> {
  items: T[];
  total: number;
}

interface DataTableProps<T extends { id: string }> {
  query: UseQueryResult<PageOf<T>>;
  columns: ColumnsType<T>;
  state: ListState;
  onPage: (page: number, pageSize: number) => void;
  onSort: (sort: string | undefined) => void;
  onRowClick?: (row: T) => void;
  /** The row shown as selected (highlighted, aria-selected), if any. */
  selectedId?: string | null;
  /** Accessible name of the table, e.g. the page title. */
  label: string;
  /** Row checkboxes (FR-LIST-08): the checked rows' IDs and how to change them. */
  checked?: {
    ids: string[];
    onChange: (ids: string[]) => void;
    /** The accessible name of a row's checkbox, e.g. its title. */
    rowLabel: (row: T) => string;
    /** Rows that may be checked (default: every row); the others get a disabled box. */
    selectable?: (row: T) => boolean;
  };
}

/** A checkbox's accessible name. antd passes it on to the <input>; its typing lacks aria-*. */
function labelled(label: string): CheckboxProps {
  return { "aria-label": label } as CheckboxProps;
}

/** A click or key press inside the checkbox column, which must not open the row. */
function inCheckboxColumn(event: MouseEvent | KeyboardEvent): boolean {
  const target = event.target as HTMLElement | null;
  return Boolean(target?.closest?.(".ant-table-selection-column"));
}

function sortOrderOf(state: ListState, key: unknown): "ascend" | "descend" | null {
  const [field, direction] = (state.sort ?? "").split(":");
  if (field !== key) {
    return null;
  }
  return direction === "desc" ? "descend" : "ascend";
}

function sortOf<T>(sorter: SorterResult<T> | SorterResult<T>[]): string | undefined {
  const single = Array.isArray(sorter) ? sorter[0] : sorter;
  if (!single?.order || single.columnKey === undefined) {
    return undefined;
  }
  return `${String(single.columnKey)}:${single.order === "descend" ? "desc" : "asc"}`;
}

export function DataTable<T extends { id: string }>({
  query,
  columns,
  state,
  onPage,
  onSort,
  onRowClick,
  selectedId,
  label,
  checked,
}: DataTableProps<T>) {
  const { t } = useT();

  if (query.isError) {
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  }

  const first = (state.page - 1) * state.pageSize;
  const numbered: ColumnsType<T> = [
    {
      key: "no",
      title: t("list:table.no"),
      width: 64,
      align: "right",
      render: (_value, _row, index) => first + index + 1,
    },
    ...columns.map((column): ColumnType<T> => {
      const plain = column as ColumnType<T>;
      return plain.sorter
        ? { ...plain, sortOrder: sortOrderOf(state, plain.key), sortDirections: SORT_DIRECTIONS }
        : plain;
    }),
  ];

  return (
    <Table<T>
      aria-label={label}
      rowKey="id"
      size="middle"
      columns={numbered}
      dataSource={query.data?.items ?? []}
      loading={query.isFetching}
      scroll={{ x: "max-content" }}
      showSorterTooltip={false}
      // Ant Design's own "selected row" look, without its checkbox selection.
      rowClassName={(row) => (row.id === selectedId ? "ant-table-row-selected" : "")}
      rowSelection={
        checked && {
          selectedRowKeys: checked.ids,
          onChange: (keys) => checked.onChange(keys.map(String)),
          preserveSelectedRowKeys: false,
          columnWidth: 48,
          getCheckboxProps: (row) => ({
            ...labelled(checked.rowLabel(row)),
            disabled: checked.selectable ? !checked.selectable(row) : false,
          }),
          getTitleCheckboxProps: () => labelled(t("list:table.checkAll")),
        }
      }
      pagination={{
        current: state.page,
        pageSize: state.pageSize,
        total: query.data?.total ?? 0,
        showSizeChanger: true,
        pageSizeOptions: PAGE_SIZES.map(String),
        showTotal: (total) => t("common:table.total", { count: total }),
      }}
      onChange={(pagination, _filters, sorter, extra) => {
        if (extra.action === "sort") {
          onSort(sortOf(sorter));
        } else if (extra.action === "paginate") {
          onPage(pagination.current ?? 1, pagination.pageSize ?? state.pageSize);
        }
      }}
      onRow={
        onRowClick
          ? (row) => ({
              "aria-selected": selectedId === undefined ? undefined : row.id === selectedId,
              onClick: (event) => {
                if (!inCheckboxColumn(event)) {
                  onRowClick(row);
                }
              },
              onKeyDown: (event) => {
                if (event.key === "Enter" && !inCheckboxColumn(event)) {
                  onRowClick(row);
                }
              },
              tabIndex: 0,
              style: { cursor: "pointer" },
            })
          : undefined
      }
    />
  );
}
