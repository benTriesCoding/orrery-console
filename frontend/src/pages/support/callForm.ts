// The "Register a call" form (FR-CS-02), kept apart from the components so it can be tested on
// its own: starting values, the browser's rules (the server checks the same and more), which
// stops can be a pickup, and the body of POST /calls. A reservation's date and time are typed
// in the region's own time and sent as UTC (regionTimeToUtc).
import type { Rule } from "antd/es/form";
import type { Dayjs } from "dayjs";

import type { BookingType, CallIn, Stop } from "../../api/types";
import { regionTimeToUtc } from "../../format";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

/** The form's fields; the server's names, so its field errors land next to them. */
export const CALL_FIELDS = [
  "passenger_id",
  "booking_type",
  "reserved_for",
  "reserved_time",
  "pickup_stop_id",
  "dropoff_stop_id",
  "party_size",
  "channel",
] as const;

export interface CallFormValues {
  passenger_id?: string;
  booking_type: BookingType;
  /** The reservation's day (region calendar); the server reports reserved_for problems here. */
  reserved_for?: Dayjs;
  /** The reservation's time of day (region clock). */
  reserved_time?: Dayjs;
  pickup_stop_id?: string;
  dropoff_stop_id?: string;
  party_size: number;
  channel: CallIn["channel"];
}

export const MAX_PARTY = 4;

export function newCallValues(): Partial<CallFormValues> {
  return { booking_type: "on_demand", party_size: 1, channel: "phone" };
}

/** Can a call of this booking type start at the stop? (stop call types, requirements 5.3) */
export function servesBooking(stop: Stop, bookingType: BookingType): boolean {
  return (
    stop.status !== "inactive" && (stop.call_type === "both" || stop.call_type === bookingType)
  );
}

/** The body of POST /calls (and /calls/estimate). */
export function toCallIn(values: CallFormValues, timeZone: string): CallIn {
  const reservation = values.booking_type === "reservation";
  return {
    passenger_id: values.passenger_id ?? "",
    booking_type: values.booking_type,
    channel: values.channel,
    pickup_stop_id: values.pickup_stop_id ?? "",
    dropoff_stop_id: values.dropoff_stop_id ?? "",
    party_size: values.party_size,
    reserved_for:
      reservation && values.reserved_for && values.reserved_time
        ? regionTimeToUtc(
            values.reserved_for.format("YYYY-MM-DD"),
            values.reserved_time.format("HH:mm"),
            timeZone,
          )
        : null,
  };
}

/** The browser-side rules. */
export function callRules(t: Translate): Record<(typeof CALL_FIELDS)[number], Rule[]> {
  const missing = t("errors:field.missing");
  return {
    passenger_id: [{ required: true, message: t("errors:field.unknown_passenger") }],
    booking_type: [{ required: true, message: missing }],
    reserved_for: [{ required: true, message: missing }],
    reserved_time: [{ required: true, message: missing }],
    pickup_stop_id: [{ required: true, message: t("errors:field.unknown_stop") }],
    dropoff_stop_id: [
      { required: true, message: t("errors:field.unknown_stop") },
      ({ getFieldValue }) => ({
        validator: (_rule, value: string | undefined) =>
          value && value === getFieldValue("pickup_stop_id")
            ? Promise.reject(new Error(t("errors:field.same_stop")))
            : Promise.resolve(),
      }),
    ],
    party_size: [
      { required: true, message: missing },
      {
        validator: (_rule, value: number | null | undefined) => {
          if (value === null || value === undefined || (value >= 1 && value <= MAX_PARTY)) {
            return Promise.resolve();
          }
          return Promise.reject(
            new Error(
              value < 1
                ? t("errors:field.greater_than_equal", { ge: 1 })
                : t("errors:field.less_than_equal", { le: MAX_PARTY }),
            ),
          );
        },
      },
    ],
    channel: [{ required: true, message: missing }],
  };
}
