// EN / 한국어 switch (FR-SHELL-03). Lists the languages the backend supports (/meta/config)
// that the UI has translations for. By default it only switches the UI; the header passes
// onChange to also save the choice to the user's account (3.8).
import { Segmented } from "antd";

import { useAppConfig } from "../app/appConfig";
import { applyLocale } from "../i18n";
import { isSupportedLocale, type Locale } from "../i18n/resources";
import { useT } from "../i18n/useT";

interface LanguageSwitcherProps {
  onChange?: (locale: Locale) => void;
}

export function LanguageSwitcher({ onChange = applyLocale }: LanguageSwitcherProps) {
  const { t, i18n } = useT();
  const { locales } = useAppConfig();
  const options = locales.supported
    .filter(isSupportedLocale)
    .map((locale) => ({ value: locale, label: t(`shell:language.${locale}`) }));

  return (
    <div role="group" aria-label={t("shell:header.language")}>
      <Segmented<Locale>
        size="small"
        options={options}
        value={isSupportedLocale(i18n.language) ? i18n.language : undefined}
        onChange={onChange}
      />
    </div>
  );
}
