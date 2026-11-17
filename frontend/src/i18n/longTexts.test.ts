import IntlMessageFormat from "intl-messageformat";
import { describe, expect, it } from "vitest";

import { lengthen, lengthenAll } from "./longTexts";

describe("lengthen", () => {
  it("adds 40 % more letters after a space, rounded up", () => {
    expect(lengthen("Vehicles")).toBe("Vehicles Äöüß"); // 8 letters, 4 more
    expect(lengthen("Save")).toBe("Save Äö");
  });

  it("counts only visible text and keeps ICU messages valid", () => {
    const message = "{count, plural, one {# item} other {# items}}";
    const long = lengthen("Total: " + message);
    expect(long.startsWith("Total: " + message + " ")).toBe(true);
    expect(long.length - ("Total: " + message).length).toBe(1 + Math.ceil(7 * 0.4));
    expect(new IntlMessageFormat(long, "en").format({ count: 2 })).toMatch(/^Total: 2 items /);
  });

  it("leaves empty texts and keys alone", () => {
    expect(lengthen("")).toBe("");
    expect(lengthenAll({ a: "Save", b: { c: "" } })).toEqual({ a: "Save Äö", b: { c: "" } });
  });
});
