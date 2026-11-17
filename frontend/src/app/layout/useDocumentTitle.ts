// Sets the browser tab title to "Title · Brand" while a page is shown.
import { useEffect } from "react";

import { useAppConfig } from "../appConfig";

export function useDocumentTitle(title: string) {
  const { brand } = useAppConfig();
  useEffect(() => {
    document.title = `${title} · ${brand.name}`;
  }, [title, brand.name]);
}
