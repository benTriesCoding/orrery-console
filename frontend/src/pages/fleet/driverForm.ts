// The driver form's rules and values (FR-FLEET-10/11), kept apart from the components so they
// can be tested on their own. The browser checks what the server checks, with the same
// messages (errors:field.*); the server also checks that the default vehicle belongs to the
// driver's operator (unknown_vehicle).
import type { Rule } from "antd/es/form";

import type { Driver, DriverIn, DriverUpdate, Vehicle } from "../../api/types";
import type { ChipTone } from "../../components/list/StatusChip";
import { type FormatContext, isValidPhone } from "../../format";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

/** The form's fields; also the server's field names. */
export const DRIVER_FIELDS = ["operator_id", "name", "phone", "default_vehicle_id"] as const;
export type DriverField = (typeof DRIVER_FIELDS)[number];
export type DriverFormValues = Pick<DriverIn, DriverField>;

/** The status tabs: the is_active filter's values in the URL. */
export const DRIVER_STATUSES = ["true", "false"] as const;
export const DRIVER_TONE: Record<"active" | "inactive", ChipTone> = {
  active: "positive",
  inactive: "neutral",
};

const MAX_NAME = 100;

/** A new driver's starting values; the operator is chosen when there is only one. */
export function newDriverValues(operatorIds: readonly string[]): Partial<DriverFormValues> {
  return { operator_id: operatorIds.length === 1 ? operatorIds[0] : undefined };
}

/** A stored driver as form values. */
export function driverValues(driver: Driver): DriverFormValues {
  return {
    operator_id: driver.operator_id,
    name: driver.name,
    phone: driver.phone,
    default_vehicle_id: driver.default_vehicle_id ?? null,
  };
}

/** A cleared select gives undefined; the API's "no default vehicle" is null. */
function vehicleOf(values: DriverFormValues): string | null {
  return values.default_vehicle_id ?? null;
}

/** The body of POST /drivers (new drivers are active). */
export function toDriverIn(values: DriverFormValues): DriverIn {
  return {
    fleet_type: "drt",
    operator_id: values.operator_id,
    name: values.name,
    phone: values.phone,
    default_vehicle_id: vehicleOf(values),
    is_active: true,
  };
}

/** The body of PATCH /drivers/{id}: only the fields that changed (empty = nothing to save). */
export function changedDriverFields(driver: Driver, values: DriverFormValues): DriverUpdate {
  const changes: DriverUpdate = {};
  const next = { ...values, default_vehicle_id: vehicleOf(values) };
  const stored = driverValues(driver);
  for (const field of DRIVER_FIELDS) {
    if (next[field] !== stored[field]) {
      changes[field] = next[field] as never;
    }
  }
  return changes;
}

/**
 * The vehicles a driver of this operator may have as default vehicle: the operator's
 * vehicles that are not inactive (D-184). `current`, the driver's default vehicle now, stays
 * in the list even if it is inactive, so the field still shows its name.
 */
export function vehiclesOf(
  vehicles: readonly Vehicle[],
  operatorId: string | undefined,
  current?: string | null,
) {
  return vehicles.filter(
    (vehicle) =>
      vehicle.operator_id === operatorId &&
      (vehicle.status !== "inactive" || vehicle.id === current),
  );
}

/**
 * The browser-side rules. `storedPhone` is the number the form opened with: it may be masked
 * ("010-****-0001") without pii.reveal, and stays valid while unchanged.
 */
export function driverRules(
  t: Translate,
  { ctx, storedPhone }: { ctx: FormatContext; storedPhone?: string },
): Record<DriverField, Rule[]> {
  const required: Rule = { required: true, whitespace: true, message: t("errors:field.missing") };
  return {
    operator_id: [{ required: true, message: t("errors:field.unknown_operator") }],
    name: [
      required,
      { max: MAX_NAME, message: t("errors:field.string_too_long", { max_length: MAX_NAME }) },
    ],
    phone: [
      required,
      {
        validator: (_rule, value: string | undefined) =>
          !value || value === storedPhone || isValidPhone(value, ctx)
            ? Promise.resolve()
            : Promise.reject(new Error(t("errors:field.phone"))),
      },
    ],
    default_vehicle_id: [],
  };
}
