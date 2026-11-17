// 12.4 keyboard check (NFR-USE-02 "forms are fully keyboard-operable"): a vehicle is
// registered with the keyboard only, and every control reached with Tab shows where the
// focus is.
import { expect, type Locator, type Page, test } from "@playwright/test";

import { drawer, row, signIn, whenReady } from "../support";

/** Press Tab until `target` has the focus (at most `limit` times); note unmarked stops. */
async function tabTo(page: Page, target: Locator, unmarked: string[], limit = 60) {
  await expect(target).toBeVisible();
  const trail: string[] = [];
  for (let presses = 0; presses < limit; presses += 1) {
    await page.keyboard.press("Tab");
    const focus = await page.evaluate(async () => {
      // Some controls mark the focus in their next render (Ant Design adds a class), then
      // fade the mark in: wait two frames, then for those transitions to end.
      await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
      await Promise.all(
        document
          .getAnimations()
          .filter((animation) => animation.effect?.getTiming().iterations !== Infinity)
          .map((animation) => animation.finished.catch(() => undefined)),
      );
      const element = document.activeElement as HTMLElement | null;
      const box = element?.getBoundingClientRect();
      // Invisible focus guards (Ant Design drawers keep the focus inside with them) are not
      // controls: Tab passes them on at once.
      if (!element || element === document.body || !box || box.width * box.height <= 1) {
        return null;
      }
      const look = (node: HTMLElement) => {
        const style = getComputedStyle(node);
        return (
          (style.outlineStyle !== "none" && parseFloat(style.outlineWidth) > 0) ||
          style.boxShadow !== "none"
        );
      };
      // Ant Design draws the focus on the control's box: an input's wrapper, a select's
      // selector, a segmented switch's item.
      const marked =
        look(element) ||
        [
          element.parentElement,
          element.parentElement?.parentElement,
          element.closest(".ant-select-selector"),
          element.closest(".ant-select")?.querySelector(".ant-select-selector"),
          element.closest(".ant-segmented-item"),
          element.closest(".ant-input-number"),
          element.closest(".ant-picker"),
        ]
          .filter((node): node is HTMLElement => node instanceof HTMLElement)
          .some(look);
      const name = element.getAttribute("aria-label") ?? element.innerText ?? element.id;
      return { marked, name: `${element.tagName.toLowerCase()} "${name.trim().slice(0, 40)}"` };
    });
    if (focus && !focus.marked) {
      unmarked.push(focus.name);
    }
    trail.push(focus?.name ?? "(page)");
    if (await target.evaluate((element) => element === document.activeElement)) {
      return;
    }
  }
  throw new Error(
    `Tab never reached ${target.toString()}; last stops: ${trail.slice(-8).join(", ")}`,
  );
}

test("a vehicle is registered with the keyboard only", async ({ page }) => {
  await signIn(page, "admin");
  await page.goto("/fleet/vehicles");
  await expect(row(page, "DJ01")).toBeVisible();
  const unmarked: string[] = [];

  const register = await whenReady(page.getByRole("button", { name: /Register/ }));
  await tabTo(page, register, unmarked, 120);
  await page.keyboard.press("Enter");
  const form = drawer(page, "Register vehicle");
  await expect(form.getByLabel("Name")).toBeVisible();

  // A new name and plate each run: the test database keeps vehicles from earlier runs.
  const number = String(Date.now()).slice(-4);
  const fields: Array<[string, string]> = [
    ["Name", `KB${number}`],
    ["Plate number", `00바${number}`],
    ["Model", "Keyboard Van"],
    ["Model year", "2024"],
    ["Seats", "9"],
  ];
  for (const [label, value] of fields) {
    const field = form.getByLabel(label, { exact: true });
    await tabTo(page, field, unmarked);
    await page.keyboard.type(value);
  }
  // A drop-down: open it with the arrow key, move down one option, choose it with Enter.
  const fuel = form.getByRole("combobox", { name: /^\*?\s*Fuel$/ }); // "* Fuel": required
  await tabTo(page, fuel, unmarked);
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await tabTo(page, form.getByLabel("Fuel efficiency"), unmarked);
  await page.keyboard.type("10.5");
  await tabTo(page, form.getByRole("button", { name: "Save" }), unmarked);
  await page.keyboard.press("Enter");

  await expect(page.getByText("Saved")).toBeVisible();
  await expect(row(page, `KB${number}`)).toContainText("Keyboard Van");
  expect(unmarked, "controls that took the focus without showing it").toEqual([]);
});
