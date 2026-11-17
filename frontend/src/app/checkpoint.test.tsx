// The Phase 3 checkpoint as tests: each demo user logs in and sees the sidebar their role
// allows (requirements 8.1), and switching to Korean leaves no English interface text on screen.
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../api/session";
import { applyLocale } from "../i18n";
import { resources } from "../i18n/resources";
import { renderAppAt } from "../test/app";
import { fakeBackend, USERS } from "../test/backend";

const SIDEBAR_BY_ROLE: Record<keyof typeof USERS, string[]> = {
  admin: [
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
  ],
  region: [
    "Home",
    "Operations",
    "Fleet",
    "App content",
    "Map",
    "Customer center",
    "Passengers",
    "Statistics",
    "Administration",
  ],
  operator: ["Home", "Operations", "Fleet", "Map", "Statistics", "Administration"],
  counselor: ["Home", "Operations", "Fleet", "Map", "Customer center", "Passengers"],
};

/** Every English interface text that has a different Korean translation. */
function englishOnlyTexts(): Set<string> {
  const texts = new Set<string>();
  const walk = (en: unknown, ko: unknown) => {
    if (typeof en === "string") {
      if (en !== ko) {
        texts.add(en);
      }
    } else if (en && typeof en === "object") {
      for (const [key, value] of Object.entries(en)) {
        walk(value, (ko as Record<string, unknown> | undefined)?.[key]);
      }
    }
  };
  walk(resources.en, resources.ko);
  return texts;
}

// Closed popups (e.g. the user menu) stay in the page, hidden, until they open again.
const HIDDEN = "[hidden], [aria-hidden='true'], .ant-dropdown-hidden";

/** Visible text, accessible names and tooltips currently in the page. */
function screenTexts(): string[] {
  const texts: string[] = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = node.textContent?.trim();
    if (text && !node.parentElement?.closest(HIDDEN)) {
      texts.push(text);
    }
  }
  for (const element of document.body.querySelectorAll("[aria-label], [title], [placeholder]")) {
    if (element.closest(HIDDEN)) {
      continue;
    }
    for (const name of ["aria-label", "title", "placeholder"]) {
      const value = element.getAttribute(name)?.trim();
      if (value) {
        texts.push(value);
      }
    }
  }
  return texts;
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("Phase 3 checkpoint", () => {
  it.each(Object.keys(SIDEBAR_BY_ROLE) as (keyof typeof USERS)[])(
    "%s logs in and sees the sidebar the role allows",
    async (role) => {
      fakeBackend({ user: USERS[role], loggedIn: false });
      renderAppAt("/");

      await userEvent.type(await screen.findByLabelText("Username"), USERS[role].username);
      await userEvent.type(screen.getByLabelText("Password"), "secret-password");
      await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

      await screen.findByRole("heading", { name: "Live dashboard" });
      const items = within(screen.getByRole("menu")).getAllByRole("menuitem");
      expect(items.map((item) => item.textContent)).toEqual(SIDEBAR_BY_ROLE[role]);
    },
  );

  it("leaves no English interface text after switching to Korean", async () => {
    fakeBackend();
    renderAppAt("/fleet/vehicles");
    await screen.findByRole("heading", { name: "Vehicles" });

    await userEvent.click(screen.getByText("한국어"));
    await screen.findByRole("heading", { name: "차량 관리" });
    await userEvent.click(screen.getByRole("button", { name: /Demo Admin/ })); // open user menu
    await screen.findByText("로그아웃");

    const english = englishOnlyTexts();
    const leftovers = screenTexts().filter((text) => english.has(text));
    expect(leftovers).toEqual([]);
    expect(screen.getByText("관리자")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("ko");
  });
});
