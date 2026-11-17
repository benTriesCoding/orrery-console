// Accounts > Admin accounts (FR-USER-01/02) in the whole app: the list with role, affiliation,
// regions and status, a status tab in the URL; registering an operator account with a
// temporary password; the browser's and the server's field errors; changing a role; and
// deactivating an account and resetting its password, which your own account does not offer.
//
// Speed: like the fleet page tests, these skip jsdom's slow visibility checks (D-095).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { AdminAccount } from "../../api/types";
import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { account, fakeAccounts } from "../../test/accounts";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { jsonResponse, problemResponse } from "../../test/fetch";
import { operator, page } from "../../test/fleet";

type User = ReturnType<typeof userEvent.setup>;

const ACCOUNTS = [
  account("user-admin", "demo.admin", {
    role: "admin",
    region_ids: [],
    display_name: "Demo Admin",
  }),
  account("a1", "kim.officer", { display_name: "Kim Officer", is_locked: true }),
  account("a2", "lee.operator", {
    role: "operator",
    display_name: "Lee Operator",
    affiliation_operator_id: "operator-hanbit",
    affiliation_operator_name: "Hanbit Transit",
    must_change_password: true,
    is_active: false,
  }),
];

function accountsBackend(accounts: AdminAccount[] = ACCOUNTS, extra = {}) {
  const fake = fakeAccounts(accounts);
  fakeBackend({
    user: USERS.admin,
    extra: {
      ...fake.routes,
      "GET /api/v1/operators": () =>
        jsonResponse(page([operator("operator-hanbit", "Hanbit Transit")])),
      ...extra,
    },
  });
  return fake.calls;
}

function setupUser(): User {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

function button(name: string | RegExp, container: HTMLElement = document.body): HTMLElement {
  return within(container).getByRole("button", { name, hidden: true });
}

async function rowWith(text: string): Promise<HTMLElement> {
  return (await screen.findByText(text, { selector: "td, td *" })).closest("tr") as HTMLElement;
}

async function fill(user: User, field: HTMLElement, text: string) {
  await user.clear(field);
  await user.click(field);
  await user.paste(text);
}

async function drawer(title: string): Promise<HTMLElement> {
  const heading = await screen.findByText(title, {
    selector: ".ant-drawer-title, .ant-drawer-title *",
  });
  return heading.closest(".ant-drawer-content") as HTMLElement;
}

/** Open a select in the drawer and pick an option by its text. */
async function choose(user: User, form: HTMLElement, label: string, option: string) {
  await user.click(within(form).getByLabelText(label));
  const options = await screen.findAllByText(option, { selector: ".ant-select-item-option *" });
  await user.click(options.at(-1) as HTMLElement);
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("AccountsPage", () => {
  it("lists accounts with role, affiliation, regions and status, and filters by status", async () => {
    const calls = accountsBackend();
    const user = setupUser();
    const { router } = renderAppAt("/accounts");

    const admin = await rowWith("demo.admin");
    for (const text of ["Administrator", "Demo Admin", "All regions", "Active", "Oct 5, 2026"]) {
      expect(within(admin).getByText(text)).toBeInTheDocument();
    }
    const officer = await rowWith("kim.officer");
    for (const text of ["Region official", "Daejeon Demo", "Locked"]) {
      expect(within(officer).getByText(text)).toBeInTheDocument();
    }
    const operatorRow = await rowWith("lee.operator");
    for (const text of ["Hanbit Transit", "Inactive", "Must change password"]) {
      expect(within(operatorRow).getByText(text)).toBeInTheDocument();
    }

    await user.click(screen.getByRole("tab", { name: "Inactive", hidden: true }));
    await waitFor(() => expect(router.state.location.search).toBe("?is_active=false"));
    expect(calls.listQueries.at(-1)?.get("is_active")).toBe("false");
  });

  it("registers an operator account with a temporary password", async () => {
    const calls = accountsBackend();
    const user = setupUser();
    renderAppAt("/accounts");
    await rowWith("demo.admin");

    await user.click(button(/Register/));
    const form = await drawer("Register account");
    await fill(user, within(form).getByLabelText("Username"), "park.staff");
    await fill(user, within(form).getByLabelText("Temporary password"), "temporary-pass-1");
    await fill(user, within(form).getByLabelText("Repeat the password"), "temporary-pass-1");
    await fill(user, within(form).getByLabelText("Name"), "Park Staff");
    await choose(user, form, "Role", "Operator");
    await choose(user, form, "Operator", "Hanbit Transit");
    await user.click(button("Save", form));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.created).toEqual([
      {
        username: "park.staff",
        password: "temporary-pass-1",
        display_name: "Park Staff",
        role: "operator",
        region_ids: ["region-dj"], // the region the admin works in
        affiliation_operator_id: "operator-hanbit",
        locale: "en",
      },
    ]);
  });

  it("checks the form in the browser and shows the server's field errors", async () => {
    const calls = accountsBackend(ACCOUNTS, {
      "POST /api/v1/accounts": () =>
        problemResponse(422, "validation", {
          errors: [{ field: "username", message: "taken", code: "username_taken" }],
        }),
    });
    const user = setupUser();
    renderAppAt("/accounts");
    await rowWith("demo.admin");

    await user.click(button(/Register/));
    const form = await drawer("Register account");
    await fill(user, within(form).getByLabelText("Username"), "Bad Name");
    await fill(user, within(form).getByLabelText("Temporary password"), "short");
    await fill(user, within(form).getByLabelText("Repeat the password"), "different");
    await user.click(button("Save", form));

    expect(
      await within(form).findByText("This value is not in the expected format."),
    ).toBeVisible();
    expect(within(form).getByText("Must have at least 10 characters.")).toBeInTheDocument();
    expect(within(form).getByText("The two passwords are not the same.")).toBeInTheDocument();
    expect(calls.created).toEqual([]);

    await fill(user, within(form).getByLabelText("Username"), "demo.admin");
    await fill(user, within(form).getByLabelText("Temporary password"), "temporary-pass-1");
    await fill(user, within(form).getByLabelText("Repeat the password"), "temporary-pass-1");
    await fill(user, within(form).getByLabelText("Name"), "Second Admin");
    await user.click(button("Save", form));

    expect(await within(form).findByText("This username is already taken.")).toBeInTheDocument();
  });

  it("makes a region officer an administrator, who then works in every region", async () => {
    const calls = accountsBackend();
    const user = setupUser();
    renderAppAt("/accounts");

    await user.click(await rowWith("kim.officer"));
    const form = await drawer("Account Kim Officer");
    expect(within(form).getByLabelText("Username")).toHaveValue("kim.officer");
    await choose(user, form, "Role", "Administrator");
    expect(within(form).getByLabelText("Regions")).toHaveValue("All regions");
    await user.click(button("Save", form));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.updated).toEqual([{ id: "a1", body: { role: "admin", region_ids: [] } }]);
  });

  it("deactivates an account after a confirmation and resets its password", async () => {
    const calls = accountsBackend();
    const user = setupUser();
    renderAppAt("/accounts");

    await user.click(await rowWith("kim.officer"));
    const details = await drawer("Account Kim Officer");
    await user.click(button("Deactivate", details));
    const question = await screen.findByText(/can no longer sign in/);
    await user.click(button("Deactivate", question.closest(".ant-modal") as HTMLElement));
    expect(await screen.findByText("Kim Officer: Inactive")).toBeInTheDocument();
    expect(calls.statuses).toEqual([{ id: "a1", active: false }]);
    expect(button("Activate", details)).toBeInTheDocument();

    await user.click(button("Reset password", details));
    const dialog = (await screen.findByText("Reset the password of Kim Officer")).closest(
      ".ant-modal",
    ) as HTMLElement;
    await fill(user, within(dialog).getByLabelText("Temporary password"), "new-temporary-2");
    await fill(user, within(dialog).getByLabelText("Repeat the password"), "new-temporary-2");
    await user.click(button("Reset password", dialog));

    expect(
      await screen.findByText("Password reset. Kim Officer must change it at the next sign-in."),
    ).toBeInTheDocument();
    expect(calls.resets).toEqual([{ id: "a1", body: { password: "new-temporary-2" } }]);
    expect(within(details).getByText("Must change password")).toBeInTheDocument();
  });

  it("does not offer role, status or password changes for your own account", async () => {
    accountsBackend();
    const user = setupUser();
    renderAppAt("/accounts");

    await user.click(await rowWith("demo.admin"));
    const own = await drawer("Account Demo Admin");

    expect(within(own).getByLabelText("Role")).toBeDisabled();
    expect(within(own).getByText(/You cannot change your own role/)).toBeInTheDocument();
    expect(within(own).queryByRole("button", { name: "Deactivate", hidden: true })).toBeNull();
    expect(within(own).queryByRole("button", { name: "Reset password", hidden: true })).toBeNull();
  });
});
