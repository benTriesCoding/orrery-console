// Values shared by the Passengers page and its drawer: filter options and status tones.
import type { Passenger, SignupType } from "../../api/types";
import type { ChipTone } from "../../components/list/StatusChip";

export const SIGNUP_TYPES: SignupType[] = [
  "app_phone",
  "app_email",
  "app_social",
  "staff_registered",
];

export const PASSENGER_TONE: Record<NonNullable<Passenger["status"]>, ChipTone> = {
  active: "positive",
  suspended: "caution",
  withdrawn: "neutral",
};
