// Colours and shapes of the maps (original palette; the live map's legend explains them).
// Vehicles: colour by live status. Stops: shape and colour by call type, grey when inactive.
// Service areas: colour by kind.
import type { AreaKind, LiveStatus, Stop } from "../api/types";

export const VEHICLE_COLORS: Record<LiveStatus, string> = {
  in_service: "#16A34A", // green: carrying or fetching riders
  idle: "#2563EB", // blue: in service, nothing to do
  returning: "#7C3AED", // violet: heading back to base
  on_break: "#D97706", // amber
  offline: "#6B7280", // grey
};

/** Order of the statuses in the legend. */
export const VEHICLE_STATUSES: LiveStatus[] = [
  "in_service",
  "idle",
  "returning",
  "on_break",
  "offline",
];

export type StopKind = Stop["call_type"] | "inactive";

/** Order of the stop kinds in the legend. */
export const STOP_KINDS: StopKind[] = ["on_demand", "reservation", "both", "inactive"];

export const STOP_COLORS: Record<StopKind, string> = {
  on_demand: "#0891B2", // cyan circle
  reservation: "#4F46E5", // indigo square
  both: "#0F766E", // teal diamond
  inactive: "#9CA3AF", // grey ring
};

export function stopKind(stop: Pick<Stop, "call_type" | "status">): StopKind {
  return stop.status === "inactive" ? "inactive" : stop.call_type;
}

export const AREA_COLORS: Record<AreaKind, { color: string; fillOpacity: number }> = {
  boundary: { color: "#0F766E", fillOpacity: 0.04 },
  green_zone: { color: "#16A34A", fillOpacity: 0.12 },
  restricted: { color: "#DC2626", fillOpacity: 0.1 },
  other: { color: "#64748B", fillOpacity: 0.08 },
};

export const WAITING_COLOR = "#EA580C"; // orange badge: riders waiting at a stop
export const DESTINATION_COLOR = "#9333EA"; // purple badge: riders on board going there
export const REPLAY_COLOR = "#0F766E"; // teal: the travelled path and its stops (trip replay)
