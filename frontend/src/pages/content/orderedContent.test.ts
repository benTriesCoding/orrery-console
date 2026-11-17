// Ordered content helpers (banners, spot bubbles, popups): what the rider app shows now, the
// window in region time, the bodies and the order of requests a save needs, and the rules.
import type { Rule, RuleObject } from "antd/es/form";
import dayjs from "dayjs";
import { beforeEach, describe, expect, it } from "vitest";

import { applyLocale, i18n } from "../../i18n";
import { notice } from "../../test/content";
import {
  BANNERS,
  changedOrderedFields,
  fromWallClock,
  newOrderedValues,
  orderedRules,
  orderedValues,
  POPUPS,
  savePlan,
  SPOT_BUBBLES,
  toWallClock,
  visibility,
} from "./orderedContent";

const SEOUL = "Asia/Seoul";
const NOW = new Date("2026-10-23T03:00:00Z");
const banner = notice("b1", {
  kind: "banner",
  body: null,
  status: "off",
  locale: "en",
  title: "Holiday hours",
  image_url: "local:0123.png",
  publish_from: "2026-11-01T00:00:00Z",
  publish_to: null,
});

async function check(rules: Rule[], value: unknown, fields: Record<string, unknown> = {}) {
  for (const entry of rules) {
    const rule = (
      typeof entry === "function"
        ? entry({ getFieldValue: (name: string) => fields[name] } as never)
        : entry
    ) as RuleObject;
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

describe("visibility", () => {
  it("tells OFF, scheduled, showing and ended apart", () => {
    const on = { status: "on" as const, publish_from: null, publish_to: null };

    expect(visibility({ ...on, status: "off" }, NOW)).toBe("off");
    expect(visibility(on, NOW)).toBe("showing");
    expect(visibility({ ...on, publish_from: "2026-10-24T00:00:00Z" }, NOW)).toBe("scheduled");
    expect(visibility({ ...on, publish_to: "2026-10-23T03:00:00Z" }, NOW)).toBe("ended");
    expect(
      visibility(
        { ...on, publish_from: "2026-10-01T00:00:00Z", publish_to: "2026-10-31T00:00:00Z" },
        NOW,
      ),
    ).toBe("showing");
  });
});

describe("the window in the region's time", () => {
  it("shows UTC as Seoul wall-clock time and turns it back", () => {
    const shown = toWallClock("2026-11-01T00:00:00Z", SEOUL);

    expect(shown?.format("YYYY-MM-DD HH:mm")).toBe("2026-11-01 09:00");
    expect(fromWallClock(dayjs("2026-11-30T23:59"), SEOUL)).toBe("2026-11-30T14:59:00.000Z");
    expect(toWallClock(null, SEOUL)).toBeNull();
    expect(fromWallClock(null, SEOUL)).toBeNull();
  });
});

describe("saving", () => {
  const file = new File(["png"], "a.png", { type: "image/png" });

  it("registers a banner OFF, uploads its image, then turns it ON", () => {
    const values = { ...newOrderedValues("ko"), title: " New ", status: true };

    expect(savePlan(BANNERS, null, { ...values, file: { file, preview: "data:" } }, SEOUL)).toEqual(
      {
        create: {
          locale: "ko",
          title: "New",
          link_url: null,
          status: "off",
          publish_from: null,
          publish_to: null,
        },
        upload: file,
        update: { status: "on" },
        removeImage: false,
      },
    );
    // A spot bubble may be ON without an image: one request.
    expect(savePlan(SPOT_BUBBLES, null, values, SEOUL)).toEqual({
      create: expect.objectContaining({ status: "on" }) as unknown,
      upload: undefined,
      removeImage: false,
    });
  });

  it("sends only the changes of a stored item, and removes its image last", () => {
    const values = { ...orderedValues(banner, SEOUL), link_url: "https://example.com/x" };

    expect(changedOrderedFields(BANNERS, banner, values, SEOUL)).toEqual({
      link_url: "https://example.com/x",
    });
    expect(changedOrderedFields(BANNERS, banner, orderedValues(banner, SEOUL), SEOUL)).toEqual({});
    expect(savePlan(BANNERS, banner, { ...values, file: "remove" }, SEOUL)).toEqual({
      upload: undefined,
      update: { link_url: "https://example.com/x" },
      removeImage: true,
    });
    expect(savePlan(BANNERS, banner, orderedValues(banner, SEOUL), SEOUL)).toEqual({
      upload: undefined,
      update: undefined,
      removeImage: false,
    });
  });
});

describe("popups", () => {
  const file = new File(["png"], "a.png", { type: "image/png" });
  const text = notice("p1", {
    kind: "popup",
    popup_type: "text",
    body: "<p>Hello</p>",
    status: "on",
  });

  it("registers an image popup OFF before its image, a text popup at once", () => {
    const values = { ...newOrderedValues("en"), title: "Popup", status: true };

    const image = savePlan(POPUPS, null, { ...values, file: { file, preview: "" } }, SEOUL);
    const textPlan = savePlan(
      POPUPS,
      null,
      { ...values, popup_type: "text", body: "<p>Hi</p><p></p>" },
      SEOUL,
    );

    expect(image.create).toEqual(expect.objectContaining({ popup_type: "image", body: null }));
    expect(image.create?.status).toBe("off");
    expect(image.update).toEqual({ status: "on" });
    expect(textPlan.create).toEqual(
      expect.objectContaining({ popup_type: "text", body: "<p>Hi</p>", status: "on" }),
    );
    expect(textPlan.update).toBeUndefined();
  });

  it("sends a changed type, and drops the body of an image popup", () => {
    const values = { ...orderedValues(text, SEOUL), popup_type: "image" as const };

    expect(changedOrderedFields(POPUPS, text, values, SEOUL)).toEqual({
      popup_type: "image",
      body: null,
    });
    // Banners never send a type or a body.
    expect(changedOrderedFields(BANNERS, banner, orderedValues(banner, SEOUL), SEOUL)).toEqual({});
  });

  it("needs an image only for image popups, and a body only for text popups", async () => {
    const t = i18n.t.bind(i18n);
    const rules = orderedRules(t, POPUPS, { hasStoredImage: false });

    expect(await check(rules.status, true, { popup_type: "image" })).toBe(
      "Add an image before turning this ON.",
    );
    expect(await check(rules.status, true, { popup_type: "text" })).toBeNull();
    expect(await check(rules.body, "<p></p>", { popup_type: "text" })).toBe(
      "This field is required.",
    );
    expect(await check(rules.body, "", { popup_type: "image" })).toBeNull();
  });
});

describe("rules", () => {
  const t = i18n.t.bind(i18n);

  it("needs an image to turn a banner ON, but not a spot bubble", async () => {
    const without = orderedRules(t, BANNERS, { hasStoredImage: false });
    const stored = orderedRules(t, BANNERS, { hasStoredImage: true });
    const bubble = orderedRules(t, SPOT_BUBBLES, { hasStoredImage: false });
    const chosen = { file: { file: new File([""], "a.png"), preview: "" } };

    expect(await check(without.status, true)).toBe("Add an image before turning this ON.");
    expect(await check(without.status, true, chosen)).toBeNull();
    expect(await check(stored.status, true)).toBeNull();
    expect(await check(stored.status, true, { file: "remove" })).toBe(
      "Add an image before turning this ON.",
    );
    expect(await check(bubble.status, true)).toBeNull();
  });

  it("checks the window, the link and the chosen image", async () => {
    const rules = orderedRules(t, BANNERS, { hasStoredImage: true });
    const start = dayjs("2026-11-02T00:00");

    expect(await check(rules.publish_to, dayjs("2026-11-01T00:00"), { publish_from: start })).toBe(
      "The end must be after the start.",
    );
    expect(
      await check(rules.publish_to, dayjs("2026-11-03T00:00"), { publish_from: start }),
    ).toBeNull();
    expect(await check(rules.link_url, "www.example.com")).toBe(
      "Enter an address that starts with https:// or http://.",
    );
    expect(await check(rules.link_url, "")).toBeNull();
    const gif = new File(["gif"], "a.gif", { type: "image/gif" });
    expect(await check(rules.file, { file: gif, preview: "" })).toBe("Choose a JPG or PNG image.");
    const big = new File([new Uint8Array(2 * 1024 * 1024 + 1)], "a.png", { type: "image/png" });
    expect(await check(rules.file, { file: big, preview: "" })).toBe(
      "The file can be at most 2 MB.",
    );
  });
});
