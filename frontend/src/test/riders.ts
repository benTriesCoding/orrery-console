// Test helpers for the Passengers and Customer center pages: builders for passengers, calls and
// inquiries (invented test data, C-2) and fakes of their endpoints that record what the page
// asked for (fakePassengers: the Passengers page; fakeCalls: Calls; fakeInquiries: Inquiries).
import type { Call, CallCancelIn, CallIn, Inquiry, Passenger, PassengerIn } from "../api/types";
import { type FetchHandler, jsonResponse } from "./fetch";
import { page } from "./fleet";

const TS = "2026-10-05T00:00:00Z";
const RECORD = { created_at: TS, updated_at: TS, external_ref: null };

export function passenger(id: string, publicId: string, changes: Partial<Passenger> = {}) {
  return {
    ...RECORD,
    id,
    region_id: "region-dj",
    public_id: publicId,
    nickname: `Rider ${publicId.slice(-3)}`,
    signup_type: "app_phone",
    is_minor: false,
    email: "ri***@example.com",
    phone: "010-****-1001",
    signed_up_at: "2026-09-01T03:00:00Z",
    status: "active",
    ...changes,
  } satisfies Passenger;
}

export function call(id: string, changes: Partial<Call> = {}): Call {
  return {
    ...RECORD,
    id,
    region_id: "region-dj",
    fleet_type: "drt",
    passenger_id: "p1",
    booking_type: "on_demand",
    channel: "app",
    requested_at: "2026-10-10T00:05:00Z",
    reserved_for: null,
    pickup_stop_id: "stop-1",
    dropoff_stop_id: "stop-2",
    party_size: 1,
    status: "completed",
    vehicle_id: "v1",
    est_wait_s: 300,
    picked_up_at: null,
    dropped_off_at: null,
    cancel_reason: null,
    created_by_user_id: null,
    passenger_public_id: "DJ000101",
    passenger_nickname: "Rider 101",
    passenger_phone_last4: "1001",
    vehicle_name: "V1",
    vehicle_plate: "00바1001",
    ...changes,
  };
}

/** What the page sent: list query strings, export query strings and reveals. */
export interface PassengerCalls {
  listQueries: URLSearchParams[];
  exportQueries: URLSearchParams[];
  revealed: string[];
}

/**
 * Fake /passengers (list, export, calls of one passenger, reveal). Lists return every record
 * (the server's filtering is tested in the backend); a reveal answers the full contact.
 */
export function fakePassengers(
  passengers: Passenger[],
  calls: Call[] = [],
  inquiries: Inquiry[] = [],
) {
  const recorded: PassengerCalls = { listQueries: [], exportQueries: [], revealed: [] };
  const routes: Record<string, FetchHandler> = {
    "GET /api/v1/passengers": (request) => {
      recorded.listQueries.push(new URL(request.url).searchParams);
      return jsonResponse(page(passengers));
    },
    "GET /api/v1/passengers/export": (request) => {
      recorded.exportQueries.push(new URL(request.url).searchParams);
      return new Response("xlsx", {
        headers: {
          "Content-Disposition": 'attachment; filename="passengers_DJ_20261010-0930.xlsx"',
        },
      });
    },
  };
  for (const rider of passengers) {
    routes[`GET /api/v1/passengers/${rider.id}/calls`] = () =>
      jsonResponse(page(calls.filter((item) => item.passenger_id === rider.id)));
    routes[`GET /api/v1/passengers/${rider.id}/inquiries`] = () =>
      jsonResponse(page(inquiries.filter((item) => item.passenger_id === rider.id)));
    routes[`POST /api/v1/passengers/${rider.id}/reveal`] = () => {
      recorded.revealed.push(rider.id);
      return jsonResponse({ email: "rider.one@example.com", phone: "010-0000-1001" });
    };
  }
  return { routes, calls: recorded };
}

/** What the Calls page sent: list queries, estimates, registrations and cancellations. */
export interface CallCalls {
  listQueries: URLSearchParams[];
  estimates: CallIn[];
  created: CallIn[];
  cancelled: { id: string; body: CallCancelIn }[];
  passengers: PassengerIn[];
}

/**
 * Fake /calls (list, estimate, register, cancel) and the passenger search and registration
 * the Calls page uses. The estimate always finds V1 about 5 minutes away, with a pickup
 * window of 09:10-09:20 region time.
 */
export function fakeCalls(calls: Call[], passengers: Passenger[]) {
  const recorded: CallCalls = {
    listQueries: [],
    estimates: [],
    created: [],
    cancelled: [],
    passengers: [],
  };
  const records = [...calls];
  const routes: Record<string, FetchHandler> = {
    "GET /api/v1/calls": (request) => {
      recorded.listQueries.push(new URL(request.url).searchParams);
      return jsonResponse(page(records));
    },
    "GET /api/v1/passengers": () => jsonResponse(page(passengers)),
    "POST /api/v1/passengers": async (request) => {
      const body = (await request.json()) as PassengerIn;
      recorded.passengers.push(body);
      return jsonResponse(
        passenger("p-new", "DJ000301", { ...body, signup_type: "staff_registered" }),
        201,
      );
    },
    "POST /api/v1/calls/estimate": async (request) => {
      recorded.estimates.push((await request.json()) as CallIn);
      return jsonResponse({
        available: true,
        est_wait_s: 300,
        vehicle_id: "v1",
        vehicle_name: "V1",
        pickup_window_from: "2026-10-10T00:10:00Z",
        pickup_window_until: "2026-10-10T00:20:00Z",
      });
    },
    "POST /api/v1/calls": async (request) => {
      const body = (await request.json()) as CallIn;
      recorded.created.push(body);
      const created = call("c-new", { ...body, status: "requested" });
      records.unshift(created);
      return jsonResponse(created, 201);
    },
  };
  for (const item of calls) {
    routes[`POST /api/v1/calls/${item.id}/cancel`] = async (request) => {
      const body = (await request.json()) as CallCancelIn;
      recorded.cancelled.push({ id: item.id, body });
      return jsonResponse({ ...item, status: "cancelled_rider", cancel_reason: body.reason });
    };
  }
  return { routes, calls: recorded };
}

export function inquiry(id: string, changes: Partial<Inquiry> = {}): Inquiry {
  return {
    ...RECORD,
    id,
    region_id: "region-dj",
    passenger_id: "p1",
    type: "lost_item",
    title: "Lost umbrella",
    body: "I left my umbrella in V1.",
    status: "pending",
    answer: null,
    answered_by: null,
    answered_at: null,
    passenger_public_id: "DJ000101",
    passenger_nickname: "Rider 101",
    answered_by_name: null,
    ...changes,
  };
}

/** Fake /inquiries (list and answer); an answer is recorded and returned as answered. */
export function fakeInquiries(inquiries: Inquiry[]) {
  const recorded = { listQueries: [] as URLSearchParams[], answers: [] as unknown[] };
  const routes: Record<string, FetchHandler> = {
    "GET /api/v1/inquiries": (request) => {
      recorded.listQueries.push(new URL(request.url).searchParams);
      return jsonResponse(page(inquiries));
    },
  };
  for (const item of inquiries) {
    routes[`PUT /api/v1/inquiries/${item.id}/answer`] = async (request) => {
      const body = (await request.json()) as { answer: string };
      recorded.answers.push({ id: item.id, ...body });
      return jsonResponse({
        ...item,
        ...body,
        status: "answered",
        answered_by: "user-counselor",
        answered_at: "2026-10-10T01:00:00Z",
        answered_by_name: "Demo Counselor",
      });
    };
  }
  return { routes, calls: recorded };
}
