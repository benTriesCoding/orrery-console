// Makes translation keys type-checked: t("shell:page.vehicles") compiles, a misspelt key is
// a TypeScript error. English is the reference; the key-parity check keeps Korean in step.
import "i18next";

import type { resources } from "./resources";

declare module "i18next" {
  interface CustomTypeOptions {
    defaultNS: "common";
    resources: (typeof resources)["en"];
  }
}
