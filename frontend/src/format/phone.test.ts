import { describe, expect, it } from "vitest";

import { DJ_EN, US_EN } from "../test/formatContexts";
import { EMPTY_VALUE, formatPhone, isValidPhone } from "./index";

describe("formatPhone", () => {
  it("shows numbers of the region's own country in national format", () => {
    expect(formatPhone("01000001234", DJ_EN)).toBe("010-0000-1234");
    expect(formatPhone("+82 10-0000-1234", DJ_EN)).toBe("010-0000-1234");
  });

  it("shows numbers from other countries internationally", () => {
    expect(formatPhone("+82 10-0000-1234", US_EN)).toBe("+82 10 0000 1234");
  });

  it("leaves masked numbers from the API unchanged", () => {
    expect(formatPhone("010-****-1234", DJ_EN)).toBe("010-****-1234");
  });

  it("shows a dash when there is no number", () => {
    expect(formatPhone(null, DJ_EN)).toBe(EMPTY_VALUE);
  });
});

describe("isValidPhone", () => {
  it("validates against the region's country", () => {
    expect(isValidPhone("010-0000-1234", DJ_EN)).toBe(true);
    expect(isValidPhone("010-12", DJ_EN)).toBe(false);
    expect(isValidPhone("", DJ_EN)).toBe(false);
  });
});
