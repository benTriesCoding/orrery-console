// requirements 13.1 "login per role": each demo account signs in and sees exactly the modules its
// role may open (requirements 8.1); a page outside its role shows the 403 page (FR-SHELL-07).
import { expect, test } from "@playwright/test";

import { type Role, sidebar, signIn, USERS } from "./support";

const MODULES = [
  "Home",
  "Operations",
  "Fleet",
  "App content",
  "Map",
  "Customer center",
  "Accounts",
  "Passengers",
  "Statistics",
  "Administration",
] as const;

const HIDDEN: Record<Role, readonly string[]> = {
  admin: [],
  region: ["Accounts"],
  operator: ["App content", "Customer center", "Accounts", "Passengers"],
  counselor: ["App content", "Accounts", "Statistics", "Administration"],
};

for (const role of Object.keys(USERS) as Role[]) {
  test(`${role}: signs in and sees the modules of the role`, async ({ page }) => {
    await signIn(page, role);

    await expect(page.getByText(USERS[role].displayName)).toBeVisible();
    const menu = sidebar(page);
    for (const module of MODULES) {
      // A menu item's name starts with its icon's label ("dashboard Home").
      const item = menu.getByRole("menuitem", { name: new RegExp(`(^| )${module}$`) });
      if (HIDDEN[role].includes(module)) {
        await expect(item).toHaveCount(0);
      } else {
        await expect(item).toBeVisible();
      }
    }
  });
}

test("a page outside the role shows the 403 page", async ({ page }) => {
  await signIn(page, "counselor");

  await page.goto("/accounts");

  await expect(page.getByText("No access", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Back to home" })).toBeVisible();
});

test("a wrong password is refused with one general message", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill(USERS.admin.username);
  await page.getByLabel("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});
