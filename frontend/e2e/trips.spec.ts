// requirements 13.1 "trip filter + export" (FR-OPS-10..14, FR-LIST-04): Trip history filtered by a
// vehicle and a period preset lists only that vehicle's trips, keeps the filter in the
// address bar, and exports the same list as an Excel file.
import { statSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { signIn } from "./support";

test("trips are filtered by vehicle and period, then exported", async ({ page }) => {
  await signIn(page, "admin");
  await page.goto("/operations/history");
  const rows = page.locator("tbody tr.ant-table-row");
  await expect(rows.first()).toBeVisible();

  const vehicleFilter = page.getByRole("combobox", { name: "Vehicle" });
  await page.locator(".ant-select", { has: vehicleFilter }).click();
  await page.locator(".ant-select-item-option[title='DJ01']").click();
  await page.getByLabel("Period").first().click();
  await page.getByText("1 week", { exact: true }).click();
  await page.getByRole("button", { name: "Search" }).click();

  await expect(page).toHaveURL(/vehicle_id=/);
  await expect(page).toHaveURL(/date_from=/);
  await expect(rows.first()).toBeVisible();
  const count = await rows.count();
  for (let index = 0; index < count; index += 1) {
    await expect(rows.nth(index).locator("td", { hasText: /^DJ01$/ })).toHaveCount(1);
  }

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: /Export to Excel/ }).click();
  const file = await download;

  expect(file.suggestedFilename()).toMatch(/^trips_DJ_\d{8}-\d{4}\.xlsx$/);
  expect(statSync(await file.path()).size).toBeGreaterThan(1_000);
});
