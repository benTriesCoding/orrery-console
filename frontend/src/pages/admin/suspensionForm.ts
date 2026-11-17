// Service suspensions (FR-ADM-02/03): the form's values, rules and request body, and the
// texts the list shows (period, time window, weekdays, targets), kept apart from the
// components so they can be tested on their own.
//
// Dates are the region's calendar days ("YYYY-MM-DD"); times are local "HH:MM" from 00:00 to
// 29:59 like schedules ("25:00" is 01:00 the next morning). Both times empty = all day; no
// weekday chosen = every day.
import type { Rule } from "antd/es/form";

import type {
  ServiceSuspension,
  SuspensionIn,
  SuspensionInactiveType,
  SuspensionScopeType,
  SuspensionStatus,
} from "../../api/types";
import type { ChipTone } from "../../components/list/StatusChip";
import { type FormatContext, formatLocalDate } from "../../format";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

export const SCOPE_TYPES: SuspensionScopeType[] = ["region", "service_area", "stop", "vehicle"];
export const INACTIVE_TYPES: SuspensionInactiveType[] = ["all_service", "on_demand", "reservation"];
export const STATUSES: SuspensionStatus[] = ["planned", "active", "ended"];
export const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6] as const; // 0 = Monday
export type WeekdayNumber = (typeof WEEKDAYS)[number];

export const STATUS_TONES: Record<SuspensionStatus, ChipTone> = {
  planned: "caution",
  active: "negative",
  ended: "neutral",
};

export const MAX_TITLE = 200;
const TIME = /^([01]\d|2\d):[0-5]\d$/;

export interface SuspensionFormValues {
  title: string;
  scope_type: SuspensionScopeType;
  target_ids: string[];
  inactive_type: SuspensionInactiveType;
  date_from: string;
  date_to: string;
  /** "" = all day (with time_to also ""). */
  time_from: string;
  time_to: string;
  weekdays: number[];
}

/** Every form field, also the server's field names. */
export const SUSPENSION_FIELDS: readonly (keyof SuspensionFormValues)[] = [
  "title",
  "scope_type",
  "target_ids",
  "inactive_type",
  "date_from",
  "date_to",
  "time_from",
  "time_to",
  "weekdays",
];

const NO_IDS: string[] = [];
const NO_DAYS: number[] = [];

/** A new suspension: the whole region, all service, today only, all day. */
export function newSuspensionValues(today: string): SuspensionFormValues {
  return {
    title: "",
    scope_type: "region",
    target_ids: NO_IDS,
    inactive_type: "all_service",
    date_from: today,
    date_to: today,
    time_from: "",
    time_to: "",
    weekdays: NO_DAYS,
  };
}

export function suspensionValues(suspension: ServiceSuspension): SuspensionFormValues {
  return {
    title: suspension.title,
    scope_type: suspension.scope_type,
    target_ids: suspension.target_ids ?? NO_IDS,
    inactive_type: suspension.inactive_type,
    date_from: suspension.date_from,
    date_to: suspension.date_to,
    time_from: suspension.time_from ?? "",
    time_to: suspension.time_to ?? "",
    weekdays: suspension.weekdays ?? NO_DAYS,
  };
}

/** The request body: no targets for the whole region, null times for all day. */
export function toSuspensionIn(values: SuspensionFormValues): SuspensionIn {
  return {
    title: values.title.trim(),
    scope_type: values.scope_type,
    target_ids: values.scope_type === "region" ? [] : values.target_ids,
    inactive_type: values.inactive_type,
    date_from: values.date_from,
    date_to: values.date_to,
    time_from: values.time_from.trim() || null,
    time_to: values.time_to.trim() || null,
    weekdays: [...values.weekdays].sort(),
  };
}

/** The form field a server error belongs to: "target_ids.2" -> "target_ids". */
export function formField(serverField: string): string {
  const [head] = serverField.split(".");
  return head === "target_ids" || head === "weekdays" ? head : serverField;
}

/** The browser's checks, the same as the server's (the server checks again). */
export function suspensionRules(
  t: Translate,
  today: string,
  /** The stored first day of an edited suspension (may lie in the past). */
  storedFrom: string | null,
): Record<keyof SuspensionFormValues, Rule[]> {
  const required = { required: true, message: t("errors:field.missing") };
  const time: Rule = {
    pattern: TIME,
    message: t("errors:field.service_time"),
  };
  return {
    title: [
      { ...required, whitespace: true },
      { max: MAX_TITLE, message: t("errors:field.string_too_long", { max_length: MAX_TITLE }) },
    ],
    scope_type: [required],
    target_ids: [
      ({ getFieldValue }) => ({
        validator: async (_rule, value: string[] | undefined) => {
          if (getFieldValue("scope_type") !== "region" && (value ?? []).length === 0) {
            throw new Error(t("errors:field.missing"));
          }
        },
      }),
    ],
    inactive_type: [required],
    date_from: [
      required,
      {
        validator: async (_rule, value: string | undefined) => {
          if (value && value < today && value !== storedFrom) {
            throw new Error(t("errors:field.date_in_past"));
          }
        },
      },
    ],
    date_to: [
      required,
      ({ getFieldValue }) => ({
        validator: async (_rule, value: string | undefined) => {
          if (!value) {
            return;
          }
          if (value < today) {
            throw new Error(t("errors:field.date_in_past"));
          }
          const from = getFieldValue("date_from") as string | undefined;
          if (from && value < from) {
            throw new Error(t("errors:field.date_order"));
          }
        },
      }),
    ],
    time_from: [time],
    time_to: [
      time,
      ({ getFieldValue }) => ({
        validator: async (_rule, value: string | undefined) => {
          const from = ((getFieldValue("time_from") as string | undefined) ?? "").trim();
          const to = (value ?? "").trim();
          if (Boolean(from) !== Boolean(to)) {
            throw new Error(t("errors:field.time_pair"));
          }
          if (from && to && TIME.test(from) && TIME.test(to) && to <= from) {
            throw new Error(t("errors:field.time_order"));
          }
        },
      }),
    ],
    weekdays: [],
  };
}

/** "Oct 24, 2026" or "Oct 24, 2026 – Oct 26, 2026". */
export function periodText(suspension: ServiceSuspension, ctx: FormatContext): string {
  const from = formatLocalDate(suspension.date_from, ctx);
  return suspension.date_to === suspension.date_from
    ? from
    : `${from} – ${formatLocalDate(suspension.date_to, ctx)}`;
}

/** "22:00–26:00" or "All day". */
export function timeText(suspension: ServiceSuspension, t: Translate): string {
  return suspension.time_from && suspension.time_to
    ? `${suspension.time_from}–${suspension.time_to}`
    : t("admin:suspensions.allDay");
}

/** "Mon, Wed" or "Every day". */
export function weekdaysText(weekdays: readonly number[] | undefined, t: Translate): string {
  if (!weekdays || weekdays.length === 0) {
    return t("admin:suspensions.everyDay");
  }
  return [...weekdays]
    .sort()
    .map((day) => t(`admin:suspensions.weekday.${day as WeekdayNumber}`))
    .join(", ");
}

/** Names of the things a suspension pauses, from the region's areas, stops and vehicles. */
export interface TargetNames {
  service_area: ReadonlyMap<string, string>;
  stop: ReadonlyMap<string, string>;
  vehicle: ReadonlyMap<string, string>;
}

/** "Whole region", or "DJ5, DJ7" (at most `limit` names, then "+2"). */
export function targetText(
  suspension: ServiceSuspension,
  names: TargetNames,
  t: Translate,
  limit = 3,
): string {
  if (suspension.scope_type === "region") {
    return t("admin:suspensions.wholeRegion");
  }
  const known = names[suspension.scope_type];
  const ids = suspension.target_ids ?? [];
  const shown = ids.slice(0, limit).map((id) => known.get(id) ?? id);
  const more = ids.length - shown.length;
  return more > 0 ? `${shown.join(", ")} +${more}` : shown.join(", ");
}
