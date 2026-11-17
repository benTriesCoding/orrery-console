import { describe, expect, it } from "vitest";

import {
  buildTheme,
  DEFAULT_PRIMARY_COLOR,
  faviconDataUrl,
  setFavicon,
  SIDEBAR_BG,
  TAG_TEXT_COLORS,
  TEXT_COLORS,
} from "./theme";

type Rgb = [number, number, number];

function rgb(color: string, behind: Rgb = [255, 255, 255]): Rgb {
  const hex = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(color);
  if (hex) {
    return [1, 2, 3].map((i) => parseInt(hex[i] as string, 16)) as Rgb;
  }
  const [r, g, b, a] = (/rgba\(([^)]+)\)/.exec(color)?.[1] ?? "").split(",").map(Number);
  const alpha = a ?? 1;
  return [r ?? 0, g ?? 0, b ?? 0].map((c, i) => c * alpha + (behind[i] ?? 0) * (1 - alpha)) as Rgb;
}

function contrast(text: Rgb, background: Rgb): number {
  const lum = (c: Rgb) =>
    c
      .map((v) => v / 255)
      .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
      .reduce((sum, v, i) => sum + v * ([0.2126, 0.7152, 0.0722][i] ?? 0), 0);
  const [high, low] = [lum(text), lum(background)].sort((x, y) => y - x) as [number, number];
  return (high + 0.05) / (low + 0.05);
}

describe("colours meet WCAG AA contrast (4.5:1, NFR-USE-02)", () => {
  const white: Rgb = [255, 255, 255];
  const layout: Rgb = [243, 245, 247]; // colorBgLayout #F3F5F7

  it("secondary and placeholder text on white and on the page background", () => {
    for (const color of Object.values(TEXT_COLORS)) {
      expect(contrast(rgb(color, white), white)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(rgb(color, layout), layout)).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("status tag text on Ant Design's tag backgrounds", () => {
    expect(contrast(rgb(TAG_TEXT_COLORS.success), [246, 255, 237])).toBeGreaterThanOrEqual(4.5);
    expect(contrast(rgb(TAG_TEXT_COLORS.warning), [255, 251, 230])).toBeGreaterThanOrEqual(4.5);
    expect(contrast(rgb(TAG_TEXT_COLORS.error), [255, 242, 240])).toBeGreaterThanOrEqual(4.5);
  });

  it("the default primary colour on white and white on the sidebar", () => {
    expect(contrast(rgb(DEFAULT_PRIMARY_COLOR), white)).toBeGreaterThanOrEqual(4.5);
    expect(contrast(white, rgb(SIDEBAR_BG))).toBeGreaterThanOrEqual(4.5);
  });

  it("is applied by the theme", () => {
    const theme = buildTheme(undefined);
    expect(theme.token?.colorTextDescription).toBe(TEXT_COLORS.secondary);
    expect(theme.token?.colorTextPlaceholder).toBe(TEXT_COLORS.placeholder);
    expect(theme.components?.Tag?.colorSuccess).toBe(TAG_TEXT_COLORS.success);
  });
});

describe("buildTheme", () => {
  it("uses the configured primary colour", () => {
    const theme = buildTheme("#1D4ED8");
    expect(theme.token?.colorPrimary).toBe("#1D4ED8");
    expect(theme.components?.Menu?.darkItemSelectedBg).toBe("#1D4ED8");
  });

  it("falls back to the default colour for a missing or invalid value", () => {
    expect(buildTheme(undefined).token?.colorPrimary).toBe(DEFAULT_PRIMARY_COLOR);
    expect(buildTheme("red").token?.colorPrimary).toBe(DEFAULT_PRIMARY_COLOR);
  });
});

describe("favicon", () => {
  it("draws the brand's first letter in the primary colour", () => {
    const svg = decodeURIComponent(faviconDataUrl("orrery", "#1D4ED8"));
    expect(svg).toContain("fill='#1D4ED8'");
    expect(svg).toContain(">O</text>");
  });

  it("escapes characters that would break the image", () => {
    expect(decodeURIComponent(faviconDataUrl("<brand>", "#1D4ED8"))).toContain(">&lt;</text>");
  });

  it("creates or updates the page's icon link", () => {
    setFavicon("data:image/svg+xml,a");
    setFavicon("data:image/svg+xml,b");
    const links = document.querySelectorAll("link[rel='icon']");
    expect(links).toHaveLength(1);
    expect(links[0]?.getAttribute("href")).toBe("data:image/svg+xml,b");
  });
});
