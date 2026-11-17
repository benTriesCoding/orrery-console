// TanStack Query: fetches, caches and refreshes server data for the pages.
// Settings shared by every query and mutation live here.
import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";

import { isApiError } from "./problem";
import { apiSession } from "./session";

/** Any request that comes back "unauthenticated" ends the session in the UI (-> login page). */
function handleError(error: unknown): void {
  if (isApiError(error) && error.kind === "unauthenticated") {
    apiSession.notifyUnauthenticated();
  }
}

/**
 * Retry a failed query once, but only if the server could not be reached or failed (5xx).
 * A 4xx answer (forbidden, not found, validation...) would not change on a second try.
 */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (isApiError(error) && error.status >= 400 && error.status < 500) {
    return false;
  }
  return failureCount < 1;
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({ onError: handleError }),
    mutationCache: new MutationCache({ onError: handleError }),
    defaultOptions: {
      queries: {
        retry: shouldRetry,
        staleTime: 30_000, // data younger than 30 s is reused without asking again
        refetchOnWindowFocus: false,
      },
      mutations: {
        retry: false, // never repeat a write automatically
      },
    },
  });
}
