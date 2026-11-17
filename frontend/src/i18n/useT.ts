// useT(): the translation hook for components. Like react-i18next's useTranslation(), but
// with every namespace loaded, so keys are written as "namespace:key", e.g.
//   const { t } = useT();  t("shell:page.vehicles");  t("errors:kind.network")
// Keys stay type-checked (a misspelt key is a TypeScript error).
import { useTranslation } from "react-i18next";

import { NAMESPACES } from "./resources";

export function useT() {
  return useTranslation(NAMESPACES);
}
