import { beforeEach, describe, expect, it } from "vitest";

import { jsonResponse, META_CONFIG, mockFetch, problemResponse, requestAt } from "../test/fetch";
import { api, CSRF_HEADER, unwrap } from "./client";
import { ApiError } from "./problem";
import { apiSession } from "./session";

beforeEach(() => {
  apiSession.setCsrfToken(null);
  apiSession.setLocale(null);
});

describe("api client headers", () => {
  it("sends the CSRF token on writes only", async () => {
    apiSession.setCsrfToken("token-123");
    const fetchMock = mockFetch(() => jsonResponse({}));

    await api.GET("/api/v1/auth/me");
    await api.PATCH("/api/v1/auth/me/preferences", { body: { locale: "ko" } });

    expect(requestAt(fetchMock, 0).headers.get(CSRF_HEADER)).toBeNull();
    expect(requestAt(fetchMock, 1).method).toBe("PATCH");
    expect(requestAt(fetchMock, 1).headers.get(CSRF_HEADER)).toBe("token-123");
  });

  it("sends no CSRF header before login", async () => {
    const fetchMock = mockFetch(() => jsonResponse({}));

    await api.POST("/api/v1/auth/login", { body: { username: "u", password: "p" } });

    expect(requestAt(fetchMock, 0).headers.get(CSRF_HEADER)).toBeNull();
  });

  it("sends the UI language as Accept-Language", async () => {
    apiSession.setLocale("ko");
    const fetchMock = mockFetch(() => jsonResponse(META_CONFIG));

    await api.GET("/api/v1/meta/config");

    expect(requestAt(fetchMock, 0).headers.get("Accept-Language")).toBe("ko");
  });

  it("calls the same origin under /api/v1", async () => {
    const fetchMock = mockFetch(() => jsonResponse(META_CONFIG));

    await api.GET("/api/v1/meta/config");

    expect(new URL(requestAt(fetchMock, 0).url).pathname).toBe("/api/v1/meta/config");
    expect(new URL(requestAt(fetchMock, 0).url).origin).toBe(window.location.origin);
  });
});

describe("unwrap", () => {
  it("returns the data of a successful call", async () => {
    mockFetch(() => jsonResponse(META_CONFIG));

    const config = await unwrap(api.GET("/api/v1/meta/config"));

    expect(config.brand.name).toBe("Test Console");
  });

  it("returns undefined for 204 No Content", async () => {
    mockFetch(() => new Response(null, { status: 204 }));

    await expect(unwrap(api.POST("/api/v1/auth/logout"))).resolves.toBeUndefined();
  });

  it("turns a validation problem into an ApiError with field errors", async () => {
    mockFetch(() =>
      problemResponse(422, "validation", {
        errors: [{ field: "locale", message: "bad", code: "unsupported_locale" }],
      }),
    );

    const error = await unwrap(
      api.PATCH("/api/v1/auth/me/preferences", { body: { locale: "xx" } }),
    ).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    const apiError = error as ApiError;
    expect(apiError.status).toBe(422);
    expect(apiError.kind).toBe("validation");
    expect(apiError.fieldErrors).toEqual([
      { field: "locale", message: "bad", code: "unsupported_locale" },
    ]);
    expect(apiError.requestId).toBe("test-request-id");
  });

  it.each([
    [401, "unauthenticated"],
    [401, "login-failed"],
    [403, "forbidden"],
    [403, "csrf-failed"],
    [404, "not-found"],
    [422, "region-required"],
    [501, "not-supported"],
  ] as const)("maps %i %s to its kind", async (status, slug) => {
    mockFetch(() => problemResponse(status, slug));

    const error = (await unwrap(api.GET("/api/v1/auth/me")).catch((e: unknown) => e)) as ApiError;

    expect(error.kind).toBe(slug);
    expect(error.status).toBe(status);
  });

  it("reports an unknown problem type as 'http'", async () => {
    mockFetch(() => problemResponse(500, null));

    const error = (await unwrap(api.GET("/api/v1/auth/me")).catch((e: unknown) => e)) as ApiError;

    expect(error.kind).toBe("http");
    expect(error.status).toBe(500);
  });

  it("reports 'network' when fetch itself fails", async () => {
    mockFetch(() => {
      throw new TypeError("Failed to fetch");
    });

    const error = (await unwrap(api.GET("/api/v1/auth/me")).catch((e: unknown) => e)) as ApiError;

    expect(error.kind).toBe("network");
    expect(error.status).toBe(0);
  });

  it("reports 'network' when the proxy answers 5xx without a problem (backend down)", async () => {
    mockFetch(() => new Response("", { status: 500, headers: { "Content-Type": "text/plain" } }));

    const error = (await unwrap(api.GET("/api/v1/auth/me")).catch((e: unknown) => e)) as ApiError;

    expect(error.kind).toBe("network");
  });
});
