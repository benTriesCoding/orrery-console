// Test helpers for the formatters.
import type { FormatContext } from "../format";

/** The demo region (Daejeon), English UI. */
export const DJ_EN: FormatContext = {
  locale: "en",
  timeZone: "Asia/Seoul",
  distanceUnit: "km",
  currency: "KRW",
  country: "KR",
};

/** The demo region, Korean UI. */
export const DJ_KO: FormatContext = { ...DJ_EN, locale: "ko" };

/** A hypothetical US region (requirements 11.2 expansion target): miles, USD, Pacific time. */
export const US_EN: FormatContext = {
  locale: "en",
  timeZone: "America/Los_Angeles",
  distanceUnit: "mi",
  currency: "USD",
  country: "US",
};

/**
 * Intl puts special spaces in some output (U+00A0 no-break, U+202F narrow no-break, e.g.
 * before "AM" or "km"), and which one depends on the browser/Node ICU version.
 * Tests compare text with all of them turned into ordinary spaces.
 */
export function norm(text: string): string {
  return text.replace(/[\u00a0\u202f]/g, " ");
}
