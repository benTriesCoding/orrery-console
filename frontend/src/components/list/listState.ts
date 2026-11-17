// The state of a list page (filters, search, period, sort, page) as it is kept in the URL
// query string (FR-LIST-02): a filtered, sorted page of a list can be bookmarked, shared, or
// reached with the browser's Back button. The parameter names are the API's own (requirements 7.1),
// so the state turns into the request without renaming:
//
//   /fleet/vehicles?status=active&q=DJ0&sort=capacity:desc&page=2&page_size=50
//
// These are pure functions; useListState() (a hook) connects them to React Router.

export const PAGE_SIZES = [10, 20, 50, 100] as const;
export type PageSize = (typeof PAGE_SIZES)[number];
export const DEFAULT_PAGE_SIZE: PageSize = 20;

/** Region-local calendar dates "YYYY-MM-DD", both included. */
export interface DateRange {
  dateFrom: string;
  dateTo: string;
}

export interface ListState {
  page: number;
  pageSize: PageSize;
  /** "field:asc" or "field:desc"; undefined = the endpoint's default order. */
  sort?: string;
  q?: string;
  qField?: string;
  dateFrom?: string;
  dateTo?: string;
  /** The page's own filters, e.g. { status: "active", operator_id: undefined }. */
  filters: Record<string, string | undefined>;
}

/** What a filter bar's Search button submits. */
export interface ListSearch {
  q?: string;
  qField?: string;
  dateFrom?: string;
  dateTo?: string;
  filters: Record<string, string | undefined>;
}

export interface ListOptions {
  /** Names of the page's filters (URL and API parameter names). */
  filterKeys: readonly string[];
  /** The period used while the URL has none, e.g. today for Trip history (FR-OPS-12). */
  defaultDates?: () => DateRange;
}

const LOCAL_DATE = /^\d{4}-\d{2}-\d{2}$/;

function text(params: URLSearchParams, name: string): string | undefined {
  const value = params.get(name)?.trim();
  return value ? value : undefined;
}

/** Read the list state from the URL; unusable values fall back to the defaults. */
export function parseListState(params: URLSearchParams, options: ListOptions): ListState {
  const page = Number(params.get("page"));
  const size = Number(params.get("page_size"));
  let dateFrom = text(params, "date_from");
  let dateTo = text(params, "date_to");
  if (!dateFrom || !dateTo || !LOCAL_DATE.test(dateFrom) || !LOCAL_DATE.test(dateTo)) {
    const fallback = options.defaultDates?.();
    dateFrom = fallback?.dateFrom;
    dateTo = fallback?.dateTo;
  }
  return {
    page: Number.isInteger(page) && page > 0 ? page : 1,
    pageSize: (PAGE_SIZES as readonly number[]).includes(size)
      ? (size as PageSize)
      : DEFAULT_PAGE_SIZE,
    sort: text(params, "sort"),
    q: text(params, "q"),
    qField: text(params, "q_field"),
    dateFrom,
    dateTo,
    filters: Object.fromEntries(options.filterKeys.map((key) => [key, text(params, key)])),
  };
}

/** The URL after changes: undefined/empty values are removed, the rest kept as they were. */
export function withParams(
  params: URLSearchParams,
  changes: Record<string, string | number | undefined>,
): URLSearchParams {
  const next = new URLSearchParams(params);
  for (const [name, value] of Object.entries(changes)) {
    if (value === undefined || value === "") {
      next.delete(name);
    } else {
      next.set(name, String(value));
    }
  }
  return next;
}

/** The URL changes for a new search: every filter, the search text and the period; page 1. */
export function searchChanges(
  search: ListSearch,
  options: ListOptions,
): Record<string, string | undefined> {
  const filters = Object.fromEntries(options.filterKeys.map((key) => [key, search.filters[key]]));
  return {
    ...filters,
    q: search.q?.trim() || undefined,
    q_field: search.q?.trim() ? search.qField : undefined,
    date_from: search.dateFrom,
    date_to: search.dateTo,
    page: undefined,
  };
}

/** The API query for the state: paging, sort, search, period and every filter that is set. */
export function listQuery(state: ListState): Record<string, string | number> {
  const query: Record<string, string | number> = { page: state.page, page_size: state.pageSize };
  const optional: Record<string, string | undefined> = {
    sort: state.sort,
    q: state.q,
    q_field: state.q ? state.qField : undefined,
    date_from: state.dateFrom,
    date_to: state.dateTo,
    ...state.filters,
  };
  for (const [name, value] of Object.entries(optional)) {
    if (value !== undefined) {
      query[name] = value;
    }
  }
  return query;
}
