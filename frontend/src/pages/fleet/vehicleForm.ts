// The vehicle form's rules and values (FR-FLEET-02/03), kept apart from the components so
// they can be tested on their own.
//
// The browser checks the same rules as the server, with the same messages (errors:field.*),
// so most mistakes are caught before Save. The server still checks everything, including
// what only it can know (a plate number already used in the region).
import type { Rule } from "antd/es/form";

import type {
  FuelEfficiencyUnit,
  FuelType,
  Operator,
  Vehicle,
  VehicleIn,
  VehicleStatus,
  VehicleUpdate,
} from "../../api/types";
import type { ChipTone } from "../../components/list/StatusChip";
import { regionToday } from "../../format";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

export const VEHICLE_STATUSES: VehicleStatus[] = ["active", "maintenance", "inactive"];
export const FUEL_TYPES: FuelType[] = [
  "electric",
  "hybrid",
  "diesel",
  "gasoline",
  "lpg",
  "cng",
  "hydrogen",
];
export const EFFICIENCY_UNITS: FuelEfficiencyUnit[] = [
  "km_per_kwh",
  "km_per_l",
  "km_per_kg",
  "mpg",
];

/**
 * The usual efficiency unit for a fuel in a region (NFR-I18N-05, D-184): electric km/kWh,
 * hydrogen and CNG km/kg, liquid fuels and hybrids mpg where distances are in miles and
 * km/L elsewhere. The form picks it when the fuel changes; it can still be changed.
 */
export function defaultEfficiencyUnit(
  fuel: FuelType,
  distanceUnit: "km" | "mi",
): FuelEfficiencyUnit {
  switch (fuel) {
    case "electric":
      return "km_per_kwh";
    case "hydrogen":
    case "cng":
      return "km_per_kg";
    default:
      return distanceUnit === "mi" ? "mpg" : "km_per_l";
  }
}

/** How each status is shown (requirements 14.3): active green, maintenance amber, inactive grey. */
export const STATUS_TONE: Record<VehicleStatus, ChipTone> = {
  active: "positive",
  maintenance: "caution",
  inactive: "neutral",
};

/** The form's fields; also the names the server uses for its field errors. */
export const VEHICLE_FIELDS = [
  "operator_id",
  "display_name",
  "plate_number",
  "model",
  "model_year",
  "capacity",
  "wheelchair_spaces",
  "fuel_type",
  "fuel_efficiency",
  "fuel_efficiency_unit",
] as const;

export type VehicleField = (typeof VEHICLE_FIELDS)[number];
export type VehicleFormValues = Pick<VehicleIn, VehicleField>;

export const MIN_MODEL_YEAR = 1990;
const MAX_CAPACITY = 60;
const MAX_WHEELCHAIR_SPACES = 10;
const MAX_NAME = 20;
const MAX_PLATE = 20;
const MAX_MODEL = 100;

/** The latest model year allowed: next year in the region's calendar. */
export function latestModelYear(timeZone: string, now: Date = new Date()): number {
  return Number(regionToday(timeZone, now).slice(0, 4)) + 1;
}

/**
 * The region's plate pattern (a regular expression from the region's settings) as a RegExp
 * for the whole plate, or null when the region has none or the browser cannot read it (the
 * server still checks it then).
 */
export function platePattern(source: string | null | undefined): RegExp | null {
  if (!source) {
    return null;
  }
  try {
    return new RegExp(`^(?:${source})$`, "u");
  } catch {
    return null;
  }
}

/** A new vehicle's starting values; the operator is chosen when there is only one. */
export function newVehicleValues(operators: readonly Operator[]): Partial<VehicleFormValues> {
  return {
    operator_id: operators.length === 1 ? operators[0]?.id : undefined,
    wheelchair_spaces: 0,
    fuel_type: "electric",
    fuel_efficiency_unit: "km_per_kwh",
  };
}

/** A stored vehicle as form values. */
export function vehicleValues(vehicle: Vehicle): VehicleFormValues {
  return Object.fromEntries(
    VEHICLE_FIELDS.map((field) => [field, vehicle[field]]),
  ) as VehicleFormValues;
}

/** The body of POST /vehicles. */
export function toVehicleIn(values: VehicleFormValues): VehicleIn {
  return { ...values, fleet_type: "drt" };
}

/** The body of PATCH /vehicles/{id}: only the fields that changed (empty = nothing to save). */
export function changedFields(vehicle: Vehicle, values: VehicleFormValues): VehicleUpdate {
  const changes: Record<string, unknown> = {};
  for (const field of VEHICLE_FIELDS) {
    if (values[field] !== vehicle[field]) {
      changes[field] = values[field];
    }
  }
  return changes as VehicleUpdate;
}

/** The browser-side rules of every field, with the server's messages. */
export function vehicleRules(
  t: Translate,
  { plate, latestYear }: { plate: RegExp | null; latestYear: number },
): Record<VehicleField, Rule[]> {
  const required: Rule = { required: true, message: t("errors:field.missing") };
  const requiredText: Rule = { ...required, whitespace: true };
  const maxLength = (max: number): Rule => ({
    max,
    message: t("errors:field.string_too_long", { max_length: max }),
  });
  const atLeast = (min: number): Rule => ({
    type: "number",
    min,
    message: t("errors:field.greater_than_equal", { ge: min }),
  });
  const atMost = (max: number): Rule => ({
    type: "number",
    max,
    message: t("errors:field.less_than_equal", { le: max }),
  });

  return {
    operator_id: [{ required: true, message: t("errors:field.unknown_operator") }],
    display_name: [requiredText, maxLength(MAX_NAME)],
    plate_number: [
      requiredText,
      maxLength(MAX_PLATE),
      ...(plate ? [{ pattern: plate, message: t("errors:field.plate_pattern") }] : []),
    ],
    model: [requiredText, maxLength(MAX_MODEL)],
    model_year: [
      required,
      atLeast(MIN_MODEL_YEAR),
      {
        type: "number",
        max: latestYear,
        message: t("errors:field.model_year_max", { max: latestYear }),
      },
    ],
    capacity: [required, atLeast(1), atMost(MAX_CAPACITY)],
    wheelchair_spaces: [required, atLeast(0), atMost(MAX_WHEELCHAIR_SPACES)],
    fuel_type: [required],
    fuel_efficiency: [
      required,
      {
        validator: (_rule, value: number | null | undefined) =>
          value === null || value === undefined || value > 0
            ? Promise.resolve()
            : Promise.reject(new Error(t("errors:field.greater_than", { gt: 0 }))),
      },
    ],
    fuel_efficiency_unit: [required],
  };
}
