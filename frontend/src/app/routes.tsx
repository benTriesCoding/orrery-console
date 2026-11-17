// The app's routes: /login, and every Appendix A page inside the app shell. The shell needs a
// login (RequireAuth) and the user's regions (RegionProvider). Each page checks its own
// permission (403); any other address inside the shell is a 404.
import type { RouteObject } from "react-router";

import { RequireAuth } from "../auth/RequireAuth";
import { NotFoundPage } from "../pages/errors/StatusPages";
import { LoginPage } from "../pages/login/LoginPage";
import { RegionProvider } from "../region/RegionProvider";
import { AppLayout } from "./layout/AppLayout";
import { PAGES } from "./navigation";
import { PageRoute } from "./PageRoute";

export const appRoutes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  {
    element: (
      <RequireAuth>
        <RegionProvider>
          <AppLayout />
        </RegionProvider>
      </RequireAuth>
    ),
    children: [
      ...PAGES.map((page) => ({ path: page.path, element: <PageRoute page={page} /> })),
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];
