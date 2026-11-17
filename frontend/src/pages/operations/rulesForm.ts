// The operating rules form (FR-OPS-15), kept apart from the components so it can be tested on
// its own. The API stores seconds and metres; the form shows minutes, and metres or feet as
// the region's units say (km regions: m, mi regions: ft). The browser checks the same ranges
// as the server (OperatingRulesIn), converted to the form's units.
import type { Rule } from "antd/es/form";

import type { OperatingRulesIn, OperatorRules } from "../../api/types";
import type { DistanceUnit } from "../../format";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

/** The form's fields (in the form's units, so they differ from the API's field names). */
export const RULE_FIELDS = [
  "max_wait_min",
  "max_detour_pct",
  "notice_min",
  "notice_distance",
] as const;
export type RuleField = (typeof RULE_FIELDS)[number];
export type RulesFormValues = Record<RuleField, number>;

export interface RuleLimit {
  min: number;
  max: number;
  step: number;
  /** Decimals the field accepts (undefined: as typed). */
  precision?: number;
}

const METRES_PER_FOOT = 0.3048;
/** 5,000 m (the server's limit) in whole feet, rounded down so it never converts above it. */
const MAX_NOTICE_FEET = Math.floor(5000 / METRES_PER_FOOT);

/** The allowed range of each field, in the form's units. */
export function ruleLimits(unit: DistanceUnit): Record<RuleField, RuleLimit> {
  return {
    max_wait_min: { min: 5, max: 120, step: 1, precision: 0 },
    max_detour_pct: { min: 0, max: 200, step: 1, precision: 0 },
    notice_min: { min: 0, max: 30, step: 0.5 },
    notice_distance:
      unit === "mi"
        ? { min: 0, max: MAX_NOTICE_FEET, step: 50, precision: 0 }
        : { min: 0, max: 5000, step: 50, precision: 0 },
  };
}

const minutes = (seconds: number) => Math.round((seconds / 60) * 10) / 10;

/** An operator's rules as form values. */
export function rulesValues(rules: OperatorRules, unit: DistanceUnit): RulesFormValues {
  return {
    max_wait_min: minutes(rules.max_wait_s),
    max_detour_pct: rules.max_detour_pct,
    notice_min: minutes(rules.arrival_notice_s),
    notice_distance:
      unit === "mi" ? Math.round(rules.arrival_notice_m / METRES_PER_FOOT) : rules.arrival_notice_m,
  };
}

/** The body of PUT /operating-rules/{operator_id}. */
export function toRulesIn(values: RulesFormValues, unit: DistanceUnit): OperatingRulesIn {
  return {
    max_wait_s: Math.round(values.max_wait_min * 60),
    max_detour_pct: Math.round(values.max_detour_pct),
    arrival_notice_s: Math.round(values.notice_min * 60),
    arrival_notice_m: Math.round(
      unit === "mi" ? values.notice_distance * METRES_PER_FOOT : values.notice_distance,
    ),
  };
}

/** The browser-side rules: required, and within the field's range. */
export function rulesRules(t: Translate, unit: DistanceUnit): Record<RuleField, Rule[]> {
  const limits = ruleLimits(unit);
  const rule = (field: RuleField): Rule[] => {
    const { min, max } = limits[field];
    return [
      { required: true, message: t("errors:field.missing") },
      {
        validator: (_rule, value: number | null | undefined) => {
          if (value === null || value === undefined || (value >= min && value <= max)) {
            return Promise.resolve();
          }
          return Promise.reject(
            new Error(
              value < min
                ? t("errors:field.greater_than_equal", { ge: min })
                : t("errors:field.less_than_equal", { le: max }),
            ),
          );
        },
      },
    ];
  };
  return {
    max_wait_min: rule("max_wait_min"),
    max_detour_pct: rule("max_detour_pct"),
    notice_min: rule("notice_min"),
    notice_distance: rule("notice_distance"),
  };
}
