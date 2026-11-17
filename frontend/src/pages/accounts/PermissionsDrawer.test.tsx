// The permission editor (FR-USER-03) in the whole app: the Permissions column with its Custom
// mark, the grid with the role's defaults, ticking and resetting rows, saving only the rows
// that differ, asking before unsaved changes are dropped, and your own account read-only.
//
// Speed: the grid has about 60 checkboxes and the whole app is on screen, so finding elements
// by role (which works out every element's accessible name and visibility in jsdom) took up
// to a minute per test on a busy machine. These tests find elements by their label or text
// instead, and skip jsdom's visibility checks (D-095, D-185).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { account, fakeAccounts } from "../../test/accounts";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";

type User = ReturnType<typeof userEvent.setup>;

const ACCOUNTS = [
  account("user-admin", "demo.admin", {
    role: "admin",
    region_ids: [],
    display_name: "Demo Admin",
  }),
  account("a1", "kim.officer", { display_name: "Kim Officer" }),
  account("a2", "choi.counselor", {
    role: "counselor",
    display_name: "Choi Counselor",
    custom_permissions: true,
  }),
];

function permissionsBackend() {
  const fake = fakeAccounts(ACCOUNTS, { a2: { statistics: ["view"] } });
  fakeBackend({ user: USERS.admin, extra: fake.routes });
  return fake.calls;
}

function setupUser(): User {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

/** A button by its text, or by its aria-label when it has one. */
function button(name: string, container: HTMLElement = document.body): HTMLElement {
  const labelled = within(container).queryByLabelText(name, { selector: "button" });
  if (labelled) {
    return labelled;
  }
  return within(container)
    .getByText(name, { selector: "button, button *" })
    .closest("button") as HTMLElement;
}

/** A permission checkbox, e.g. "Fleet: View" (its aria-label). */
function box(container: HTMLElement, name: string): HTMLInputElement {
  return within(container).getByLabelText(name, { selector: "input" }) as HTMLInputElement;
}

/** Open an account's permission editor from the list; returns the drawer. */
async function openPermissions(user: User, name: string): Promise<HTMLElement> {
  await user.click(
    await screen.findByLabelText(
      `Permissions of ${name}`,
      { selector: "button" },
      { timeout: 10_000 },
    ),
  );
  const heading = await screen.findByText(`Permissions of ${name}`, {
    selector: ".ant-drawer-title, .ant-drawer-title *",
  });
  const drawer = heading.closest(".ant-drawer-content") as HTMLElement;
  await within(drawer).findByLabelText("Fleet: View", { selector: "input" });
  return drawer;
}

function rowOf(drawer: HTMLElement, module: string): HTMLElement {
  return within(drawer).getByText(module, { selector: "td" }).closest("tr") as HTMLElement;
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("PermissionsDrawer", () => {
  it("shows the Custom mark in the list and the grid with the role's defaults", async () => {
    permissionsBackend();
    const user = setupUser();
    renderAppAt("/accounts");

    const counselorRow = (await screen.findByText("choi.counselor", { selector: "td" })).closest(
      "tr",
    ) as HTMLElement;
    expect(within(counselorRow).getByText("Custom")).toBeInTheDocument();
    expect(within(counselorRow).getByText("Edit permissions")).toBeInTheDocument();

    const drawer = await openPermissions(user, "Choi Counselor");
    expect(within(drawer).getByText(/Role: Counselor\./)).toBeInTheDocument();
    expect(box(drawer, "Statistics: View")).toBeChecked();
    expect(within(rowOf(drawer, "Statistics")).getByText("Custom")).toBeInTheDocument();
    expect(box(drawer, "Fleet: View")).toBeChecked();
    expect(box(drawer, "Fleet: Edit")).not.toBeChecked();
    expect(within(rowOf(drawer, "Fleet")).getByText("Role default")).toBeInTheDocument();
    // Statistics has no create; personal data only reveal.
    expect(within(drawer).queryByLabelText("Statistics: Create")).toBeNull();
    expect(box(drawer, "Personal data (full phone and email): Reveal")).not.toBeChecked();
    expect(screen.queryByText("Account Choi Counselor")).toBeNull(); // not the account drawer
  });

  it("saves only the rows that differ from the role's defaults", async () => {
    const calls = permissionsBackend();
    const user = setupUser();
    renderAppAt("/accounts");

    const drawer = await openPermissions(user, "Kim Officer");
    expect(button("Save", drawer)).toBeDisabled();
    await user.click(box(drawer, "Fleet: Edit"));
    expect(within(rowOf(drawer, "Fleet")).getByText("Custom")).toBeInTheDocument();
    await user.click(box(drawer, "Passengers: View")); // unticks the row
    await user.click(box(drawer, "Personal data (full phone and email): Reveal"));
    await user.click(button("Save", drawer));

    expect(await screen.findByText("Permissions of Kim Officer saved")).toBeInTheDocument();
    expect(calls.permissions).toEqual([
      {
        id: "a1",
        body: {
          modules: [
            { module: "fleet", actions: ["view", "edit", "export"] },
            { module: "passengers", actions: [] },
            { module: "pii", actions: ["reveal"] },
          ],
        },
      },
    ]);
    const officerRow = (await screen.findByText("kim.officer", { selector: "td" })).closest(
      "tr",
    ) as HTMLElement;
    await waitFor(() => expect(within(officerRow).getByText("Custom")).toBeInTheDocument());
  });

  it("puts rows back to the role's defaults, one by one or all at once", async () => {
    const calls = permissionsBackend();
    const user = setupUser();
    renderAppAt("/accounts");

    const drawer = await openPermissions(user, "Choi Counselor");
    await user.click(box(drawer, "Fleet: Export"));
    expect(box(drawer, "Fleet: View")).toBeChecked();
    await user.click(button("Use the role default for Fleet", drawer));
    expect(box(drawer, "Fleet: Export")).not.toBeChecked();

    await user.click(button("Reset all to role defaults", drawer));
    expect(box(drawer, "Statistics: View")).not.toBeChecked();
    expect(button("Reset all to role defaults", drawer)).toBeDisabled();
    await user.click(button("Save", drawer));

    expect(await screen.findByText("Permissions of Choi Counselor saved")).toBeInTheDocument();
    expect(calls.permissions).toEqual([{ id: "a2", body: { modules: [] } }]);
  });

  it("asks before dropping unsaved changes", async () => {
    const calls = permissionsBackend();
    const user = setupUser();
    renderAppAt("/accounts");

    const drawer = await openPermissions(user, "Kim Officer");
    await user.click(box(drawer, "Map: Edit"));
    await user.click(button("Cancel", drawer));
    const question = await screen.findByText("The changes in this form have not been saved.");
    await user.click(button("Discard", question.closest(".ant-modal") as HTMLElement));

    await waitFor(() => expect(screen.queryByText("Permissions of Kim Officer")).toBeNull());
    expect(calls.permissions).toEqual([]);
  });

  it("shows your own permissions read-only", async () => {
    permissionsBackend();
    const user = setupUser();
    renderAppAt("/accounts");

    const ownRow = (await screen.findByText("demo.admin", { selector: "td" })).closest(
      "tr",
    ) as HTMLElement;
    expect(within(ownRow).getByText("View permissions")).toBeInTheDocument();
    const drawer = await openPermissions(user, "Demo Admin");

    expect(within(drawer).getByText("You cannot change your own permissions.")).toBeInTheDocument();
    expect(box(drawer, "Accounts: Edit")).toBeChecked();
    expect(box(drawer, "Accounts: Edit")).toBeDisabled();
    expect(within(drawer).queryByText("Save", { selector: "button, button *" })).toBeNull();
  });
});
