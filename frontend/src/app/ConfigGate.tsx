// Loads GET /meta/config before anything else is drawn, then:
// - themes Ant Design with the configured primary colour (NFR-BRAND-01),
// - sets the page title and favicon from the brand (logo, or a generated icon),
// - switches to the configured default language once (the user's own language,
//   once known after login, takes over in 3.7),
// - gives Ant Design and dayjs the current language (dates in pickers, built-in texts),
//   and our own "No data" for Ant Design's empty tables and lists.
// While loading it shows a spinner; if the backend cannot be reached, an error with Retry.
import { App as AntApp, ConfigProvider } from "antd";
import enUS from "antd/locale/en_US";
import koKR from "antd/locale/ko_KR";
import { type ReactNode, useEffect, useRef } from "react";

import { useMetaConfig } from "../api/queries";
import { EmptyState } from "../components/states/EmptyState";
import { ErrorState } from "../components/states/ErrorState";
import { LoadingState } from "../components/states/LoadingState";
import { applyLocale } from "../i18n";
import { FALLBACK_LOCALE, isSupportedLocale, type Locale } from "../i18n/resources";
import { useT } from "../i18n/useT";
import { buildTheme, faviconDataUrl, setFavicon } from "../theme/theme";
import { AppConfigContext } from "./appConfig";

const ANTD_LOCALES = { en: enUS, ko: koKR } satisfies Record<Locale, unknown>;

export function ConfigGate({ children }: { children: ReactNode }) {
  const config = useMetaConfig();
  const { i18n } = useT();
  const locale: Locale = isSupportedLocale(i18n.language) ? i18n.language : FALLBACK_LOCALE;
  const defaultLocaleApplied = useRef(false);

  const brand = config.data?.brand;
  const defaultLocale = config.data?.locales.default;

  useEffect(() => {
    if (defaultLocale && !defaultLocaleApplied.current) {
      defaultLocaleApplied.current = true;
      applyLocale(defaultLocale);
    }
  }, [defaultLocale]);

  useEffect(() => {
    if (brand) {
      document.title = brand.name;
      setFavicon(brand.logo_url ?? faviconDataUrl(brand.name, brand.primary_color));
    }
  }, [brand]);

  let content: ReactNode;
  if (config.data) {
    content = <AppConfigContext.Provider value={config.data}>{children}</AppConfigContext.Provider>;
  } else if (config.isError) {
    content = <ErrorState fullPage error={config.error} onRetry={() => void config.refetch()} />;
  } else {
    content = <LoadingState fullPage />;
  }

  return (
    <ConfigProvider
      theme={buildTheme(brand?.primary_color)}
      locale={ANTD_LOCALES[locale]}
      renderEmpty={() => <EmptyState />}
    >
      <AntApp>{content}</AntApp>
    </ConfigProvider>
  );
}
