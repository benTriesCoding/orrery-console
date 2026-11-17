// The article form's helpers (notices and FAQ): values, the POST and PATCH bodies, the rules.
import type { Rule, RuleObject } from "antd/es/form";
import { beforeEach, describe, expect, it } from "vitest";

import { applyLocale, i18n } from "../../i18n";
import { notice } from "../../test/content";
import {
  articleRules,
  articleValues,
  changedArticleFields,
  FAQ,
  newArticleValues,
  NOTICES,
  toArticleIn,
} from "./articleForm";

async function check(rules: Rule[], value: unknown): Promise<string | null> {
  for (const rule of rules as RuleObject[]) {
    if (rule.required && (value === undefined || value === "")) {
      return String(rule.message);
    }
    if (rule.validator) {
      try {
        await rule.validator(rule, value, () => undefined);
      } catch (error) {
        return (error as Error).message;
      }
    }
  }
  return null;
}

beforeEach(() => {
  applyLocale("en");
});

describe("notice values", () => {
  const stored = notice("n1", { status: "off", locale: "ko", title: "공지" });

  it("turns a stored notice into form values and back into a POST body", () => {
    const values = articleValues(stored);

    expect(values).toEqual({
      locale: "ko",
      category: "",
      title: "공지",
      body: "<p>Invented <strong>test</strong> text.</p>",
      status: false,
    });
    expect(
      toArticleIn(NOTICES, {
        ...values,
        title: "  Spaced  ",
        body: `${values.body}<p></p>`,
        status: true,
      }),
    ).toEqual({ locale: "ko", title: "Spaced", body: values.body, status: "on" });
    expect(newArticleValues("en")).toEqual({
      locale: "en",
      category: "",
      title: "",
      body: "",
      status: false,
    });
  });

  it("sends only what changed", () => {
    const values = { ...articleValues(stored), status: true, title: "공지 " };

    expect(changedArticleFields(NOTICES, stored, values)).toEqual({ status: "on" });
    expect(changedArticleFields(NOTICES, stored, articleValues(stored))).toEqual({});
  });
});

describe("FAQ values", () => {
  const stored = notice("f1", { kind: "faq", category: "Booking", title: "How?" });

  it("carries the category, trimmed, and sends it only when it changed", () => {
    const values = { ...articleValues(stored), category: " Service " };

    expect(toArticleIn(FAQ, values)).toEqual(expect.objectContaining({ category: "Service" }));
    expect(changedArticleFields(FAQ, stored, values)).toEqual({ category: "Service" });
    expect(changedArticleFields(FAQ, stored, articleValues(stored))).toEqual({});
  });
});

describe("article rules", () => {
  const t = i18n.t.bind(i18n);

  it("needs a title and a body with text, and an FAQ item a category", async () => {
    const rules = articleRules(t, FAQ);

    expect(await check(rules.title, "")).toBe("This field is required.");
    expect(rules.title).toContainEqual(
      expect.objectContaining({ max: 200, message: "Must have at most 200 characters." }),
    );
    expect(await check(rules.body, "<p></p>")).toBe("This field is required.");
    expect(await check(rules.body, "<p><strong>Hi</strong></p>")).toBeNull();
    expect(await check(rules.category, "")).toBe("This field is required.");
    expect(rules.category).toContainEqual(expect.objectContaining({ max: 40 }));
    expect(articleRules(t, NOTICES).category).toEqual([]);
  });

  it("counts the text of the body, not its markup", async () => {
    const rules = articleRules(t, NOTICES);
    const full = `<p><strong>${"a".repeat(5000)}</strong></p>`;

    expect(await check(rules.body, full)).toBeNull();
    expect(await check(rules.body, `<p>${"a".repeat(5001)}</p>`)).toBe(
      "Must have at most 5000 characters.",
    );
  });
});
