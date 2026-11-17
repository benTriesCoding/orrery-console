import { describe, expect, it } from "vitest";

import { DJ_EN, DJ_KO, norm, US_EN } from "../test/formatContexts";
import { EMPTY_VALUE, formatCurrency, formatNumber, formatPercent } from "./index";

describe("numbers", () => {
  it("groups digits for the user's language", () => {
    expect(formatNumber(1234567.8, DJ_EN)).toBe("1,234,567.8");
    expect(formatNumber(1234567.8, DJ_KO)).toBe("1,234,567.8");
  });

  it("formats percentages from ratios", () => {
    expect(formatPercent(0.123, DJ_EN)).toBe("12.3%");
    expect(formatPercent(0.5, DJ_EN, 0)).toBe("50%");
  });

  it("formats money from minor units in the region's currency", () => {
    expect(norm(formatCurrency(12500, DJ_EN))).toBe("₩12,500"); // KRW has no minor unit
    expect(norm(formatCurrency(1250, US_EN))).toBe("$12.50"); // 1250 cents
  });

  it("shows a dash for missing values", () => {
    expect(formatNumber(null, DJ_EN)).toBe(EMPTY_VALUE);
    expect(formatPercent(Number.NaN, DJ_EN)).toBe(EMPTY_VALUE);
    expect(formatCurrency(undefined, DJ_EN)).toBe(EMPTY_VALUE);
  });
});
