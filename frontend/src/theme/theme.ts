// Ant Design theme built from the brand settings in GET /meta/config (C-6, NFR-BRAND-01).
// Only the primary colour comes from configuration; the rest is this console's own,
// original look (requirements 14.3): dark sidebar, light content area, white header.
import type { ThemeConfig } from "antd";

/** Used when the configured colour is missing or not a #RRGGBB value (D-007 default). */
export const DEFAULT_PRIMARY_COLOR = "#0F766E";

/** Sidebar background: a deep blue-grey, dark enough for white text (WCAG AA). */
export const SIDEBAR_BG = "#13202B";

/**
 * Colours that differ from Ant Design's defaults so every text meets WCAG 2.1 AA (4.5:1,
 * NFR-USE-02, D-182): secondary text, placeholders, and the text of status tags, which Ant
 * Design draws in its light status colours (green 2.2:1, amber 1.8:1, red 3.0:1).
 */
export const TEXT_COLORS = {
  secondary: "rgba(0, 0, 0, 0.6)", // descriptions, breadcrumbs, help texts (was 0.45)
  placeholder: "rgba(0, 0, 0, 0.55)", // was 0.25
} as const;
export const TAG_TEXT_COLORS = {
  success: "#237804",
  warning: "#AD4E00",
  error: "#A8071A",
} as const;

const HEX_COLOR = /^#[0-9a-fA-F]{6}$/;

/** System fonts only (no font downloads, NFR-PRIV-06), with good Korean fallbacks. */
const FONT_FAMILY = [
  "-apple-system",
  "BlinkMacSystemFont",
  "'Segoe UI'",
  "'Malgun Gothic'",
  "'Apple SD Gothic Neo'",
  "'Noto Sans KR'",
  "Roboto",
  "'Helvetica Neue'",
  "Arial",
  "sans-serif",
].join(", ");

export function isHexColor(value: string | null | undefined): value is string {
  return HEX_COLOR.test(value ?? "");
}

export function buildTheme(primaryColor: string | null | undefined): ThemeConfig {
  const primary = isHexColor(primaryColor) ? primaryColor : DEFAULT_PRIMARY_COLOR;
  return {
    token: {
      colorPrimary: primary,
      colorLink: primary,
      colorInfo: primary,
      fontFamily: FONT_FAMILY,
      borderRadius: 6,
      colorBgLayout: "#F3F5F7",
      colorTextDescription: TEXT_COLORS.secondary,
      colorTextTertiary: TEXT_COLORS.secondary,
      colorTextPlaceholder: TEXT_COLORS.placeholder,
    },
    components: {
      Layout: {
        siderBg: SIDEBAR_BG,
        triggerBg: "#0D1720",
        headerBg: "#FFFFFF",
        headerHeight: 56,
        headerPadding: "0 20px",
      },
      Menu: {
        darkItemBg: SIDEBAR_BG,
        darkSubMenuItemBg: "#0D1720",
        darkItemSelectedBg: primary,
      },
      // Status tags keep their light backgrounds but get darker text (see TAG_TEXT_COLORS).
      Tag: {
        colorSuccess: TAG_TEXT_COLORS.success,
        colorWarning: TAG_TEXT_COLORS.warning,
        colorError: TAG_TEXT_COLORS.error,
      },
    },
  };
}

function escapeXml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

/**
 * A favicon drawn from the brand when no logo is configured: the first letter of the
 * brand name on a rounded square in the primary colour, as an inline SVG data URL
 * (allowed by the CSP's img-src data:, D-038).
 */
export function faviconDataUrl(brandName: string, primaryColor: string | null | undefined): string {
  const color = isHexColor(primaryColor) ? primaryColor : DEFAULT_PRIMARY_COLOR;
  const initial = escapeXml((brandName.trim().charAt(0) || "·").toUpperCase());
  const svg =
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>" +
    `<rect width='64' height='64' rx='14' fill='${color}'/>` +
    "<text x='32' y='44' font-family='Arial, sans-serif' font-size='36' font-weight='700' " +
    `fill='#FFFFFF' text-anchor='middle'>${initial}</text></svg>`;
  return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

/** Point the page's <link rel="icon"> at a new image (creating the tag if needed). */
export function setFavicon(href: string): void {
  let link = document.querySelector<HTMLLinkElement>("link[rel='icon']");
  if (!link) {
    link = document.createElement("link");
    link.rel = "icon";
    document.head.appendChild(link);
  }
  link.href = href;
}
