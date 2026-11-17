// Who is logged in, shared with every component below <AuthProvider>.
import { createContext, useContext } from "react";

import type { AuthSession, Me } from "../api/types";

export type AuthState =
  | { status: "checking" } // asking GET /auth/me whether a session exists (page load)
  | { status: "anonymous"; reason: "expired" | "logged-out" | null }
  | { status: "authenticated"; user: Me }
  | { status: "error"; error: unknown }; // the backend could not be asked

export interface AuthContextValue {
  state: AuthState;
  /** POST /auth/login; throws an ApiError (kind "login-failed") on wrong credentials. */
  login: (username: string, password: string) => Promise<void>;
  /** POST /auth/logout; the session ends in the UI even if the server call fails. */
  logout: () => Promise<void>;
  /** Ask GET /auth/me again after an error. */
  retry: () => void;
  /** Take a fresh AuthSession (e.g. from PATCH /auth/me/preferences) as the new state. */
  acceptSession: (session: AuthSession) => void;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) {
    throw new Error("useAuth() must be used inside <AuthProvider>");
  }
  return value;
}

/** The logged-in user. Only usable where a session is guaranteed (inside the app shell). */
export function useCurrentUser(): Me {
  const { state } = useAuth();
  if (state.status !== "authenticated") {
    throw new Error("useCurrentUser() needs a logged-in user");
  }
  return state.user;
}
