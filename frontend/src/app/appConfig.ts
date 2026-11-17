// The loaded GET /meta/config, shared with every component below <ConfigGate>.
import { createContext, useContext } from "react";

import type { MetaConfig } from "../api/types";

export const AppConfigContext = createContext<MetaConfig | null>(null);

/** Brand, languages, map and provider settings. Only usable inside <ConfigGate>. */
export function useAppConfig(): MetaConfig {
  const config = useContext(AppConfigContext);
  if (!config) {
    throw new Error("useAppConfig() must be used inside <ConfigGate>");
  }
  return config;
}
