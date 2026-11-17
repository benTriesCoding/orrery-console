// Values shared by the Customer center pages and the passenger detail: status chip tones,
// the Calls tabs, and the words for why a call was cancelled.
import type { Call, CallStatus } from "../../api/types";
import type { ChipTone } from "../../components/list/StatusChip";
import { toRegionTime } from "../../format";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

/** Open calls green or amber, finished ones grey, cancellations and no-shows red. */
export const CALL_TONE: Record<CallStatus, ChipTone> = {
  requested: "caution",
  assigned: "positive",
  waiting_pickup: "positive",
  on_board: "positive",
  completed: "neutral",
  cancelled_rider: "negative",
  cancelled_system: "negative",
  no_show: "negative",
};

/** The Calls tabs (FR-CS-01): the stage filter's values. */
export const CALL_STAGES = ["in_progress", "reserved", "completed"] as const;

/** Statuses in which staff may still cancel a call (FR-CS-03). */
export const CANCELLABLE: readonly CallStatus[] = ["requested", "assigned", "waiting_pickup"];

/** Reason codes the simulator and staff use; "other: <note>" carries staff's own note. */
const REASONS = [
  "rider_request",
  "duplicate",
  "entered_by_mistake",
  "rider_cancelled",
  "no_vehicle_available",
  "vehicle_withdrawn",
  "simulator_restart",
  "quote_declined",
  "reservation_full",
] as const;

/** A stored cancel reason in the UI language ("Other: Rider found a taxi" for notes). */
export function cancelReasonText(reason: string | null | undefined, t: Translate): string {
  if (!reason) {
    return "";
  }
  if (reason.startsWith("other:")) {
    return `${t("support:call.cancelReason.other")}: ${reason.slice("other:".length).trim()}`;
  }
  const known = REASONS.find((code) => code === reason);
  return known ? t(`support:call.reason.${known}`) : reason;
}

/** The pickup window offered to the rider (D-194) as region times, or null if none. */
export function pickupWindow(
  call: Pick<Call, "pickup_window_from" | "pickup_window_until">,
  timeZone: string,
): { from: string; until: string } | null {
  if (!call.pickup_window_from || !call.pickup_window_until) {
    return null;
  }
  return {
    from: toRegionTime(call.pickup_window_from, timeZone),
    until: toRegionTime(call.pickup_window_until, timeZone),
  };
}

/** Inquiries: waiting for an answer in amber, answered grey (FR-CS-04). */
export const INQUIRY_TONE: Record<"pending" | "answered", ChipTone> = {
  pending: "caution",
  answered: "neutral",
};

export const INQUIRY_TYPES = ["usage", "payment", "lost_item", "driver", "other"] as const;
export const INQUIRY_STATUSES = ["pending", "answered"] as const;
