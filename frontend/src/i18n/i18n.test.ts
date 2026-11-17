import { beforeEach, describe, expect, it } from "vitest";

import { PROBLEM_SLUGS } from "../api/problem";
import { apiSession } from "../api/session";
import { applyLocale, currentLocale, i18n } from "./index";
import { SUPPORTED_LOCALES } from "./resources";

beforeEach(() => {
  applyLocale("en");
});

describe("i18n", () => {
  it("formats ICU plurals and numbers in English", () => {
    expect(i18n.t("common:table.total", { count: 1 })).toBe("1 item");
    expect(i18n.t("common:table.total", { count: 1234 })).toBe("1,234 items");
  });

  it("formats the same key in Korean", () => {
    applyLocale("ko");
    expect(i18n.t("common:table.total", { count: 1234 })).toBe("총 1,234건");
  });

  it("switches the UI, <html lang> and Accept-Language together", () => {
    expect(applyLocale("ko")).toBe("ko");

    expect(i18n.t("shell:page.vehicles")).toBe("차량 관리");
    expect(document.documentElement.lang).toBe("ko");
    expect(apiSession.getLocale()).toBe("ko");
    expect(currentLocale()).toBe("ko");
  });

  it("falls back to English for an unsupported language", () => {
    expect(applyLocale("fr")).toBe("en");
    expect(currentLocale()).toBe("en");
    expect(i18n.t("shell:page.vehicles")).toBe("Vehicles");
  });

  it("has a message for every API error kind in every language", () => {
    const kinds = [...PROBLEM_SLUGS, "network", "http"];
    for (const lng of SUPPORTED_LOCALES) {
      for (const kind of kinds) {
        expect(i18n.exists(`errors:kind.${kind}`, { lng }), `${lng}: errors:kind.${kind}`).toBe(
          true,
        );
      }
    }
  });
});
