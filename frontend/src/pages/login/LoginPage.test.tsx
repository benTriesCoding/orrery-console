// The login page inside the whole app (config, session, routes), against a fake backend.
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend } from "../../test/backend";
import { problemResponse } from "../../test/fetch";

async function signIn(username = "demo.admin", password = "secret-password") {
  await userEvent.type(await screen.findByLabelText("Username"), username);
  await userEvent.type(screen.getByLabelText("Password"), password);
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("LoginPage", () => {
  it("asks for both fields before sending anything", async () => {
    fakeBackend({ loggedIn: false });
    renderAppAt("/login");

    await userEvent.click(await screen.findByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Enter your username.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
  });

  it("shows one generic message for a failed login and clears the password", async () => {
    fakeBackend({
      loggedIn: false,
      extra: { "POST /api/v1/auth/login": () => problemResponse(401, "login-failed") },
    });
    renderAppAt("/login");

    await signIn("demo.admin", "wrong-password");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid username or password, or the account is temporarily locked.",
    );
    expect(screen.getByLabelText("Password")).toHaveValue("");
  });

  it("sends a visitor without a session to the login page, then back to their page", async () => {
    fakeBackend({ loggedIn: false });
    const { router } = renderAppAt("/fleet/vehicles");

    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/login");

    await signIn();

    expect(await screen.findByRole("heading", { name: "Vehicles" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/fleet/vehicles");
  });

  it("goes straight to the app when a session already exists", async () => {
    fakeBackend();
    const { router } = renderAppAt("/login");

    expect(await screen.findByRole("heading", { name: "Live dashboard" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
  });

  it("can be switched to Korean before signing in", async () => {
    fakeBackend({ loggedIn: false });
    renderAppAt("/login");

    await userEvent.click(await screen.findByText("한국어"));

    expect(await screen.findByRole("heading", { name: "로그인" })).toBeInTheDocument();
    expect(screen.getByLabelText("아이디")).toBeInTheDocument();
  });
});
