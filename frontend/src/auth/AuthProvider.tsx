// The login session in the browser (FR-AUTH-01/03, D-031, D-035):
// - on page load it asks GET /auth/me; a 200 restores the session (the HttpOnly cookie is
//   invisible to JavaScript, so this is the only way to know), a 401 means "not logged in";
// - the CSRF token from login or /auth/me is kept in memory only (api/session.ts) and the
//   API client sends it as X-CSRF-Token on every POST/PUT/PATCH/DELETE;
// - the user's saved language is applied as soon as the user is known;
// - any later "unauthenticated" answer (expired or ended session) returns to the login
//   page with a short explanation;
// - logout ends the session on the server, forgets the token and drops cached user data.
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { api, unwrap } from "../api/client";
import { isApiError } from "../api/problem";
import { queryKeys } from "../api/queries";
import { apiSession } from "../api/session";
import type { AuthSession } from "../api/types";
import { applyLocale } from "../i18n";
import { AuthContext, type AuthContextValue, type AuthState } from "./authContext";

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [state, setState] = useState<AuthState>({ status: "checking" });
  const status = useRef(state.status);

  useEffect(() => {
    status.current = state.status;
  }, [state.status]);

  const acceptSession = useCallback((session: AuthSession) => {
    apiSession.setCsrfToken(session.csrf_token);
    applyLocale(session.user.locale);
    setState({ status: "authenticated", user: session.user });
  }, []);

  const endSession = useCallback(
    (reason: "expired" | "logged-out") => {
      apiSession.setCsrfToken(null);
      // Drop everything fetched for this user; keep the public /meta/config.
      queryClient.removeQueries({
        predicate: (query) => query.queryKey[0] !== queryKeys.metaConfig[0],
      });
      setState({ status: "anonymous", reason });
    },
    [queryClient],
  );

  const restoreSession = useCallback(
    () =>
      unwrap(api.GET("/api/v1/auth/me")).then(acceptSession, (error: unknown) => {
        if (isApiError(error) && error.kind === "unauthenticated") {
          setState({ status: "anonymous", reason: null });
        } else {
          setState({ status: "error", error });
        }
      }),
    [acceptSession],
  );

  useEffect(() => {
    void restoreSession();
  }, [restoreSession]);

  useEffect(
    () =>
      apiSession.onUnauthenticated(() => {
        if (status.current === "authenticated") {
          endSession("expired");
        }
      }),
    [endSession],
  );

  const login = useCallback(
    async (username: string, password: string) => {
      acceptSession(await unwrap(api.POST("/api/v1/auth/login", { body: { username, password } })));
    },
    [acceptSession],
  );

  const logout = useCallback(async () => {
    try {
      await unwrap(api.POST("/api/v1/auth/logout"));
    } catch {
      // The session may already be gone on the server; the UI logs out regardless.
    }
    endSession("logged-out");
  }, [endSession]);

  const retry = useCallback(() => {
    setState({ status: "checking" });
    void restoreSession();
  }, [restoreSession]);

  const value = useMemo<AuthContextValue>(
    () => ({ state, login, logout, retry, acceptSession }),
    [state, login, logout, retry, acceptSession],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
