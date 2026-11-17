// Texts about scheduled changes (FR-ADM-01), kept apart from the components so they can be
// tested: what a change holds, in one line, and why a failed change failed.
import type { ScheduledChange } from "../../api/types";
import type { ChipTone } from "../../components/list/StatusChip";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

/** The change types the console offers (stops and operating rules change at once instead). */
export const OFFERED_TYPES = ["schedule", "service_areas"] as const;
export type OfferedType = (typeof OFFERED_TYPES)[number];

export const STAGES = ["scheduled", "applied"] as const;

export const STATUS_TONES: Record<ScheduledChange["status"], ChipTone> = {
  scheduled: "caution",
  applied: "positive",
  failed: "negative",
};

const FAILURES = ["unknown_vehicle", "not_found", "error"] as const;

/** "Hanbit: 8 blocks for 2 vehicles" or "1 new area, no changes". */
export function summaryText(change: ScheduledChange, t: Translate): string {
  const summary = change.summary ?? {};
  if (change.change_type === "schedule") {
    return t("admin:changes.summary.schedule", {
      operator: summary.operator_name ?? "",
      blocks: summary.blocks ?? 0,
      vehicles: summary.vehicles ?? 0,
    });
  }
  if (change.change_type === "service_areas") {
    return t("admin:changes.summary.service_areas", {
      created: summary.areas_created ?? 0,
      updated: summary.areas_updated ?? 0,
    });
  }
  return "";
}

/** Why a change failed, from its failure code. */
export function failureText(code: string, t: Translate): string {
  const known = FAILURES.find((failure) => failure === code);
  return known ? t(`admin:changes.failure.${known}`) : t("admin:changes.failure.other", { code });
}
