// Route guards (FR-SHELL-06): 403 for pages the role may not open, 404 for unknown addresses,
// and the placeholder of pages planned for a later release (every Milestone 1 page is built).
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../api/session";
import { applyLocale } from "../i18n";
import { renderAppAt } from "../test/app";
import { fakeBackend, USERS } from "../test/backend";

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
  document.title = "";
});

describe("routes", () => {
  it("shows 403 when the role lacks the page's permission, keeping the address", async () => {
    fakeBackend({ user: USERS.operator });
    const { router } = renderAppAt("/accounts");

    expect(await screen.findByText("No access")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Admin accounts" })).not.toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/accounts");
    expect(document.title).toBe("No access · Test Console");
  });

  it("shows 404 for an unknown address, with a way back home", async () => {
    fakeBackend();
    const { router } = renderAppAt("/no/such/page");

    expect(await screen.findByText("Page not found")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Back to home" }));

    expect(await screen.findByRole("heading", { name: "Live dashboard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
  });

  it("shows a page with its title and breadcrumbs", async () => {
    fakeBackend();
    renderAppAt("/admin/suspensions"); // since 11.6 every page is built (placeholder: own test)

    expect(await screen.findByRole("heading", { name: "Service suspensions" })).toBeInTheDocument();
    expect(screen.queryByText("Planned for a later release")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/");
  });

  it("translates the 403 page", async () => {
    fakeBackend({ user: USERS.counselor });
    renderAppAt("/statistics");
    await screen.findByText("No access");

    await userEvent.click(screen.getByText("한국어"));

    expect(await screen.findByText("접근 권한 없음")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "홈으로" })).toBeInTheDocument();
  });
});
