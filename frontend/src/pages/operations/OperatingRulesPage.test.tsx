// Operations > Operating rules (FR-OPS-15) in the whole app: one row per operator with its
// rules or the defaults, an administrator saving new rules (sent in seconds and metres), and
// a read-only drawer for roles without operations.edit.
//
// Speed: like the fleet page tests, these skip jsdom's slow visibility checks (D-095).
import { screen, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import type { OperatingRulesIn, OperatorRules } from "../../api/types";
import { applyLocale } from "../../i18n";
import { fakeBackend, USERS } from "../../test/backend";
import { renderAppAt } from "../../test/app";
import { jsonResponse } from "../../test/fetch";

type User = ReturnType<typeof userEvent.setup>;

const HANBIT: OperatorRules = {
  operator_id: "operator-hanbit",
  operator_name: "Hanbit Transit",
  is_default: false,
  max_wait_s: 3600,
  max_detour_pct: 50,
  arrival_notice_s: 180,
  arrival_notice_m: 500,
  updated_at: "2026-10-05T00:30:00Z",
  updated_by: "user-admin",
  updated_by_name: "Demo Admin",
};
const BADA: OperatorRules = {
  ...HANBIT,
  operator_id: "operator-b",
  operator_name: "Bada Bus",
  is_default: true,
  updated_at: null,
  updated_by: null,
  updated_by_name: null,
};

function rulesBackend(user = USERS.admin) {
  let rows = [HANBIT, BADA];
  const saved: { id: string; body: OperatingRulesIn }[] = [];
  fakeBackend({
    user,
    extra: {
      "GET /api/v1/operating-rules": () => jsonResponse(rows),
      "PUT /api/v1/operating-rules/operator-hanbit": async (request) => {
        const body = (await request.json()) as OperatingRulesIn;
        saved.push({ id: "operator-hanbit", body });
        const row = { ...HANBIT, ...body };
        rows = [row, BADA];
        return jsonResponse(row);
      },
    },
  });
  return saved;
}

function setupUser(): User {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

async function rowWith(text: string): Promise<HTMLElement> {
  return (await screen.findByText(text, { selector: "td, td *" })).closest("tr") as HTMLElement;
}

async function drawer(title: string): Promise<HTMLElement> {
  const heading = await screen.findByText(title, {
    selector: ".ant-drawer-title, .ant-drawer-title *",
  });
  return heading.closest(".ant-drawer-content") as HTMLElement;
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("OperatingRulesPage", () => {
  it("lists each operator's rules and saves new ones in seconds and metres", async () => {
    const saved = rulesBackend();
    const user = setupUser();
    renderAppAt("/operations/rules");

    const hanbit = await rowWith("Hanbit Transit");
    for (const text of ["1 hr", "50 %", "3 min", "500 m", "Demo Admin", /Oct 5, 2026/]) {
      expect(within(hanbit).getByText(text, { exact: typeof text !== "string" })).toBeTruthy();
    }
    expect(within(await rowWith("Bada Bus")).getByText("Default (not saved yet)")).toBeTruthy();

    await user.click(hanbit);
    const form = await drawer("Operating rules: Hanbit Transit");
    const wait = within(form).getByLabelText("Max wait (min)");
    expect(wait).toHaveValue("60");
    await user.clear(wait);
    await user.click(wait);
    await user.paste("30");
    await user.click(within(form).getByRole("button", { name: "Save", hidden: true }));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(saved).toEqual([
      {
        id: "operator-hanbit",
        body: {
          max_wait_s: 1800,
          max_detour_pct: 50,
          arrival_notice_s: 180,
          arrival_notice_m: 500,
        },
      },
    ]);
  });

  it("shows the rules read-only to roles that cannot change them", async () => {
    rulesBackend(USERS.counselor);
    const user = setupUser();
    renderAppAt("/operations/rules");

    await user.click(await rowWith("Hanbit Transit"));
    const form = await drawer("Operating rules: Hanbit Transit");

    expect(within(form).getByLabelText("Max wait (min)")).toBeDisabled();
    expect(within(form).queryByRole("button", { name: "Save", hidden: true })).toBeNull();
  });
});
