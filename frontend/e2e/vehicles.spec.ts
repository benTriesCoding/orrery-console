// requirements 13.1 "vehicle create/edit" (FR-FLEET-01..04): an administrator registers a vehicle,
// finds it in the list, opens it and changes its seats.
import { expect, test } from "@playwright/test";

import { drawer, row, signIn, whenReady } from "./support";

test("a vehicle is registered and then edited", async ({ page }) => {
  await signIn(page, "admin");
  await page.goto("/fleet/vehicles");
  await expect(row(page, "DJ01")).toBeVisible();

  await (await whenReady(page.getByRole("button", { name: "Register" }))).click();
  const form = drawer(page, "Register vehicle");
  await form.getByLabel("Name").fill("DJ90");
  await form.getByLabel("Plate number").fill("00바9090");
  await form.getByLabel("Model", { exact: true }).fill("E2E Test Van");
  await form.getByLabel("Model year").fill("2025");
  await form.getByLabel("Seats").fill("12");
  await form.getByLabel("Fuel efficiency").fill("1.1");
  await form.getByRole("button", { name: "Save" }).click();

  await expect(page.getByText("Saved")).toBeVisible();
  const created = row(page, "DJ90");
  await expect(created).toContainText("00바9090");
  await expect(created).toContainText("E2E Test Van");
  await expect(created).toContainText("12");

  await created.click();
  const details = drawer(page, "Vehicle DJ90");
  await expect(details.getByLabel("Seats")).toHaveValue("12");
  await details.getByLabel("Seats").fill("10");
  await details.getByRole("button", { name: "Save" }).click();

  await expect(page.getByText("Saved").first()).toBeVisible();
  await expect(row(page, "DJ90").locator("td", { hasText: /^10$/ })).toBeVisible();
});
