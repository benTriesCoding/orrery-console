// The app: configuration first (brand, languages), then the login session, then the routes.
import { type ReactNode, useState } from "react";
import { createBrowserRouter, RouterProvider } from "react-router";

import { ConfigGate } from "./app/ConfigGate";
import { appRoutes } from "./app/routes";
import { AuthProvider } from "./auth/AuthProvider";

/** Everything the routes need around them. Tests use it with an in-memory router. */
export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <ConfigGate>
      <AuthProvider>{children}</AuthProvider>
    </ConfigGate>
  );
}

export function App() {
  const [router] = useState(() => createBrowserRouter(appRoutes));
  return (
    <AppProviders>
      <RouterProvider router={router} />
    </AppProviders>
  );
}
