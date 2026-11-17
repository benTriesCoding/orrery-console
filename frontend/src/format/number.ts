// Numbers, percentages and money in the user's language (NFR-I18N-03).
// Money arrives in minor units (requirements 5.1): 12500 KRW = ₩12,500; 1250 USD cents = $12.50.
import { EMPTY_VALUE, type FormatContext } from "./context";
import { numberFormat } from "./intlCache";

function isNumber(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

export function formatNumber(
  value: number | null | undefined,
  ctx: FormatContext,
  options: Intl.NumberFormatOptions = {},
): string {
  return isNumber(value) ? numberFormat(ctx.locale, options).format(value) : EMPTY_VALUE;
}

/** A ratio as a percentage: 0.123 -> "12.3%". */
export function formatPercent(
  ratio: number | null | undefined,
  ctx: FormatContext,
  maximumFractionDigits = 1,
): string {
  return formatNumber(ratio, ctx, { style: "percent", maximumFractionDigits });
}

/** Money given in minor units of the region's currency. */
export function formatCurrency(minorUnits: number | null | undefined, ctx: FormatContext): string {
  if (!isNumber(minorUnits)) {
    return EMPTY_VALUE;
  }
  const format = numberFormat(ctx.locale, { style: "currency", currency: ctx.currency });
  const digits = format.resolvedOptions().maximumFractionDigits ?? 0;
  return format.format(minorUnits / 10 ** digits);
}
