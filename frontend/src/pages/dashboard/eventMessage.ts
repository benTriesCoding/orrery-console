// The text of an event in the log (FR-DASH-07, NFR-I18N-08). The server sends only the event
// type and its parameters (vehicle name, stop codes, party size, wait, statuses...); the
// sentence is built here in the user's language from dashboard:events.message.<type>.
// Missing parameters show as "–", so an older or partial event never breaks the log.
import type { LiveEvent, LiveStatus } from "../../api/types";
import { EMPTY_VALUE, type FormatContext, formatDuration } from "../../format";
import { VEHICLE_STATUSES } from "../../map/style";

export function eventMessageKey(type: LiveEvent["type"]) {
  return `dashboard:events.message.${type}` as const;
}

export function isLiveStatus(value: unknown): value is LiveStatus {
  return VEHICLE_STATUSES.includes(value as LiveStatus);
}

/** The values the ICU messages use; statusLabel turns "on_break" into "On break". */
export function eventValues(
  event: LiveEvent,
  ctx: FormatContext,
  statusLabel: (status: LiveStatus) => string,
): Record<string, string | number> {
  const params = event.params ?? {};
  const text = (name: string): string => {
    const value = params[name];
    return value === null || value === undefined || value === "" ? EMPTY_VALUE : String(value);
  };
  const status = (name: string): string => {
    const value = params[name];
    return isLiveStatus(value) ? statusLabel(value) : text(name);
  };
  const partySize = params.party_size;
  const wait = params.est_wait_s;
  return {
    vehicle: text("vehicle"),
    stop: text("stop"),
    next_stop: text("next_stop"),
    pickup_stop: text("pickup_stop"),
    dropoff_stop: text("dropoff_stop"),
    booking_type: text("booking_type"),
    by: text("by"),
    party_size: typeof partySize === "number" ? partySize : 1,
    wait: formatDuration(typeof wait === "number" ? wait : null, ctx),
    from: status("from"),
    to: status("to"),
    // A call moved to another vehicle when dispatch re-planned (D-193).
    replanned: params.replanned === 1 ? "yes" : "no",
    // Why a call was cancelled: a declined quote or a full reservation time has its own text.
    reason: text("reason"),
  };
}
