// The region the user is working in (requirements 7.1 region scope, FR-SHELL-03/04), shared with every
// page inside the app shell. Pages use region.id as the API's region_id and in query keys.
import { createContext, useContext, useMemo } from "react";

import type { Region } from "../api/types";
import { type FormatContext, formatContextFor } from "../format";
import { useT } from "../i18n/useT";

export interface RegionContextValue {
  /** Regions the user may use (from GET /regions). */
  regions: Region[];
  /** The current region: the user's default, else the first one; null if there is none. */
  region: Region | null;
  /** Switch region and save it as the user's default (PATCH /auth/me/preferences). */
  selectRegion: (regionId: string) => Promise<void>;
  switching: boolean;
}

export const RegionContext = createContext<RegionContextValue | null>(null);

export function useRegion(): RegionContextValue {
  const value = useContext(RegionContext);
  if (!value) {
    throw new Error("useRegion() must be used inside <RegionProvider>");
  }
  return value;
}

/** Formatting settings for the current region and UI language (null without a region). */
export function useFormatContext(): FormatContext | null {
  const { region } = useRegion();
  const { i18n } = useT();
  return useMemo(
    () => (region ? formatContextFor(region, i18n.language) : null),
    [region, i18n.language],
  );
}
