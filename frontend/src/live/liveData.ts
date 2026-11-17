// The live state of one region, built from the WebSocket messages (requirements 7.3):
// - snapshot replaces everything (also after every reconnect: local state is discarded);
// - positions update the vehicles that moved;
// - event adds an event to the front of the list (newest first, at most MAX_EVENTS);
// - call_update adds or changes an open call and removes it once it is finished;
// - kpi_tick replaces today's KPIs.
// Pure functions only: easy to test, and React re-renders exactly what changed.
import type {
  Call,
  CallStatus,
  KpiSet,
  LiveDriver,
  LiveEvent,
  LiveMessage,
  Vehicle,
  VehicleLiveState,
} from "../api/types";

/** The event log keeps the latest 200 events (FR-DASH-07). */
export const MAX_EVENTS = 200;

/** Calls that are still waiting or riding; any other status ends the call on the map. */
export const OPEN_CALL_STATUSES: ReadonlySet<CallStatus> = new Set([
  "requested",
  "assigned",
  "waiting_pickup",
  "on_board",
]);

export interface LiveData {
  regionId: string;
  /** Time of the latest message that changed something (ISO, UTC). */
  updatedAt: string;
  vehicles: Record<string, Vehicle>;
  states: Record<string, VehicleLiveState>;
  drivers: Record<string, LiveDriver>;
  calls: Record<string, Call>;
  /** Newest first. */
  events: LiveEvent[];
  /** Today's KPIs from the latest kpi_tick; null until the first one arrives. */
  kpis: KpiSet | null;
}

function byId<T extends { id: string }>(items: T[]): Record<string, T> {
  return Object.fromEntries(items.map((item) => [item.id, item]));
}

/** The state after one message. Messages before the first snapshot are ignored. */
export function applyLiveMessage(data: LiveData | null, message: LiveMessage): LiveData | null {
  if (message.type === "snapshot") {
    const snapshot = message.data;
    return {
      regionId: snapshot.region_id,
      updatedAt: message.ts,
      vehicles: byId(snapshot.vehicles),
      states: Object.fromEntries(snapshot.live_states.map((state) => [state.vehicle_id, state])),
      drivers: byId(snapshot.drivers),
      calls: byId(snapshot.active_calls.filter((call) => OPEN_CALL_STATUSES.has(call.status))),
      events: snapshot.recent_events.slice(0, MAX_EVENTS),
      kpis: null,
    };
  }
  if (data === null) {
    return null;
  }
  switch (message.type) {
    case "positions": {
      const states = { ...data.states };
      for (const state of message.data) {
        states[state.vehicle_id] = state;
      }
      return { ...data, states, updatedAt: message.ts };
    }
    case "event": {
      if (data.events.some((event) => event.id === message.data.id)) {
        return data;
      }
      const events = [message.data, ...data.events].slice(0, MAX_EVENTS);
      return { ...data, events, updatedAt: message.ts };
    }
    case "call_update": {
      const call = message.data;
      const calls = { ...data.calls };
      if (OPEN_CALL_STATUSES.has(call.status)) {
        calls[call.id] = call;
      } else if (call.id in calls) {
        delete calls[call.id];
      } else {
        return data;
      }
      return { ...data, calls, updatedAt: message.ts };
    }
    case "kpi_tick":
      return { ...data, kpis: message.data };
    case "ping":
      return data;
  }
}
