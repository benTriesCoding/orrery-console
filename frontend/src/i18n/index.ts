// i18next setup: translations with ICU message format (plurals, numbers, variables), e.g.
//   "{count, plural, one {# item} other {# items}}"  ->  t("common:table.total", { count: 3 })
// Importing this module once (main.tsx does) initialises it; components then use
// useTranslation() from react-i18next and re-render when the language changes.
import "dayjs/locale/ko"; // Korean month and weekday names for dayjs (Ant Design date pickers)

import dayjs from "dayjs";
import i18n from "i18next";
import ICU from "i18next-icu";
import { initReactI18next } from "react-i18next";

import { apiSession } from "../api/session";
import { lengthenAll } from "./longTexts";
import {
  FALLBACK_LOCALE,
  isSupportedLocale,
  type Locale,
  NAMESPACES,
  resources,
  SUPPORTED_LOCALES,
} from "./resources";

void i18n
  .use(ICU)
  .use(initReactI18next)
  .init({
    // A layout-check build makes every text 40 % longer (NFR-I18N-10, see longTexts.ts).
    resources: import.meta.env.VITE_LONG_TEXTS === "true" ? lengthenAll(resources) : resources,
    lng: FALLBACK_LOCALE, // replaced by the configured or the user's language (3.6, 3.7)
    fallbackLng: FALLBACK_LOCALE,
    supportedLngs: [...SUPPORTED_LOCALES],
    ns: [...NAMESPACES],
    defaultNS: "common",
    interpolation: { escapeValue: false }, // React already escapes text it renders
    initAsync: false, // resources are bundled, so start synchronously
    showSupportNotice: false, // no promotional console message from the library
  });

/**
 * Switch the whole UI to a language: translations, date-picker texts (dayjs), the
 * <html lang> attribute (screen readers, fonts) and the Accept-Language header for
 * server-made text. Unsupported values fall back to English. Returns the language used.
 */
export function applyLocale(locale: string | null | undefined): Locale {
  const next = isSupportedLocale(locale) ? locale : FALLBACK_LOCALE;
  void i18n.changeLanguage(next);
  dayjs.locale(next);
  apiSession.setLocale(next);
  document.documentElement.lang = next;
  return next;
}

/** The language the UI shows right now. */
export function currentLocale(): Locale {
  return isSupportedLocale(i18n.language) ? i18n.language : FALLBACK_LOCALE;
}

export { i18n };
