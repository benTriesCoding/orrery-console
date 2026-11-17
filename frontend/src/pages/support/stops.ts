// Stop labels for the Customer center pages: "DJ12 · Science Park North" in the UI language,
// else the region's default language (FR-MAP-09).
import type { Stop } from "../../api/types";
import { EMPTY_VALUE } from "../../format";
import { localizedText } from "../../i18n/localized";

export function stopLabel(
  stops: readonly Stop[] | undefined,
  id: string | null | undefined,
  locale: string,
  fallbackLocale: string,
): string {
  const stop = stops?.find((item) => item.id === id);
  return stop ? `${stop.code} · ${localizedText(stop.name, locale, fallbackLocale)}` : EMPTY_VALUE;
}
