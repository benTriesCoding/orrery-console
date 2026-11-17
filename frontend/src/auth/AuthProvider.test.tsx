import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { CSRF_HEADER } from "../api/client";
import { apiSession } from "../api/session";
import { applyLocale } from "../i18n";
import { authSession, jsonResponse, ME_ADMIN, problemResponse, routeFetch } from "../test/fetch";
import { renderWithQuery } from "../test/render";
import { useAuth } from "./authContext";
import { AuthProvider } from "./AuthProvider";

/** Shows the auth state as text and offers the actions as buttons. */
function Probe() {
  const { state, login, logout, retry } = useAuth();
  const reason = state.status === "anonymous" && state.reason ? `:${state.reason}` : "";
  return (
    <div>
      <span data-testid="status">{`${state.status}${reason}`}</span>
      {state.status === "authenticated" && <span>{state.user.display_name}</span>}
      <button onClick={() => void login("demo.admin", "secret-password")}>login</button>
      <button onClick={() => void logout()}>logout</button>
      <button onClick={retry}>retry</button>
    </div>
  );
}

function renderProbe() {
  renderWithQuery(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
  );
}

const status = () => screen.getByTestId("status");

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("AuthProvider", () => {
  it("is anonymous when there is no session", async () => {
    routeFetch({ "GET /api/v1/auth/me": () => problemResponse(401, "unauthenticated") });

    renderProbe();

    expect(status()).toHaveTextContent("checking");
    expect(await screen.findByText("anonymous")).toBeInTheDocument();
  });

  it("restores the session after a page reload, with the user's language", async () => {
    routeFetch({
      "GET /api/v1/auth/me": () => jsonResponse(authSession({ ...ME_ADMIN, locale: "ko" })),
    });

    renderProbe();

    expect(await screen.findByText("Demo Admin")).toBeInTheDocument();
    expect(apiSession.getCsrfToken()).toBe("csrf-token-1");
    expect(document.documentElement.lang).toBe("ko");
  });

  it("logs in, sends the CSRF token on logout, then forgets it", async () => {
    let logoutCsrf: string | null = null;
    routeFetch({
      "GET /api/v1/auth/me": () => problemResponse(401, "unauthenticated"),
      "POST /api/v1/auth/login": () => jsonResponse(authSession()),
      "POST /api/v1/auth/logout": (request) => {
        logoutCsrf = request.headers.get(CSRF_HEADER);
        return new Response(null, { status: 204 });
      },
    });
    renderProbe();
    await screen.findByText("anonymous");

    await userEvent.click(screen.getByRole("button", { name: "login" }));
    expect(await screen.findByText("Demo Admin")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "logout" }));
    expect(await screen.findByText("anonymous:logged-out")).toBeInTheDocument();
    expect(logoutCsrf).toBe("csrf-token-1");
    expect(apiSession.getCsrfToken()).toBeNull();
  });

  it("returns to the login state when a later request is unauthenticated", async () => {
    routeFetch({ "GET /api/v1/auth/me": () => jsonResponse(authSession()) });
    renderProbe();
    await screen.findByText("Demo Admin");

    act(() => apiSession.notifyUnauthenticated());

    expect(await screen.findByText("anonymous:expired")).toBeInTheDocument();
    expect(apiSession.getCsrfToken()).toBeNull();
  });

  it("shows an error when the backend cannot be asked, and can retry", async () => {
    let backendUp = false;
    routeFetch({
      "GET /api/v1/auth/me": () =>
        backendUp ? jsonResponse(authSession()) : new Response("", { status: 500 }),
    });
    renderProbe();
    expect(await screen.findByText("error")).toBeInTheDocument();

    backendUp = true;
    await userEvent.click(screen.getByRole("button", { name: "retry" }));

    expect(await screen.findByText("Demo Admin")).toBeInTheDocument();
  });
});
