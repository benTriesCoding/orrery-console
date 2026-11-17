import { describe, expect, it, vi } from "vitest";

import { ApiError } from "./problem";
import { createQueryClient, shouldRetry } from "./queryClient";
import { apiSession } from "./session";

describe("shouldRetry", () => {
  it("never retries a 4xx answer", () => {
    expect(shouldRetry(0, new ApiError(403, "forbidden", null))).toBe(false);
    expect(shouldRetry(0, new ApiError(404, "not-found", null))).toBe(false);
  });

  it("retries a network or server failure once", () => {
    expect(shouldRetry(0, ApiError.network(new Error("down")))).toBe(true);
    expect(shouldRetry(1, ApiError.network(new Error("down")))).toBe(false);
    expect(shouldRetry(0, new ApiError(500, "http", null))).toBe(true);
  });
});

describe("createQueryClient", () => {
  it("announces 'session ended' when a query is unauthenticated", async () => {
    const listener = vi.fn();
    const stop = apiSession.onUnauthenticated(listener);
    const client = createQueryClient();

    await client
      .fetchQuery({
        queryKey: ["test"],
        queryFn: () => Promise.reject(new ApiError(401, "unauthenticated", null)),
      })
      .catch(() => undefined);

    expect(listener).toHaveBeenCalledTimes(1);
    stop();
  });

  it("does not announce it for a failed login", async () => {
    const listener = vi.fn();
    const stop = apiSession.onUnauthenticated(listener);
    const client = createQueryClient();

    await client
      .getMutationCache()
      .build(client, {
        mutationFn: () => Promise.reject(new ApiError(401, "login-failed", null)),
      })
      .execute(undefined)
      .catch(() => undefined);

    expect(listener).not.toHaveBeenCalled();
    stop();
  });
});
