// Event log sentences (FR-DASH-07): built in the user's language from the event's type and
// parameters, with region units, and safe when parameters are missing.
import { beforeEach, describe, expect, it } from "vitest";

import type { LiveEvent, LiveStatus } from "../../api/types";
import { formatContextFor } from "../../format";
import { applyLocale, i18n } from "../../i18n";
import { REGION_DJ } from "../../test/backend";
import { liveEvent } from "../../test/live";
import { eventMessageKey, eventValues } from "./eventMessage";

function sentence(event: LiveEvent): string {
  const ctx = formatContextFor(REGION_DJ, i18n.language);
  const status = (value: LiveStatus) => i18n.t(`dashboard:status.${value}`);
  return i18n.t(eventMessageKey(event.type), eventValues(event, ctx, status));
}

beforeEach(() => {
  applyLocale("en");
});

describe("event messages", () => {
  it("builds each sentence from the type and parameters, in English and Korean", () => {
    const created: LiveEvent = {
      ...liveEvent("e1"),
      params: {
        booking_type: "reservation",
        party_size: 2,
        pickup_stop: "DJ01",
        dropoff_stop: "DJ07",
      },
    };
    const assigned: LiveEvent = {
      ...liveEvent("e2"),
      type: "dispatch_assigned",
      params: { vehicle: "DJ03", est_wait_s: 420 },
    };
    const replanned: LiveEvent = {
      ...liveEvent("e5"),
      type: "dispatch_assigned",
      params: { vehicle: "DJ05", est_wait_s: 300, replanned: 1 },
    };
    const declined: LiveEvent = {
      ...liveEvent("e6"),
      type: "call_cancelled",
      params: { by: "rider", reason: "quote_declined", est_wait_s: 1800 },
    };
    const full: LiveEvent = {
      ...liveEvent("e7"),
      type: "call_cancelled",
      params: { by: "system", reason: "reservation_full" },
    };
    const cancelled: LiveEvent = {
      ...liveEvent("e8"),
      type: "call_cancelled",
      params: { by: "staff", reason: "rider_request" },
    };
    const changed: LiveEvent = {
      ...liveEvent("e3"),
      type: "vehicle_status_changed",
      params: { vehicle: "DJ03", from: "in_service", to: "on_break" },
    };

    expect(sentence(created)).toBe("New reservation for 2 riders: DJ01 → DJ07");
    expect(sentence(assigned)).toBe("DJ03 assigned, pickup in about 7 min");
    expect(sentence(replanned)).toBe("DJ05 takes over after re-planning, pickup in about 5 min");
    expect(sentence(changed)).toBe("DJ03: In service → On break");
    expect(sentence(declined)).toBe("Rider declined a pickup in about 30 min"); // D-194
    expect(sentence(full)).toBe("Reservation refused: no room at that time");
    expect(sentence(cancelled)).toBe("Call cancelled by customer service");

    applyLocale("ko");
    expect(sentence(created)).toBe("예약 접수: DJ01 → DJ07, 2명");
    expect(sentence(assigned)).toBe("DJ03 배차, 약 7분 후 승차 예정");
    expect(sentence(replanned)).toBe("재배차로 DJ05 배정, 약 5분 후 승차 예정");
    expect(sentence(changed)).toBe("DJ03 상태 변경: 운행 중 → 휴식");
    expect(sentence(declined)).toBe("승객이 약 30분 후 승차 안내를 거절");
    expect(sentence(full)).toBe("예약 불가: 해당 시각에 여유 없음");
    expect(sentence(cancelled)).toBe("상담원 요청으로 호출 취소");
  });

  it("shows a dash for missing parameters instead of failing", () => {
    expect(sentence({ ...liveEvent("e4"), type: "vehicle_arrived", params: {} })).toBe(
      "– arrived at –",
    );
  });
});
