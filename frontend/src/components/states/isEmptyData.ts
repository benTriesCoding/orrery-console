// When loaded data counts as "nothing to show" (QueryView's default, FR-SHELL-08).

/** Empty list, or an empty page of the API's {items, total, page, page_size} shape. */
export function isEmptyData(data: unknown): boolean {
  if (data === null || data === undefined) {
    return true;
  }
  if (Array.isArray(data)) {
    return data.length === 0;
  }
  if (typeof data === "object" && "items" in data && Array.isArray(data.items)) {
    return data.items.length === 0;
  }
  return false;
}
