// A list page's filters, sort and page, kept in the URL (FR-LIST-02); see listState.ts.
//
//   const list = useListState({ filterKeys: ["operator_id", "status"] });
//   const vehicles = useVehicles(region.id, list.query);
//   <FilterBar state={list.state} onSearch={list.search} onReset={list.reset} ... />
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router";

import {
  DEFAULT_PAGE_SIZE,
  listQuery,
  type ListOptions,
  type ListSearch,
  type ListState,
  parseListState,
  searchChanges,
  withParams,
} from "./listState";

export interface ListControls {
  state: ListState;
  /** The state as API query parameters (page, page_size, sort, q, q_field, dates, filters). */
  query: Record<string, string | number>;
  /** Apply a new search (Search button, Enter, a status tab); goes back to page 1. */
  search: (search: ListSearch) => void;
  setPage: (page: number, pageSize: number) => void;
  setSort: (sort: string | undefined) => void;
  /** Clear everything: the defaults apply again (Reset button). */
  reset: () => void;
}

export function useListState(options: ListOptions): ListControls {
  const [params, setParams] = useSearchParams();
  const { filterKeys, defaultDates } = options;

  const state = useMemo(
    () => parseListState(params, { filterKeys, defaultDates }),
    [params, filterKeys, defaultDates],
  );
  const query = useMemo(() => listQuery(state), [state]);

  const search = useCallback(
    (next: ListSearch) =>
      setParams((current) => withParams(current, searchChanges(next, { filterKeys }))),
    [setParams, filterKeys],
  );
  const setPage = useCallback(
    (page: number, pageSize: number) =>
      setParams((current) =>
        withParams(current, {
          page: page > 1 ? page : undefined,
          page_size: pageSize === DEFAULT_PAGE_SIZE ? undefined : pageSize,
        }),
      ),
    [setParams],
  );
  const setSort = useCallback(
    (sort: string | undefined) =>
      setParams((current) => withParams(current, { sort, page: undefined })),
    [setParams],
  );
  const reset = useCallback(() => setParams(new URLSearchParams()), [setParams]);

  return { state, query, search, setPage, setSort, reset };
}
