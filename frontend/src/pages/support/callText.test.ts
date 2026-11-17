// The words for a call: the pickup window offered to the rider (D-194) and why a call was
// cancelled, including the booking reasons of 13.4.
import { beforeEach, describe, expect, it } from "vitest";

import { applyLocale, i18n } from "../../i18n";
import { cancelReasonText, pickupWindow } from "./callText";

const t = i18n.t.bind(i18n) as Parameters<typeof cancelReasonText>[1];

beforeEach(() => {
  applyLocale("en");
});

describe("pickupWindow", () => {
  it("gives the window in the region's time", () => {
    const window = pickupWindow(
      { pickup_window_from: "2026-10-10T23:55:00Z", pickup_window_until: "2026-10-11T00:05:00Z" },
      "Asia/Seoul",
    );

    expect(window).toEqual({ from: "08:55", until: "09:05" });
  });

  it("is null when the call was never offered one", () => {
    expect(pickupWindow({ pickup_window_from: null, pickup_window_until: null }, "UTC")).toBe(null);
    expect(pickupWindow({}, "UTC")).toBe(null);
  });
});

describe("cancelReasonText", () => {
  it("words the booking reasons in both languages", () => {
    expect(cancelReasonText("quote_declined", t)).toBe(
      "The rider declined the pickup window offered",
    );
    expect(cancelReasonText("reservation_full", t)).toBe("No room at the reserved time");

    applyLocale("ko");
    expect(cancelReasonText("quote_declined", t)).toBe("승객이 안내된 승차 시간대를 거절");
    expect(cancelReasonText("reservation_full", t)).toBe("예약 시각에 여유 없음");
  });
});
