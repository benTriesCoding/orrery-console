// The operating rules form's helpers: units (minutes, metres or feet), the PUT body, ranges.
import { describe, expect, it } from "vitest";

import type { OperatorRules } from "../../api/types";
import { applyLocale, i18n } from "../../i18n";
import { ruleLimits, rulesRules, rulesValues, toRulesIn } from "./rulesForm";

const SEEDED: OperatorRules = {
  operator_id: "operator-hanbit",
  operator_name: "Hanbit Transit",
  is_default: false,
  max_wait_s: 3600,
  max_detour_pct: 50,
  arrival_notice_s: 180,
  arrival_notice_m: 500,
  updated_at: "2026-10-05T00:00:00Z",
  updated_by: null,
  updated_by_name: null,
};

describe("rules values", () => {
  it("shows minutes and metres in km regions and converts back exactly", () => {
    const values = rulesValues(SEEDED, "km");

    expect(values).toEqual({
      max_wait_min: 60,
      max_detour_pct: 50,
      notice_min: 3,
      notice_distance: 500,
    });
    expect(toRulesIn(values, "km")).toEqual({
      max_wait_s: 3600,
      max_detour_pct: 50,
      arrival_notice_s: 180,
      arrival_notice_m: 500,
    });
    expect(toRulesIn({ ...values, notice_min: 1.5 }, "km").arrival_notice_s).toBe(90);
  });

  it("uses feet in mile regions and stays within the server's 5,000 m", () => {
    const values = rulesValues(SEEDED, "mi");
    const max = ruleLimits("mi").notice_distance.max;

    expect(values.notice_distance).toBe(1640);
    expect(toRulesIn(values, "mi").arrival_notice_m).toBe(500);
    expect(toRulesIn({ ...values, notice_distance: max }, "mi").arrival_notice_m).toBe(5000);
  });
});

describe("rules ranges", () => {
  it("rejects values outside a field's range with the range in the message", async () => {
    applyLocale("en");
    const [, range] = rulesRules(i18n.t.bind(i18n), "km").max_wait_min;
    const check = (value: number) =>
      (range as { validator: (rule: unknown, value: number) => Promise<void> }).validator(
        {},
        value,
      );

    await expect(check(60)).resolves.toBeUndefined();
    await expect(check(4)).rejects.toThrow("Must be at least 5.");
    await expect(check(121)).rejects.toThrow("Must be at most 120.");
  });
});
