// The one way the frontend talks to the backend (C-5). Request and response types come
// from schema.d.ts, which is generated from the backend's OpenAPI document (R-3), so a
// wrong URL, a missing field or a misspelt parameter is a TypeScript error.
//
//     const config = await unwrap(api.GET("/api/v1/meta/config"));
//     await unwrap(api.PATCH("/api/v1/auth/me/preferences", { body: { locale: "ko" } }));
import createClient, { type Middleware } from "openapi-fetch";

import { ApiError } from "./problem";
import type { paths } from "./schema";
import { apiSession } from "./session";

export const CSRF_HEADER = "X-CSRF-Token";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]); // these never change data

/** Adds Accept-Language to every request and X-CSRF-Token to every write. */
export const sessionHeaders: Middleware = {
  onRequest({ request }) {
    const locale = apiSession.getLocale();
    if (locale) {
      request.headers.set("Accept-Language", locale);
    }
    const token = apiSession.getCsrfToken();
    if (token && !SAFE_METHODS.has(request.method)) {
      request.headers.set(CSRF_HEADER, token);
    }
    return request;
  },
};

export const api = createClient<paths>({
  // Same origin as the page: the dev server (and nginx in Docker) forwards /api (D-006).
  // The schema's paths already start with /api/v1.
  baseUrl: window.location.origin,
  // Looked up on every call (not captured once), so tests can replace window.fetch.
  fetch: (request: Request) => globalThis.fetch(request),
  credentials: "same-origin", // send the session cookie
});
api.use(sessionHeaders);

/** What every api.GET/POST/... call resolves to (openapi-fetch). */
export type ApiResult<T> = { data?: T; error?: unknown; response: Response };

/** Wait for an api.GET/POST/... call: its data on success, an ApiError otherwise. */
export async function unwrap<T>(call: Promise<ApiResult<T>>): Promise<T> {
  let result: ApiResult<T>;
  try {
    result = await call;
  } catch (cause) {
    throw ApiError.network(cause); // no answer at all (server down, offline)
  }
  if (!result.response.ok) {
    throw ApiError.fromResponse(result.response, result.error);
  }
  return result.data as T;
}
