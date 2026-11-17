// Wraps every page that needs a login. Without a session it sends the user to /login and
// remembers where they wanted to go, so the login page can bring them back afterwards.
// A user who must change their password (set by an administrator, D-135) sees only the
// password screen until they have; the address stays, so the page opens after the change.
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";

import { ErrorState } from "../components/states/ErrorState";
import { LoadingState } from "../components/states/LoadingState";
import { PasswordChangePage } from "../pages/login/PasswordChangePage";
import { useAuth } from "./authContext";

export interface LoginRedirectState {
  from?: string;
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { state, retry } = useAuth();
  const location = useLocation();

  switch (state.status) {
    case "checking":
      return <LoadingState fullPage />;
    case "error":
      return <ErrorState fullPage error={state.error} onRetry={retry} />;
    case "anonymous": {
      const redirect: LoginRedirectState = { from: location.pathname + location.search };
      return <Navigate to="/login" replace state={redirect} />;
    }
    case "authenticated":
      return state.user.must_change_password ? <PasswordChangePage /> : children;
  }
}
