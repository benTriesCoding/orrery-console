// 12.4 check (NFR-I18N-10): with every text 40 % longer than the English one (a build made
// with VITE_LONG_TEXTS=true, served on its own port), no key label of any Appendix A page
// is cut off: sidebar entries, page titles, breadcrumbs, column headers, buttons, tabs,
// form and filter labels.
import { expect, test } from "@playwright/test";

import { PAGES } from "../pages";
import { signIn } from "../support";
import { clippedLabels, waitUntilReady } from "./audit";

const port = process.env.E2E_LONG_TEXTS_PORT;
test.skip(!port, "needs the long-text build: run `npm run e2e:checks`");
test.use({ baseURL: `http://127.0.0.1:${port}` });

test("no key label is cut off when texts are 40 % longer", async ({ page }, info) => {
  await signIn(page, "admin");
  // The sidebar with every group open, so each entry is measured.
  for (const group of await page.locator(".ant-menu-submenu-title").all()) {
    await group.click();
  }
  const clipped: Record<string, string[]> = {};

  for (const { path, title } of PAGES) {
    await page.goto(path);
    await waitUntilReady(page, title);
    const found = await clippedLabels(page);
    if (found.length > 0) {
      clipped[title] = [...new Set(found.map((item) => `${item.kind}: ${item.text}`))];
    }
  }

  await info.attach("clipped-labels.json", {
    body: JSON.stringify(clipped, null, 2),
    contentType: "application/json",
  });
  expect(clipped, "labels cut off with 40 % longer texts").toEqual({});
});
