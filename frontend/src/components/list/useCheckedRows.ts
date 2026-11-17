// Which rows of a list page are checked (FR-LIST-08). Checks belong to the rows on screen:
// they are dropped when the page, filters or sort change (`resetKey`), and a checked row
// that left the list (deleted, or no longer matching) no longer counts.
import { useState } from "react";

export interface CheckedRows {
  /** The checked rows that are still on screen. */
  ids: string[];
  set: (ids: string[]) => void;
  clear: () => void;
}

export function useCheckedRows(resetKey: string, rows: readonly { id: string }[]): CheckedRows {
  const [state, setState] = useState<{ key: string; ids: string[] }>({ key: resetKey, ids: [] });
  const shown = new Set(rows.map((row) => row.id));
  const ids = state.key === resetKey ? state.ids.filter((id) => shown.has(id)) : [];
  const set = (next: string[]) => setState({ key: resetKey, ids: next });
  return { ids, set, clear: () => set([]) };
}
