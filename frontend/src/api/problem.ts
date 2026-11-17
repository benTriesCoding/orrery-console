// Every failed API call becomes an ApiError. The UI decides what to show from `kind`
// (translated in 3.4), never from the English text in the response (NFR-I18N-08).
//
// The backend answers errors with application/problem+json (RFC 9457, D-014):
// { type: "urn:orrery:problem:<slug>", title, status, detail, errors[], request_id }.
import type { components } from "./schema";

export type Problem = components["schemas"]["Problem"];
export type FieldError = components["schemas"]["FieldError"];

const PROBLEM_TYPE_PREFIX = "urn:orrery:problem:";

/** Problem types the backend sends on purpose (handoff: "Problem slugs"). */
export const PROBLEM_SLUGS = [
  "unauthenticated",
  "login-failed",
  "forbidden",
  "csrf-failed",
  "not-found",
  "validation",
  "region-required",
  "not-supported",
  "account-conflict",
  "password-change-required",
] as const;

export type ProblemSlug = (typeof PROBLEM_SLUGS)[number];

/**
 * - a ProblemSlug: the backend explained the error;
 * - "network": the backend could not be reached (no answer, or the dev proxy / a gateway
 *   answered 5xx without a problem body because the backend is down);
 * - "http": any other error (e.g. a plain 404 for an unknown URL, or an internal 500).
 */
export type ErrorKind = ProblemSlug | "network" | "http";

function isProblem(body: unknown): body is Problem {
  return (
    typeof body === "object" &&
    body !== null &&
    typeof (body as { status?: unknown }).status === "number" &&
    typeof (body as { title?: unknown }).title === "string"
  );
}

function slugOf(problem: Problem): ProblemSlug | null {
  const type = problem.type ?? "";
  if (!type.startsWith(PROBLEM_TYPE_PREFIX)) {
    return null;
  }
  const slug = type.slice(PROBLEM_TYPE_PREFIX.length);
  return (PROBLEM_SLUGS as readonly string[]).includes(slug) ? (slug as ProblemSlug) : null;
}

export class ApiError extends Error {
  /** HTTP status; 0 when no answer arrived at all. */
  readonly status: number;
  readonly kind: ErrorKind;
  /** The problem body, when the backend sent one. */
  readonly problem: Problem | null;

  constructor(status: number, kind: ErrorKind, problem: Problem | null, options?: ErrorOptions) {
    // English, for developers and logs only; the UI shows translated text chosen by `kind`.
    super(problem?.detail ?? problem?.title ?? `API request failed (${kind}, ${status})`, options);
    this.name = "ApiError";
    this.status = status;
    this.kind = kind;
    this.problem = problem;
  }

  /** Field-level validation errors (empty if there are none). */
  get fieldErrors(): FieldError[] {
    return this.problem?.errors ?? [];
  }

  /** The request ID to quote in a bug report, if the backend sent one. */
  get requestId(): string | null {
    return this.problem?.request_id ?? null;
  }

  static fromResponse(response: Response, body: unknown): ApiError {
    const problem = isProblem(body) ? body : null;
    const slug = problem ? slugOf(problem) : null;
    if (slug) {
      return new ApiError(response.status, slug, problem);
    }
    if (!problem && response.status >= 500) {
      return new ApiError(response.status, "network", null);
    }
    return new ApiError(response.status, "http", problem);
  }

  static network(cause: unknown): ApiError {
    return new ApiError(0, "network", null, { cause });
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}
