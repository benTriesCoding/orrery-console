// One component for the three states every data view needs (FR-SHELL-08): while a query loads
// it shows "Loading…", if it fails the translated error with Retry, if it returns nothing
// "No data"; otherwise it draws the data. Pages in Phases 4-5 wrap their content in it:
//
//   const vehicles = useVehicles(regionId, filters);
//   <QueryView query={vehicles}>{(page) => <VehicleTable rows={page.items} />}</QueryView>
import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { EmptyState } from "./EmptyState";
import { ErrorState } from "./ErrorState";
import { isEmptyData } from "./isEmptyData";
import { LoadingState } from "./LoadingState";

interface QueryViewProps<T> {
  query: UseQueryResult<T>;
  /** When the data counts as "nothing to show"; by default an empty list or empty page. */
  isEmpty?: (data: T) => boolean;
  children: (data: T) => ReactNode;
}

export function QueryView<T>({ query, isEmpty = isEmptyData, children }: QueryViewProps<T>) {
  if (query.isPending) {
    return <LoadingState />;
  }
  if (query.isError) {
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  }
  if (isEmpty(query.data)) {
    return <EmptyState />;
  }
  return children(query.data);
}
