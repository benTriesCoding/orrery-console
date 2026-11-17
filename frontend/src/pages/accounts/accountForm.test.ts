// The account form's values (FR-USER-02, D-132): what each role keeps, the body of a new
// account, and an edit that sends only what changed.
import { describe, expect, it } from "vitest";

import { account } from "../../test/accounts";
import {
  type AccountFormValues,
  accountValues,
  changedAccountFields,
  newAccountValues,
  toAccountIn,
  USERNAME_PATTERN,
  valuesForRole,
} from "./accountForm";

const FORM: AccountFormValues = {
  display_name: "  Park Staff ",
  role: "region",
  region_ids: ["r1", "r2"],
  affiliation_operator_id: "op1",
  locale: "ko",
};

describe("accountForm", () => {
  it("starts a new account as a region officer in the current region", () => {
    expect(newAccountValues("r1")).toEqual({
      role: "region",
      region_ids: ["r1"],
      affiliation_operator_id: null,
      locale: "en",
    });
    expect(newAccountValues(undefined).region_ids).toEqual([]);
  });

  it.each([
    ["admin", [], null],
    ["region", ["r1", "r2"], null],
    ["counselor", ["r1", "r2"], null],
    ["operator", ["r1"], "op1"],
  ] as const)("keeps what a %s account may have", (role, regions, operatorId) => {
    expect(valuesForRole({ ...FORM, role })).toEqual({
      region_ids: regions,
      affiliation_operator_id: operatorId,
    });
  });

  it("builds a new account's body for its role, name trimmed", () => {
    const body = toAccountIn({ ...FORM, username: "park.staff", password: " pass word 1 " });
    expect(body).toEqual({
      username: "park.staff",
      password: " pass word 1 ", // never trimmed
      display_name: "Park Staff",
      role: "region",
      region_ids: ["r1", "r2"],
      affiliation_operator_id: null,
      locale: "ko",
    });
  });

  it("sends only the fields that changed", () => {
    const stored = account("a1", "kim.officer", { display_name: "Kim", region_ids: ["r1"] });
    const values = accountValues(stored);

    expect(changedAccountFields(stored, values)).toEqual({});
    expect(changedAccountFields(stored, { ...values, display_name: "Kim " })).toEqual({});
    expect(changedAccountFields(stored, { ...values, region_ids: ["r1", "r2"] })).toEqual({
      region_ids: ["r1", "r2"],
    });
    expect(changedAccountFields(stored, { ...values, role: "admin" })).toEqual({
      role: "admin",
      region_ids: [],
    });
  });

  it.each([
    ["kim.minji", true],
    ["k_1-2", true],
    ["Kim", false],
    ["ab", false],
    [".kim", false],
    ["kim minji", false],
  ])("checks the username %s", (username, valid) => {
    expect(USERNAME_PATTERN.test(username)).toBe(valid);
  });
});
