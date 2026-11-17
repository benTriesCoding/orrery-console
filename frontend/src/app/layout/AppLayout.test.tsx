// The app shell: title and breadcrumbs, sidebar navigation, header switches and user menu.
// (The sidebar for each role is tested in app/checkpoint.test.tsx.)
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, REGION_DJ, REGION_TB } from "../../test/backend";

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
  document.title = "";
});

describe("AppLayout", () => {
  it("titles every page from the navigation table, with breadcrumbs", async () => {
    fakeBackend();
    renderAppAt("/fleet/vehicles");

    expect(await screen.findByRole("heading", { name: "Vehicles" })).toBeInTheDocument();
    expect(screen.getByRole("navigation")).toHaveTextContent("Fleet/Vehicles");
    expect(document.title).toBe("Vehicles · Test Console");
    const selected = document.querySelector(".ant-menu-item-selected");
    expect(selected).toHaveTextContent("Vehicles");
  });

  it("navigates from the sidebar", async () => {
    fakeBackend();
    const { router } = renderAppAt("/");
    await screen.findByRole("heading", { name: "Live dashboard" });

    await userEvent.click(screen.getByRole("menuitem", { name: /Fleet/ }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Drivers" }));

    expect(await screen.findByRole("heading", { name: "Drivers" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/fleet/drivers");
  });

  it("saves the language to the account and translates the shell", async () => {
    const backend = fakeBackend();
    renderAppAt("/fleet/vehicles");
    await screen.findByRole("heading", { name: "Vehicles" });

    await userEvent.click(screen.getByText("한국어"));

    expect(await screen.findByRole("heading", { name: "차량 관리" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /운수·차량/ })).toBeInTheDocument();
    await waitFor(() => expect(backend.preferences).toEqual([{ locale: "ko" }]));
  });

  it("switches region and saves it as the default", async () => {
    const backend = fakeBackend({ regions: [REGION_DJ, REGION_TB] });
    renderAppAt("/");
    await screen.findByRole("heading", { name: "Live dashboard" });
    expect(screen.getByText("Daejeon Demo")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("combobox", { name: "Region" }));
    await userEvent.click(await screen.findByTitle("Test Region B"));

    await waitFor(() => expect(backend.preferences).toEqual([{ default_region_id: "region-tb" }]));
    await waitFor(() =>
      expect(document.querySelector(".ant-select-selection-item")).toHaveTextContent(
        "Test Region B",
      ),
    );
  });

  it("logs out from the user menu", async () => {
    fakeBackend();
    const { router } = renderAppAt("/fleet/vehicles");
    await screen.findByRole("heading", { name: "Vehicles" });

    await userEvent.click(screen.getByRole("button", { name: /Demo Admin/ }));
    expect(await screen.findByText("Administrator")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("menuitem", { name: /Log out/ }));

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/login");
  });

  it("collapses and expands the sidebar", async () => {
    fakeBackend();
    renderAppAt("/");
    await screen.findByRole("heading", { name: "Live dashboard" });

    await userEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));

    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
  });
});
