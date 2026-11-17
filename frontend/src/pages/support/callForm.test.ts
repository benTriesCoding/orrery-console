// The call form's helpers: which stops can be a pickup, the POST body with a reservation time
// given in the region's own time, and the rules (stops must differ, 1-4 riders).
import dayjs from "dayjs";
import { describe, expect, it } from "vitest";

import type { Stop } from "../../api/types";
import { applyLocale, i18n } from "../../i18n";
import { callRules, newCallValues, servesBooking, toCallIn } from "./callForm";

function stop(callType: Stop["call_type"], status: Stop["status"] = "permanent") {
  return { call_type: callType, status } as Stop;
}

type Validator = { validator: (rule: unknown, value: unknown) => Promise<void> };

describe("call form", () => {
  it("offers pickups that take the booking type", () => {
    expect(servesBooking(stop("both"), "reservation")).toBe(true);
    expect(servesBooking(stop("on_demand"), "reservation")).toBe(false);
    expect(servesBooking(stop("on_demand"), "on_demand")).toBe(true);
    expect(servesBooking(stop("both", "inactive"), "on_demand")).toBe(false);
  });

  it("sends a reservation time typed in the region's time as UTC", () => {
    const values = {
      ...newCallValues(),
      passenger_id: "p1",
      booking_type: "reservation" as const,
      pickup_stop_id: "s1",
      dropoff_stop_id: "s2",
      reserved_for: dayjs("2026-10-10"),
      reserved_time: dayjs("2026-10-10T09:30"),
      party_size: 2,
      channel: "phone" as const,
    };

    expect(toCallIn(values, "Asia/Seoul")).toEqual({
      passenger_id: "p1",
      booking_type: "reservation",
      channel: "phone",
      pickup_stop_id: "s1",
      dropoff_stop_id: "s2",
      party_size: 2,
      reserved_for: "2026-10-10T00:30:00.000Z",
    });
    expect(toCallIn({ ...values, booking_type: "on_demand" }, "Asia/Seoul").reserved_for).toBe(
      null,
    );
  });

  it("checks that the stops differ and the number of riders", async () => {
    applyLocale("en");
    const rules = callRules(i18n.t.bind(i18n));
    const differs = (rules.dropoff_stop_id[1] as (form: object) => Validator)({
      getFieldValue: () => "s1",
    });
    const party = rules.party_size[1] as Validator;

    await expect(differs.validator({}, "s1")).rejects.toThrow(
      "Pickup and drop-off must be different stops.",
    );
    await expect(differs.validator({}, "s2")).resolves.toBeUndefined();
    await expect(party.validator({}, 5)).rejects.toThrow("Must be at most 4.");
    await expect(party.validator({}, 3)).resolves.toBeUndefined();
  });
});
