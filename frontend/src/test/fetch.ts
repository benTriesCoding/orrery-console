// Test helpers: replace window.fetch with a fake server, so tests never need the backend.
// vite.config.ts sets unstubGlobals, so the real fetch is put back after every test.
import { vi } from "vitest";

import type { AuthSession, Me } from "../api/types";

export type FetchHandler = (request: Request) => Response | Promise<Response>;

/** Replace fetch for this test; the returned mock records every Request it received. */
export function mockFetch(handler: FetchHandler) {
  const fetchMock = vi.fn(async (request: Request) => handler(request));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

/**
 * A fake backend: handlers keyed by "METHOD /path", e.g. "GET /api/v1/auth/me".
 * Any other request gets a 404 problem, like the real API.
 */
export function routeFetch(routes: Record<string, FetchHandler>) {
  return mockFetch((request) => {
    const handler = routes[`${request.method} ${new URL(request.url).pathname}`];
    return handler ? handler(request) : problemResponse(404, "not-found");
  });
}

/** The Request passed to the n-th fetch call (0-based). */
export function requestAt(fetchMock: ReturnType<typeof mockFetch>, index: number): Request {
  const call = fetchMock.mock.calls[index];
  if (!call) {
    throw new Error(`fetch was called ${fetchMock.mock.calls.length} times, not ${index + 1}`);
  }
  return call[0];
}

/**
 * The parts of a multipart/form-data request (file uploads), by field name. Parsed by hand:
 * under jsdom, Node 24's request.formData() fails (jsdom's File is not the one its fetch
 * checks for), and its fetch also sends a jsdom File empty. So tests may rely on the text
 * fields and on a file part being there, never on a file's content or name.
 */
export async function multipartFields(request: Request): Promise<Record<string, string>> {
  const boundary = /boundary=([^;]+)/.exec(request.headers.get("content-type") ?? "")?.[1];
  if (!boundary) {
    throw new Error("not a multipart/form-data request");
  }
  const fields: Record<string, string> = {};
  for (const part of (await request.text()).split(`--${boundary}`)) {
    const split = part.indexOf("\r\n\r\n");
    const name = /name="([^"]*)"/.exec(part.slice(0, Math.max(split, 0)))?.[1];
    if (split >= 0 && name !== undefined) {
      fields[name] = part.slice(split + 4).replace(/\r\n$/, "");
    }
  }
  return fields;
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** An error response shaped like the backend's (application/problem+json, D-014). */
export function problemResponse(
  status: number,
  slug: string | null,
  extra: Record<string, unknown> = {},
): Response {
  const body = {
    type: slug ? `urn:orrery:problem:${slug}` : "about:blank",
    title: "Test problem",
    status,
    request_id: "test-request-id",
    ...extra,
  };
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/problem+json" },
  });
}

/** A logged-in admin, shaped like GET /auth/me's "user". */
export const ME_ADMIN: Me = {
  id: "user-admin",
  username: "demo.admin",
  display_name: "Demo Admin",
  role: "admin",
  region_ids: [],
  default_region_id: "region-dj",
  affiliation_operator_id: null,
  locale: "en",
  permissions: ["dashboard.view", "fleet.view", "operations.view"],
  must_change_password: false,
};

export function authSession(user: Me = ME_ADMIN, csrfToken = "csrf-token-1"): AuthSession {
  return { user, csrf_token: csrfToken };
}

/** A minimal valid GET /meta/config body. */
export const META_CONFIG = {
  version: "0.1.0",
  brand: { name: "Test Console", logo_url: null, primary_color: "#0F766E" },
  locales: { supported: ["en", "ko"], default: "en" },
  map: { tile_url: "https://tiles.example.org/{z}/{x}/{y}.png", attribution: "Test tiles" },
  provider: {
    name: "mock",
    capabilities: {
      live_stream: true,
      trip_replay: true,
      kpis: true,
      write_operators: true,
      write_vehicles: true,
      write_drivers: true,
      write_stops: true,
      write_calls: true,
      write_schedules: true,
      write_operating_rules: true,
      write_service_areas: true,
      write_inquiries: true,
      publish_content: true,
      write_suspensions: true,
      route_paths: false,
    },
  },
};
