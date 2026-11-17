// The live state of the current region, shared with the dashboard's map and panels.
import { createContext, useContext } from "react";

import type { ConnectionState } from "./connection";
import type { LiveData } from "./liveData";

export interface LiveContextValue {
  /** The region the connection is for. */
  regionId: string;
  /** Null until the first snapshot (and again right after switching region). */
  data: LiveData | null;
  connection: ConnectionState;
}

export const LiveContext = createContext<LiveContextValue | null>(null);

export function useLive(): LiveContextValue {
  const value = useContext(LiveContext);
  if (!value) {
    throw new Error("useLive() must be used inside <LiveProvider>");
  }
  return value;
}
