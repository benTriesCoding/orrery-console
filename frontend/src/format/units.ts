// Distances, speeds, durations and fuel efficiency (NFR-I18N-05). The API always sends
// metres, metres per second and seconds (requirements 5.1); they are shown in the region's unit
// (km or mi). Fuel efficiency is shown in the vehicle's own unit.
import type { Schemas } from "../api/types";
import { EMPTY_VALUE, type FormatContext } from "./context";
import { numberFormat } from "./intlCache";
import { formatNumber } from "./number";

const METRES_PER_KM = 1000;
const METRES_PER_MILE = 1609.344;
const METRES_PER_FOOT = 0.3048;
const MPS_TO_KMH = 3.6;
const MPS_TO_MPH = 3600 / METRES_PER_MILE;

/** Units a vehicle's fuel efficiency can be stored in (generated from the API, D-016). */
export type FuelEfficiencyUnit = Schemas["FuelEfficiencyUnit"];

function unit(value: number, ctx: FormatContext, name: string, maximumFractionDigits: number) {
  return numberFormat(ctx.locale, {
    style: "unit",
    unit: name,
    unitDisplay: "short",
    maximumFractionDigits,
  }).format(value);
}

function isNumber(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/** Metres -> "12.3 km" or "7.6 mi" depending on the region. */
export function formatDistance(
  metres: number | null | undefined,
  ctx: FormatContext,
  maximumFractionDigits = 1,
): string {
  if (!isNumber(metres)) {
    return EMPTY_VALUE;
  }
  return ctx.distanceUnit === "mi"
    ? unit(metres / METRES_PER_MILE, ctx, "mile", maximumFractionDigits)
    : unit(metres / METRES_PER_KM, ctx, "kilometer", maximumFractionDigits);
}

/** Short distances, metres -> "500 m" or "1,640 ft" depending on the region. */
export function formatShortDistance(metres: number | null | undefined, ctx: FormatContext): string {
  if (!isNumber(metres)) {
    return EMPTY_VALUE;
  }
  return ctx.distanceUnit === "mi"
    ? unit(metres / METRES_PER_FOOT, ctx, "foot", 0)
    : unit(metres, ctx, "meter", 0);
}

/** Metres per second -> "28 km/h" or "18 mph". */
export function formatSpeed(mps: number | null | undefined, ctx: FormatContext): string {
  if (!isNumber(mps)) {
    return EMPTY_VALUE;
  }
  return ctx.distanceUnit === "mi"
    ? unit(mps * MPS_TO_MPH, ctx, "mile-per-hour", 0)
    : unit(mps * MPS_TO_KMH, ctx, "kilometer-per-hour", 0);
}

/** Seconds -> "45 sec", "12 min" or "1 hr 5 min" (ko: "45초", "12분", "1시간 5분"). */
export function formatDuration(seconds: number | null | undefined, ctx: FormatContext): string {
  if (!isNumber(seconds) || seconds < 0) {
    return EMPTY_VALUE;
  }
  if (seconds < 60) {
    return unit(Math.round(seconds), ctx, "second", 0);
  }
  const totalMinutes = Math.round(seconds / 60);
  if (totalMinutes < 60) {
    return unit(totalMinutes, ctx, "minute", 0);
  }
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  const hourText = unit(hours, ctx, "hour", 0);
  return minutes === 0 ? hourText : `${hourText} ${unit(minutes, ctx, "minute", 0)}`;
}

/** A vehicle's fuel efficiency in its own unit, e.g. "9.5 km/L", "5.2 km/kWh", "31.2 mpg". */
export function formatFuelEfficiency(
  value: number | null | undefined,
  efficiencyUnit: FuelEfficiencyUnit,
  ctx: FormatContext,
): string {
  if (!isNumber(value)) {
    return EMPTY_VALUE;
  }
  switch (efficiencyUnit) {
    case "km_per_l":
      return unit(value, ctx, "kilometer-per-liter", 1);
    case "mpg":
      return unit(value, ctx, "mile-per-gallon", 1);
    case "km_per_kwh":
      return `${formatNumber(value, ctx, { maximumFractionDigits: 1 })} km/kWh`;
    case "km_per_kg":
      return `${formatNumber(value, ctx, { maximumFractionDigits: 1 })} km/kg`;
  }
}
