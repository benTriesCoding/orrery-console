// Test helpers for the live dashboard: a fake WebSocket the test drives by hand, and small
// builders for the records the live messages carry (invented test data, C-2).
import { vi } from "vitest";

import type {
  Call,
  KpiSet,
  LiveEvent,
  LiveMessage,
  LiveSnapshot,
  Stop,
  Vehicle,
  VehicleLiveState,
} from "../api/types";

/**
 * Stands in for the browser's WebSocket. The test plays the server:
 * socket.receive(message), socket.serverClose(code); `sent` records what the client sent.
 */
export class FakeWebSocket {
  static instances: FakeWebSocket[] = [];

  readonly url: string;
  readyState = 0; // 0 connecting, 1 open, 3 closed
  sent: string[] = [];
  closedWith: number | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
  }

  /** The socket opened most recently. */
  static latest(): FakeWebSocket {
    const socket = FakeWebSocket.instances.at(-1);
    if (!socket) {
      throw new Error("no WebSocket was opened");
    }
    return socket;
  }

  send(data: string): void {
    this.sent.push(data);
  }

  close(code = 1000): void {
    this.readyState = 3;
    this.closedWith = code;
  }

  receive(message: LiveMessage): void {
    this.readyState = 1;
    this.onmessage?.({ data: JSON.stringify(message) } as MessageEvent);
  }

  serverClose(code: number): void {
    this.readyState = 3;
    this.onclose?.({ code } as CloseEvent);
  }
}

/** Replace window.WebSocket with FakeWebSocket for this test (undone after every test). */
export function installFakeWebSocket(): typeof FakeWebSocket {
  FakeWebSocket.instances = [];
  vi.stubGlobal("WebSocket", FakeWebSocket);
  return FakeWebSocket;
}

const TS = "2026-10-05T00:00:00Z";
const RECORD = { created_at: TS, updated_at: TS, external_ref: null };

export function vehicle(id: string, regionId = "region-dj"): Vehicle {
  return {
    ...RECORD,
    id,
    region_id: regionId,
    fleet_type: "drt",
    operator_id: "operator-hanbit",
    display_name: id.toUpperCase(),
    plate_number: "00가0000",
    model: "Test Van",
    model_year: 2025,
    capacity: 8,
    wheelchair_spaces: 0,
    fuel_type: "electric",
    fuel_efficiency: 5,
    fuel_efficiency_unit: "km_per_kwh",
    status: "active",
    registered_at: TS,
  };
}

export function liveState(
  vehicleId: string,
  changes: Partial<VehicleLiveState> = {},
): VehicleLiveState {
  return {
    vehicle_id: vehicleId,
    region_id: "region-dj",
    lat: 36.37,
    lng: 127.35,
    heading_deg: 0,
    speed_mps: 0,
    status: "idle",
    onboard_count: 0,
    assigned_waiting_count: 0,
    updated_at: TS,
    ...changes,
  };
}

export function call(id: string, status: Call["status"] = "requested"): Call {
  return {
    ...RECORD,
    id,
    region_id: "region-dj",
    fleet_type: "drt",
    passenger_id: "passenger-1",
    booking_type: "on_demand",
    channel: "app",
    requested_at: TS,
    pickup_stop_id: "stop-1",
    dropoff_stop_id: "stop-2",
    party_size: 1,
    status,
  };
}

export function liveEvent(id: string, ts = TS): LiveEvent {
  return { ...RECORD, id, region_id: "region-dj", ts, type: "call_created", call_id: "c1" };
}

export function kpis(calls: number): KpiSet {
  return {
    region_id: "region-dj",
    period_start: TS,
    period_end: TS,
    calls,
    completed_trips: 0,
    riders_served: 0,
    cancellations: 0,
    no_shows: 0,
    distance_m: 0,
  };
}

export function stop(id: string, lat: number, lng: number, changes: Partial<Stop> = {}): Stop {
  return {
    ...RECORD,
    id,
    region_id: "region-dj",
    fleet_type: "drt",
    code: id.toUpperCase(),
    name: { en: `Stop ${id}`, ko: `정류장 ${id}` },
    lat,
    lng,
    call_type: "on_demand",
    category: "existing",
    status: "permanent",
    ...changes,
  };
}

/** A square service area around the demo centre, as GET /service-areas returns it. */
export function serviceArea(id: string, kind: "boundary" | "green_zone" = "boundary") {
  return {
    ...RECORD,
    id,
    region_id: "region-dj",
    fleet_type: "drt" as const,
    name: { en: `Area ${id}` },
    kind,
    description: null,
    geometry: {
      type: "Polygon" as const,
      coordinates: [
        [
          [127.34, 36.36],
          [127.36, 36.36],
          [127.36, 36.38],
          [127.34, 36.38],
          [127.34, 36.36],
        ],
      ],
    },
    visible_on_map: true,
  };
}

export function snapshotMessage(
  changes: Partial<LiveSnapshot> = {},
): Extract<LiveMessage, { type: "snapshot" }> {
  return {
    type: "snapshot",
    ts: TS,
    data: {
      region_id: "region-dj",
      ts: TS,
      vehicles: [vehicle("v1"), vehicle("v2")],
      live_states: [liveState("v1"), liveState("v2")],
      drivers: [{ id: "driver-1", name: "Test Driver" }],
      active_calls: [call("c1")],
      recent_events: [liveEvent("e1")],
      ...changes,
    },
  };
}
