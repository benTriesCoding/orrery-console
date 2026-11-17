// What every formatter needs to know: the UI language plus the settings of the region whose
// data is shown (requirements 11). Dates use the REGION's timezone, never the browser's (NFR-I18N-04);
// distances use the region's unit (NFR-I18N-05); phone numbers its country (NFR-I18N-06).
import type { Region, Schemas } from "../api/types";

export type DistanceUnit = Schemas["DistanceUnit"];

export interface FormatContext {
  /** UI language, e.g. "en" or "ko" (decides words, digit grouping, date order). */
  locale: string;
  /** IANA timezone of the region, e.g. "Asia/Seoul". */
  timeZone: string;
  distanceUnit: DistanceUnit;
  /** ISO 4217 currency code, e.g. "KRW". */
  currency: string;
  /** ISO 3166-1 country code, e.g. "KR" (default country for phone numbers). */
  country: string;
}

/** Shown for a missing or unreadable value. A symbol, not a word, so it needs no translation. */
export const EMPTY_VALUE = "–";

export function formatContextFor(
  region: Pick<Region, "timezone" | "distance_unit" | "currency" | "country_code">,
  locale: string,
): FormatContext {
  return {
    locale,
    timeZone: region.timezone,
    distanceUnit: region.distance_unit,
    currency: region.currency,
    country: region.country_code,
  };
}
