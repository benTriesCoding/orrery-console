// All UI text, bundled into the app (no extra downloads). One JSON file per language and
// namespace: i18n/locales/<lang>/<namespace>.json (NFR-I18N-01). Keys are English and
// nested by module.page.element, e.g. "shell:page.vehicles" or "errors:kind.network".
// A new namespace is added here and as a file in every language folder; the key-parity
// check (npm run i18n:check) fails if a language is missing a file or a key (NFR-I18N-02).
import enAccounts from "./locales/en/accounts.json";
import enAdmin from "./locales/en/admin.json";
import enAuth from "./locales/en/auth.json";
import enCommon from "./locales/en/common.json";
import enContent from "./locales/en/content.json";
import enDashboard from "./locales/en/dashboard.json";
import enErrors from "./locales/en/errors.json";
import enFleet from "./locales/en/fleet.json";
import enList from "./locales/en/list.json";
import enMap from "./locales/en/map.json";
import enOperations from "./locales/en/operations.json";
import enPassengers from "./locales/en/passengers.json";
import enShell from "./locales/en/shell.json";
import enStatistics from "./locales/en/statistics.json";
import enSupport from "./locales/en/support.json";
import koAccounts from "./locales/ko/accounts.json";
import koAdmin from "./locales/ko/admin.json";
import koAuth from "./locales/ko/auth.json";
import koCommon from "./locales/ko/common.json";
import koContent from "./locales/ko/content.json";
import koDashboard from "./locales/ko/dashboard.json";
import koErrors from "./locales/ko/errors.json";
import koFleet from "./locales/ko/fleet.json";
import koList from "./locales/ko/list.json";
import koMap from "./locales/ko/map.json";
import koOperations from "./locales/ko/operations.json";
import koPassengers from "./locales/ko/passengers.json";
import koShell from "./locales/ko/shell.json";
import koStatistics from "./locales/ko/statistics.json";
import koSupport from "./locales/ko/support.json";

export const SUPPORTED_LOCALES = ["en", "ko"] as const;
export type Locale = (typeof SUPPORTED_LOCALES)[number];
export const FALLBACK_LOCALE: Locale = "en";

export const NAMESPACES = [
  "common",
  "shell",
  "auth",
  "errors",
  "dashboard",
  "list",
  "fleet",
  "operations",
  "statistics",
  "map",
  "passengers",
  "support",
  "accounts",
  "content",
  "admin",
] as const;

export const resources = {
  en: {
    common: enCommon,
    shell: enShell,
    auth: enAuth,
    errors: enErrors,
    dashboard: enDashboard,
    list: enList,
    fleet: enFleet,
    operations: enOperations,
    statistics: enStatistics,
    map: enMap,
    passengers: enPassengers,
    support: enSupport,
    accounts: enAccounts,
    content: enContent,
    admin: enAdmin,
  },
  ko: {
    common: koCommon,
    shell: koShell,
    auth: koAuth,
    errors: koErrors,
    dashboard: koDashboard,
    list: koList,
    fleet: koFleet,
    operations: koOperations,
    statistics: koStatistics,
    map: koMap,
    passengers: koPassengers,
    support: koSupport,
    accounts: koAccounts,
    content: koContent,
    admin: koAdmin,
  },
} as const;

export function isSupportedLocale(value: string | null | undefined): value is Locale {
  return (SUPPORTED_LOCALES as readonly string[]).includes(value ?? "");
}
