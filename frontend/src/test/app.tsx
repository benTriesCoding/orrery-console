// Test helper: render the whole app (config, session, routes) at a given URL, with an
// in-memory router so tests never share browser history.
import { createMemoryRouter, RouterProvider } from "react-router";

import { AppProviders } from "../App";
import { appRoutes } from "../app/routes";
import { renderWithQuery } from "./render";

export function renderAppAt(path = "/") {
  const router = createMemoryRouter(appRoutes, { initialEntries: [path] });
  const result = renderWithQuery(
    <AppProviders>
      <RouterProvider router={router} />
    </AppProviders>,
  );
  return { router, ...result };
}
