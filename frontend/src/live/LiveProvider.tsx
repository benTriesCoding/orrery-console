// Opens the live WebSocket for a region and keeps its state for the components below it
// (R-4: live data reaches the UI only through this stream; nothing polls).
// Switching region closes the old connection and connects to the new region; the state is
// kept per region, so data from two regions never mixes (FR-SHELL-04).
// A refused connection (4403) asks GET /auth/me: if the session has ended, the app returns
// to the login page the usual way (D-049); otherwise the refusal is shown.
import { type ReactNode, useEffect, useMemo, useReducer } from "react";

import { api, unwrap } from "../api/client";
import { isApiError } from "../api/problem";
import { apiSession } from "../api/session";
import type { LiveMessage } from "../api/types";
import { type ConnectionState, LiveConnection } from "./connection";
import { LiveContext, type LiveContextValue } from "./liveContext";
import { applyLiveMessage, type LiveData } from "./liveData";

const CONNECTING: ConnectionState = { status: "connecting", lost: false };

interface State {
  regionId: string | null;
  data: LiveData | null;
  connection: ConnectionState;
}

type Action =
  | { type: "message"; regionId: string; message: LiveMessage }
  | { type: "connection"; regionId: string; connection: ConnectionState };

function reducer(state: State, action: Action): State {
  // An action for another region than the one held starts that region from scratch.
  const current =
    state.regionId === action.regionId
      ? state
      : { regionId: action.regionId, data: null, connection: CONNECTING };
  if (action.type === "connection") {
    return { ...current, connection: action.connection };
  }
  const data = applyLiveMessage(current.data, action.message);
  return data === current.data ? current : { ...current, data };
}

/** After a refusal: end the UI session if the server session is gone. */
function checkSession(): void {
  unwrap(api.GET("/api/v1/auth/me")).catch((error: unknown) => {
    if (isApiError(error) && error.kind === "unauthenticated") {
      apiSession.notifyUnauthenticated();
    }
  });
}

export function LiveProvider({ regionId, children }: { regionId: string; children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, {
    regionId: null,
    data: null,
    connection: CONNECTING,
  });

  useEffect(() => {
    const live = new LiveConnection({
      regionId,
      onMessage: (message) => dispatch({ type: "message", regionId, message }),
      onState: (connection) => dispatch({ type: "connection", regionId, connection }),
      onRefused: checkSession,
    });
    live.start();
    return () => live.stop();
  }, [regionId]);

  const value = useMemo<LiveContextValue>(
    () =>
      state.regionId === regionId
        ? { regionId, data: state.data, connection: state.connection }
        : { regionId, data: null, connection: CONNECTING }, // just switched region
    [regionId, state],
  );
  return <LiveContext.Provider value={value}>{children}</LiveContext.Provider>;
}
