// Names stored in several languages, e.g. a region's {"ko": "대전 데모", "en": "Daejeon Demo"}
// (requirements 5.1). Shown in the user's language, else the given fallback language (usually the
// region's default, FR-MAP-09), else whichever language exists.
export function localizedText(
  text: Record<string, string> | null | undefined,
  locale: string,
  fallbackLocale?: string,
): string {
  if (!text) {
    return "";
  }
  return (
    text[locale] ??
    (fallbackLocale ? text[fallbackLocale] : undefined) ??
    Object.values(text)[0] ??
    ""
  );
}
