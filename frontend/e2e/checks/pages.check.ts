// 12.4 checks on every Appendix A page, as the administrator (who may open them all):
// - the page is ready within 2 s of opening it (NFR-PERF-02: title shown, nothing loading);
// - every text meets WCAG 2.1 AA contrast (NFR-USE-02); also the login page and a form.
import { expect, test } from "@playwright/test";

import { PAGES } from "../pages";
import { drawer, signIn, whenReady } from "../support";
import { byColourPair, contrastProblems, waitUntilReady } from "./audit";

const READY_BUDGET_MS = 2_000;

test("the login page meets the contrast minimum", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("button", { name: /Sign in/ })).toBeVisible();

  expect(byColourPair(await contrastProblems(page))).toEqual({});
});

test("every page is ready within 2 s and meets the contrast minimum", async ({ page }, info) => {
  await signIn(page, "admin");
  const report: string[] = [];
  const slow: string[] = [];
  const contrast: Record<string, Record<string, string[]>> = {};

  for (const { path, title } of PAGES) {
    const started = Date.now();
    await page.goto(path);
    await waitUntilReady(page, title);
    const elapsed = Date.now() - started;
    report.push(`${String(elapsed).padStart(5)} ms  ${title}`);
    if (elapsed > READY_BUDGET_MS) {
      slow.push(`${title} (${elapsed} ms)`);
    }
    const problems = byColourPair(await contrastProblems(page));
    if (Object.keys(problems).length > 0) {
      contrast[title] = problems;
    }
  }

  console.log(`Time until each page was ready:\n${report.join("\n")}`);
  await info.attach("page-times.txt", { body: report.join("\n"), contentType: "text/plain" });
  expect(slow, "pages slower than 2 s").toEqual([]);
  expect(contrast, "texts below the WCAG AA contrast minimum").toEqual({});
});

test("an open form meets the contrast minimum", async ({ page }) => {
  await signIn(page, "admin");
  await page.goto("/fleet/vehicles");
  await (await whenReady(page.getByRole("button", { name: /Register/ }))).click();
  await expect(drawer(page, "Register vehicle").getByLabel("Name")).toBeVisible();

  expect(byColourPair(await contrastProblems(page))).toEqual({});
});
