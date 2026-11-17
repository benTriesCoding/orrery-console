// The app version form's helpers: the POST body and the rules (codes, link, name).
import type { Rule, RuleObject } from "antd/es/form";
import { beforeEach, describe, expect, it } from "vitest";

import type { AppVersion } from "../../api/types";
import { applyLocale, i18n } from "../../i18n";
import { latestOf, newVersionValues, toVersionIn, versionRules } from "./appVersionForm";

const RIDER_ANDROID = {
  id: "v1",
  region_id: "region-dj",
  created_at: "2026-10-01T00:00:00Z",
  updated_at: "2026-10-01T00:00:00Z",
  external_ref: null,
  app: "rider",
  platform: "android",
  version_name: "1.1.0",
  version_code: 110,
  min_required_code: 100,
  download_url: "https://example.com/a.apk",
  released_at: "2026-10-01T00:00:00Z",
  release_notes: null,
  created_by: null,
  created_by_name: null,
} satisfies AppVersion;

async function check(rules: Rule[], value: unknown, fields: Record<string, unknown> = {}) {
  for (const entry of rules) {
    const rule = (
      typeof entry === "function"
        ? entry({ getFieldValue: (name: string) => fields[name] } as never)
        : entry
    ) as RuleObject;
    if (rule.pattern && typeof value === "string" && !rule.pattern.test(value)) {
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

describe("app version form", () => {
  const t = i18n.t.bind(i18n);
  const rules = versionRules(t, [RIDER_ANDROID]);

  it("builds the POST body, with empty notes as none", () => {
    const values = {
      ...newVersionValues(),
      version_name: " 1.2.0 ",
      version_code: 120,
      min_required_code: 110,
      download_url: " https://example.com/b.apk ",
      release_notes: "  ",
    };

    expect(toVersionIn(values)).toEqual({
      app: "rider",
      platform: "android",
      version_name: "1.2.0",
      version_code: 120,
      min_required_code: 110,
      download_url: "https://example.com/b.apk",
      release_notes: null,
    });
  });

  it("wants a code higher than the latest of the same app and platform", async () => {
    const android = { app: "rider", platform: "android" };

    expect(latestOf([RIDER_ANDROID], "rider", "android")).toBe(RIDER_ANDROID);
    expect(await check(rules.version_code, 110, android)).toBe(
      "Must be higher than 110, the latest code of this app on this platform.",
    );
    expect(await check(rules.version_code, 111, android)).toBeNull();
    expect(await check(rules.version_code, 1, { app: "rider", platform: "ios" })).toBeNull();
  });

  it("keeps the minimum at most the code, and the link on https", async () => {
    expect(await check(rules.min_required_code, 121, { version_code: 120 })).toBe(
      "Must be at most the version code (120).",
    );
    expect(await check(rules.min_required_code, 120, { version_code: 120 })).toBeNull();
    expect(await check(rules.download_url, "http://example.com/a.apk")).toBe(
      "Enter an address that starts with https://.",
    );
    expect(await check(rules.version_name, "1 2")).toBe(
      "This value is not in the expected format.",
    );
  });
});
