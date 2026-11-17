// Loads the user's regions and keeps track of the current one (FR-SHELL-03/04).
// The current region is the user's saved default (from /auth/me), so switching region is a
// PATCH /auth/me/preferences: the choice is kept for the next login, and because every
// region-scoped query has the region ID in its key, all data re-loads for the new region.
import { type ReactNode, useCallback, useMemo } from "react";

import { useRegions, useUpdatePreferences } from "../api/queries";
import { useAuth, useCurrentUser } from "../auth/authContext";
import { ErrorState } from "../components/states/ErrorState";
import { LoadingState } from "../components/states/LoadingState";
import { RegionContext, type RegionContextValue } from "./regionContext";

export function RegionProvider({ children }: { children: ReactNode }) {
  const user = useCurrentUser();
  const { acceptSession } = useAuth();
  const regions = useRegions();
  const updatePreferences = useUpdatePreferences();
  const { mutateAsync } = updatePreferences;

  const selectRegion = useCallback(
    async (regionId: string) => {
      acceptSession(await mutateAsync({ default_region_id: regionId }));
    },
    [acceptSession, mutateAsync],
  );

  const list = regions.data;
  const value = useMemo<RegionContextValue>(() => {
    const available = list ?? [];
    return {
      regions: available,
      region:
        available.find((region) => region.id === user.default_region_id) ?? available[0] ?? null,
      selectRegion,
      switching: updatePreferences.isPending,
    };
  }, [list, user.default_region_id, selectRegion, updatePreferences.isPending]);

  if (regions.isError) {
    return <ErrorState fullPage error={regions.error} onRetry={() => void regions.refetch()} />;
  }
  if (!list) {
    return <LoadingState fullPage />;
  }
  return <RegionContext.Provider value={value}>{children}</RegionContext.Provider>;
}
