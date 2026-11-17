// Shared steps for the end-to-end tests. Demo passwords come from the repository's .env,
// the same file the backend reads when it seeds the demo accounts (FR-AUTH-06).
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { expect, type Locator, type Page } from "@playwright/test";

export type Role = "admin" | "region" | "operator" | "counselor";

export const USERS: Record<Role, { username: string; displayName: string }> = {
  admin: { username: "demo.admin", displayName: "Demo Admin" },
  region: { username: "demo.region", displayName: "Demo Region Officer" },
  operator: { username: "demo.operator", displayName: "Demo Operator Staff" },
  counselor: { username: "demo.counselor", displayName: "Demo Counselor" },
};

function readEnv(): Record<string, string> {
  const file = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..", ".env");
  const values: Record<string, string> = {};
  for (const line of readFileSync(file, "utf-8").split(/\r?\n/)) {
    const match = /^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/.exec(line);
    if (match?.[1] && match[2] !== undefined) {
      values[match[1]] = match[2].replace(/^["']|["']$/g, "");
    }
  }
  return values;
}

const env = readEnv();

export function password(role: Role): string {
  const key = `DEMO_PASSWORD_${role.toUpperCase()}`;
  const value = process.env[key] ?? env[key];
  if (!value) {
    throw new Error(`${key} is not set in .env`);
  }
  return value;
}

/** Sign in on the login page and wait for the live dashboard. */
export async function signIn(page: Page, role: Role): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Username").fill(USERS[role].username);
  await page.getByLabel("Password").fill(password(role));
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("/");
  await expect(page.getByRole("heading", { name: "Live dashboard" })).toBeVisible();
}

/** The sidebar's menu of every module the user may open. */
export function sidebar(page: Page): Locator {
  return page.getByRole("menu", { name: "All" });
}

/** The open drawer whose title is `title`. */
export function drawer(page: Page, title: string): Locator {
  return page.locator(".ant-drawer-content", {
    has: page.locator(".ant-drawer-title", { hasText: title }),
  });
}

/**
 * Wait until a button can be used. Register stays loading until the operator list has
 * arrived (D-130), and Ant Design ignores a click or Enter on a loading button, so a test
 * that is quicker than that request would see nothing open (D-185).
 */
export async function whenReady(button: Locator): Promise<Locator> {
  await expect(button).toBeEnabled();
  await expect(button).not.toHaveClass(/ant-btn-loading/);
  return button;
}

/** The table row that contains `text` in one of its cells. */
export function row(page: Page, text: string): Locator {
  return page.locator("tbody tr", {
    has: page.locator("td", { hasText: new RegExp(`^${text}$`) }),
  });
}
