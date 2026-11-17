// Sidebar favorites (FR-SHELL-02) in the whole app: the star beside a page title, the
// sidebar's All / Favorites switch, opening a page from Favorites, pages the role may not
// open, and a refused save. Each test does one thing, so none comes near the 30 s test
// timeout on a slow machine (D-058).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { problemResponse } from "../../test/fetch";

const NO_FAVORITES = "No favorites yet. Use the star next to a page title to add the page here.";

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

/** The star beside the page title, by its label (much quicker than a role query on a big page). */
function star(label: "Add to favorites" | "Remove from favorites") {
  return screen.findByLabelText(label, { selector: "button" });
}

/** Switch the sidebar to All or Favorites (the switch in its footer). */
async function showInSidebar(view: "All" | "Favorites") {
  await userEvent.click(screen.getByText(view, { selector: ".ant-segmented-item-label *" }));
}

/** The page names listed under Favorites, in order. */
function favoriteNames() {
  return within(screen.getByRole("menu", { name: "Favorites" }))
    .getAllByRole("menuitem")
    .map((item) => item.textContent);
}

describe("sidebar favorites", () => {
  it("stars the page and lists it under Favorites", async () => {
    const backend = fakeBackend();
    renderAppAt("/fleet/vehicles");
    await screen.findByRole("heading", { name: "Vehicles" });

    await userEvent.click(await star("Add to favorites"));

    expect(await star("Remove from favorites")).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(backend.favorites).toEqual(["vehicles"]));
    await showInSidebar("Favorites");
    expect(favoriteNames()).toEqual(["Vehicles"]);
  });

  it("opens a page from Favorites", async () => {
    const backend = fakeBackend();
    backend.favorites.push("vehicles");
    const { router } = renderAppAt("/fleet/drivers");
    await screen.findByRole("heading", { name: "Drivers" });

    await showInSidebar("Favorites");
    await userEvent.click(screen.getByRole("menuitem", { name: /Vehicles/ }));

    expect(await screen.findByRole("heading", { name: "Vehicles" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/fleet/vehicles");
  });

  it("unstars the page, says Favorites is empty, and switches back to All", async () => {
    const backend = fakeBackend();
    backend.favorites.push("vehicles");
    renderAppAt("/fleet/vehicles");
    await screen.findByRole("heading", { name: "Vehicles" });
    await showInSidebar("Favorites");

    await userEvent.click(await star("Remove from favorites"));

    expect(await screen.findByText(NO_FAVORITES)).toBeInTheDocument();
    await waitFor(() => expect(backend.favorites).toEqual([]));
    await showInSidebar("All");
    expect(screen.getByRole("menu", { name: "All" })).toBeInTheDocument();
  });

  it("lists only pages the role may open, in the order they were starred", async () => {
    const backend = fakeBackend({ user: USERS.operator });
    backend.favorites.push("statistics", "adminAccounts", "noSuchPage", "vehicles");
    renderAppAt("/fleet/vehicles");
    await screen.findByRole("heading", { name: "Vehicles" });

    await showInSidebar("Favorites");

    expect(favoriteNames()).toEqual(["Statistics", "Vehicles"]);
  });

  it("puts the star back and says why when saving fails", async () => {
    fakeBackend({
      extra: { "PUT /api/v1/auth/me/favorites": () => problemResponse(403, "forbidden") },
    });
    renderAppAt("/fleet/vehicles");
    await screen.findByRole("heading", { name: "Vehicles" });

    await userEvent.click(await star("Add to favorites"));

    expect(await screen.findByText("You do not have permission to do this.")).toBeInTheDocument();
    expect(await star("Add to favorites")).toHaveAttribute("aria-pressed", "false");
  });
});
