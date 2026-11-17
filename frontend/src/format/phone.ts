// Phone numbers with libphonenumber (NFR-I18N-06), using the region's country as the default.
// Numbers from the region's own country are shown in national format ("010-1234-5678"),
// others internationally ("+1 415 555 2671"). Masked values from the API ("010-****-1234",
// NFR-PRIV-02) are not phone numbers to the parser and are shown exactly as received.
import {
  type CountryCode,
  isSupportedCountry,
  parsePhoneNumberFromString,
} from "libphonenumber-js";

import { EMPTY_VALUE, type FormatContext } from "./context";

function defaultCountry(ctx: FormatContext): CountryCode | undefined {
  return isSupportedCountry(ctx.country) ? ctx.country : undefined;
}

export function formatPhone(raw: string | null | undefined, ctx: FormatContext): string {
  if (!raw) {
    return EMPTY_VALUE;
  }
  const phone = parsePhoneNumberFromString(raw, defaultCountry(ctx));
  if (!phone || !phone.isPossible()) {
    return raw;
  }
  return phone.country === ctx.country ? phone.formatNational() : phone.formatInternational();
}

/** True if the text is a valid phone number for the region (for form validation). */
export function isValidPhone(raw: string | null | undefined, ctx: FormatContext): boolean {
  if (!raw) {
    return false;
  }
  return parsePhoneNumberFromString(raw, defaultCountry(ctx))?.isValid() ?? false;
}
