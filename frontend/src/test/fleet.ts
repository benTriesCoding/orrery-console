// Test helpers for the fleet and trip-history pages: builders for operators and trips
// (invented test data, C-2) and small fakes of the list and write endpoints that record
// what the page asked for (fakeFleet: vehicles and trips; fakeOperators and fakeDrivers: the
// Operators and Drivers pages).
import type { Driver, Operator, Trip, Vehicle, VehicleStatus } from "../api/types";
import { type FetchHandler, jsonResponse, problemResponse } from "./fetch";

const TS = "2026-10-05T00:00:00Z";
const RECORD = { created_at: TS, updated_at: TS, external_ref: null };

export function operator(id: string, name: string): Operator {
  return {
    ...RECORD,
    id,
    region_id: "region-dj",
    fleet_type: "drt",
    name,
    address: "1 Test-ro (fictional)",
    phone: "042-***-0000",
    business_reg_no: "000-00-00000",
    license_file_url: null,
    registered_at: TS,
    is_active: true,
  };
}

export function trip(id: string, changes: Partial<Trip> = {}): Trip {
  return {
    ...RECORD,
    id,
    region_id: "region-dj",
    fleet_type: "drt",
    vehicle_id: "v1",
    driver_id: "driver-1",
    operator_id: "operator-hanbit",
    from_stop_id: "stop-1",
    to_stop_id: "stop-2",
    started_at: "2026-10-10T00:10:00Z",
    ended_at: "2026-10-10T00:25:00Z",
    distance_m: 4200,
    call_ids: ["call-1"],
    path: null,
    vehicle_name: "V1",
    operator_name: "Hanbit Transit",
    driver_name: "Test Driver",
    passenger_ids: ["DJ000101"],
    ...changes,
  };
}

/** A page of a list endpoint, as the API answers. */
export function page<T>(items: T[], total = items.length) {
  return { items, total, page: 1, page_size: 20 };
}

/** What the page sent to the fake: query strings of the list calls, and the write bodies. */
export interface FleetCalls {
  vehicleQueries: URLSearchParams[];
  tripQueries: URLSearchParams[];
  exportQueries: URLSearchParams[];
  created: unknown[];
  updated: { id: string; body: unknown }[];
  statuses: { id: string; status: VehicleStatus }[];
}

interface FakeFleetOptions {
  operators?: Operator[];
  vehicles?: Vehicle[];
  trips?: Trip[];
  /** Answer POST /vehicles with this response (e.g. a 422 problem); undefined = create. */
  createResponse?: () => Response | undefined;
}

/**
 * Fake /operators, /vehicles (list, export, create, edit, status) and /trips (list, export).
 * Lists return every record (the server's filtering is tested in the backend); writes change
 * the records.
 */
export function fakeFleet({
  operators = [],
  vehicles = [],
  trips = [],
  createResponse,
}: FakeFleetOptions = {}): { routes: Record<string, FetchHandler>; calls: FleetCalls } {
  const records = [...vehicles];
  const calls: FleetCalls = {
    vehicleQueries: [],
    tripQueries: [],
    exportQueries: [],
    created: [],
    updated: [],
    statuses: [],
  };
  const idFrom = (request: Request) => new URL(request.url).pathname.split("/")[4] ?? "";
  const find = (id: string) => records.find((record) => record.id === id);

  const routes: Record<string, FetchHandler> = {
    "GET /api/v1/operators": () => jsonResponse(page(operators)),
    "GET /api/v1/vehicles": (request) => {
      calls.vehicleQueries.push(new URL(request.url).searchParams);
      return jsonResponse(page(records));
    },
    "GET /api/v1/vehicles/export": (request) => {
      calls.exportQueries.push(new URL(request.url).searchParams);
      return new Response(new Blob(["xlsx"]), {
        status: 200,
        headers: { "Content-Disposition": 'attachment; filename="vehicles_DJ_20261010-0930.xlsx"' },
      });
    },
    "POST /api/v1/vehicles": async (request) => {
      const body = (await request.json()) as Omit<Vehicle, "id">;
      calls.created.push(body);
      const answer = createResponse?.();
      if (answer) {
        return answer;
      }
      const created: Vehicle = {
        ...RECORD,
        ...body,
        id: `v-new-${records.length}`,
        region_id: "region-dj",
        status: "active",
        registered_at: TS,
      };
      records.push(created);
      return jsonResponse(created, 201);
    },
    "GET /api/v1/trips": (request) => {
      calls.tripQueries.push(new URL(request.url).searchParams);
      return jsonResponse(page(trips));
    },
    "GET /api/v1/trips/export": (request) => {
      calls.exportQueries.push(new URL(request.url).searchParams);
      return new Response(new Blob(["xlsx"]), {
        status: 200,
        headers: { "Content-Disposition": 'attachment; filename="trips_DJ_20261010-0930.xlsx"' },
      });
    },
  };
  for (const record of vehicles) {
    routes[`PATCH /api/v1/vehicles/${record.id}`] = async (request) => {
      const body = (await request.json()) as Partial<Vehicle>;
      calls.updated.push({ id: idFrom(request), body });
      const stored = find(record.id);
      if (!stored) {
        return problemResponse(404, "not-found");
      }
      Object.assign(stored, body);
      return jsonResponse(stored);
    };
    routes[`POST /api/v1/vehicles/${record.id}/status`] = async (request) => {
      const { status } = (await request.json()) as { status: VehicleStatus };
      calls.statuses.push({ id: idFrom(request), status });
      const stored = find(record.id);
      if (!stored) {
        return problemResponse(404, "not-found");
      }
      stored.status = status;
      return jsonResponse(stored);
    };
  }
  return { routes, calls };
}

/**
 * What the Operators page sent: list and export queries, write bodies, and the operators a
 * licence was uploaded for. (jsdom's FormData cannot travel through Node's Request, so the
 * uploaded file itself is checked in the page test by watching FormData.append.)
 */
export interface OperatorCalls {
  listQueries: URLSearchParams[];
  exportQueries: URLSearchParams[];
  created: unknown[];
  updated: { id: string; body: unknown }[];
  uploads: string[];
}

/** The id POST /operators gives the operator it creates. */
export const NEW_OPERATOR_ID = "operator-new";

/**
 * Fake /operators: list, export, create, edit, licence upload and download, for the given
 * operators and the one POST creates (NEW_OPERATOR_ID). Lists return every record.
 */
export function fakeOperators(operators: Operator[] = []): {
  routes: Record<string, FetchHandler>;
  calls: OperatorCalls;
} {
  const records = [...operators];
  const calls: OperatorCalls = {
    listQueries: [],
    exportQueries: [],
    created: [],
    updated: [],
    uploads: [],
  };
  const file = (name: string) =>
    new Response(new Blob(["file"]), {
      status: 200,
      headers: { "Content-Disposition": `attachment; filename="${name}"` },
    });

  const routes: Record<string, FetchHandler> = {
    "GET /api/v1/operators": (request) => {
      calls.listQueries.push(new URL(request.url).searchParams);
      return jsonResponse(page(records));
    },
    "GET /api/v1/operators/export": (request) => {
      calls.exportQueries.push(new URL(request.url).searchParams);
      return file("operators_DJ_20261010-0930.xlsx");
    },
    "POST /api/v1/operators": async (request) => {
      const body = (await request.json()) as Partial<Operator>;
      calls.created.push(body);
      const created: Operator = {
        ...operator(NEW_OPERATOR_ID, body.name ?? ""),
        ...body,
        license_file_url: null,
      };
      records.push(created);
      return jsonResponse(created, 201);
    },
  };
  for (const id of [...operators.map((item) => item.id), NEW_OPERATOR_ID]) {
    const find = () => records.find((record) => record.id === id);
    routes[`PATCH /api/v1/operators/${id}`] = async (request) => {
      const body = (await request.json()) as Partial<Operator>;
      calls.updated.push({ id, body });
      const stored = find();
      if (!stored) {
        return problemResponse(404, "not-found");
      }
      Object.assign(stored, body);
      return jsonResponse(stored);
    };
    routes[`PUT /api/v1/operators/${id}/license`] = () => {
      calls.uploads.push(id);
      const stored = find();
      if (!stored) {
        return problemResponse(404, "not-found");
      }
      stored.license_file_url = "local:00000000000000000000000000000000.pdf";
      return jsonResponse(stored);
    };
    routes[`GET /api/v1/operators/${id}/license`] = () => file(`license_${id}.pdf`);
  }
  return { routes, calls };
}

export function driver(id: string, name: string, changes: Partial<Driver> = {}): Driver {
  return {
    ...RECORD,
    id,
    region_id: "region-dj",
    fleet_type: "drt",
    operator_id: "operator-hanbit",
    name,
    phone: "010-****-0001",
    default_vehicle_id: null,
    is_active: true,
    registered_at: TS,
    ...changes,
  };
}

/** What the Drivers page sent: list and export queries and the write bodies. */
export interface DriverCalls {
  listQueries: URLSearchParams[];
  exportQueries: URLSearchParams[];
  created: unknown[];
  updated: { id: string; body: unknown }[];
}

/** Fake /drivers: list, export, create and edit (PATCH also activates and deactivates). */
export function fakeDrivers(drivers: Driver[] = []): {
  routes: Record<string, FetchHandler>;
  calls: DriverCalls;
} {
  const records = [...drivers];
  const calls: DriverCalls = { listQueries: [], exportQueries: [], created: [], updated: [] };
  const routes: Record<string, FetchHandler> = {
    "GET /api/v1/drivers": (request) => {
      calls.listQueries.push(new URL(request.url).searchParams);
      return jsonResponse(page(records));
    },
    "GET /api/v1/drivers/export": (request) => {
      calls.exportQueries.push(new URL(request.url).searchParams);
      return new Response(new Blob(["xlsx"]), {
        status: 200,
        headers: { "Content-Disposition": 'attachment; filename="drivers_DJ_20261010-0930.xlsx"' },
      });
    },
    "POST /api/v1/drivers": async (request) => {
      const body = (await request.json()) as Partial<Driver>;
      calls.created.push(body);
      const created = driver(`driver-new-${records.length}`, body.name ?? "", body);
      records.push(created);
      return jsonResponse(created, 201);
    },
  };
  for (const record of drivers) {
    routes[`PATCH /api/v1/drivers/${record.id}`] = async (request) => {
      const body = (await request.json()) as Partial<Driver>;
      calls.updated.push({ id: record.id, body });
      const stored = records.find((item) => item.id === record.id);
      if (!stored) {
        return problemResponse(404, "not-found");
      }
      Object.assign(stored, body);
      return jsonResponse(stored);
    };
  }
  return { routes, calls };
}
