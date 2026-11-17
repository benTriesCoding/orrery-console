// Changing your own password (FR-USER-02, D-135) in the whole app. The Phase 9 checkpoint: a
// new account must change its password at first sign-in and then sees only what its role
// allows. Also: the browser's checks, signing out instead, and the user menu's dialog.
//
// Speed: like the page tests, these skip jsdom's slow visibility checks (D-095).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../api/session";
import { applyLocale } from "../i18n";
import { renderAppAt } from "../test/app";
import { CURRENT_PASSWORD, fakeBackend, USERS } from "../test/backend";

type User = ReturnType<typeof userEvent.setup>;

const NEW_PASSWORD = "my-own-password-2";

function setupUser(): User {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

async function fill(user: User, field: HTMLElement, text: string) {
  await user.clear(field);
  await user.click(field);
  await user.paste(text);
}

async function fillPasswords(user: User, current: string, next: string, again = next) {
  await fill(user, screen.getByLabelText("Current password"), current);
  await fill(user, screen.getByLabelText("New password"), next);
  await fill(user, screen.getByLabelText("Repeat the new password"), again);
}

async function signIn(user: User, username: string) {
  await fill(user, await screen.findByLabelText("Username"), username);
  await fill(user, screen.getByLabelText("Password"), CURRENT_PASSWORD);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("changing your own password", () => {
  it("makes a new account choose its password first, then shows what its role allows", async () => {
    const backend = fakeBackend({
      user: { ...USERS.counselor, must_change_password: true },
      loggedIn: false,
    });
    const user = setupUser();
    renderAppAt("/passengers");

    await signIn(user, USERS.counselor.username);
    expect(await screen.findByText("Choose your own password")).toBeInTheDocument();
    expect(screen.queryByRole("menu")).toBeNull(); // no sidebar, no pages yet

    await fillPasswords(user, "not-my-password", NEW_PASSWORD);
    await user.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByText("The current password is not correct.")).toBeInTheDocument();
    expect(screen.getByLabelText("Current password")).toHaveValue("");

    await fill(user, screen.getByLabelText("Current password"), CURRENT_PASSWORD);
    await user.click(screen.getByRole("button", { name: "Change password" }));

    expect(await screen.findByRole("heading", { name: "Passengers" })).toBeInTheDocument();
    const menu = screen.getByRole("menu");
    expect(within(menu).getByText("Customer center")).toBeInTheDocument();
    expect(within(menu).queryByText("Accounts")).toBeNull();
    expect(within(menu).queryByText("Statistics")).toBeNull();
    expect(backend.passwordChanges.at(-1)).toEqual({
      current_password: CURRENT_PASSWORD,
      new_password: NEW_PASSWORD,
    });
  });

  it("checks the new password in the browser before asking the server", async () => {
    const backend = fakeBackend({ user: { ...USERS.region, must_change_password: true } });
    const user = setupUser();
    renderAppAt("/");

    await screen.findByText("Choose your own password");
    await fillPasswords(user, CURRENT_PASSWORD, "too-short", "different");
    await user.click(screen.getByRole("button", { name: "Change password" }));

    expect(await screen.findByText("Must have at least 10 characters.")).toBeInTheDocument();
    expect(screen.getByText("The two passwords are not the same.")).toBeInTheDocument();
    expect(backend.passwordChanges).toEqual([]);
  });

  it("lets the user sign out instead", async () => {
    fakeBackend({ user: { ...USERS.region, must_change_password: true } });
    const user = setupUser();
    renderAppAt("/");

    await screen.findByText("Choose your own password");
    await user.click(screen.getByRole("button", { name: "Log out" }));

    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("changes the password from the user menu", async () => {
    const backend = fakeBackend({ user: USERS.admin });
    const user = setupUser();
    renderAppAt("/");
    await screen.findByRole("heading", { name: "Live dashboard" });

    await user.click(screen.getByRole("button", { name: /Demo Admin/ }));
    await user.click(await screen.findByText("Change password"));
    const dialog = (await screen.findByText("Current password")).closest(
      ".ant-modal",
    ) as HTMLElement;
    await fillPasswords(user, CURRENT_PASSWORD, NEW_PASSWORD);
    await user.click(within(dialog).getByRole("button", { name: "Change password" }));

    expect(
      await screen.findByText("Password changed. Your other sessions have been signed out."),
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByLabelText("Current password")).toBeNull());
    expect(backend.passwordChanges).toEqual([
      { current_password: CURRENT_PASSWORD, new_password: NEW_PASSWORD },
    ]);
  });
});
