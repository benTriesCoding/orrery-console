// Measurements taken inside the page for the 12.4 checks: text contrast (WCAG 2.1 AA,
// NFR-USE-02), labels cut off by their box (NFR-I18N-10) and "page ready" (NFR-PERF-02).
import { expect, type Page } from "@playwright/test";

export interface ContrastProblem {
  text: string;
  ratio: number;
  needed: number;
  color: string;
  background: string;
}

/**
 * Every visible text on the page whose contrast with what is behind it is below WCAG AA:
 * 4.5:1, or 3:1 for large text (24 px, or 18.66 px bold). Text on images or maps (whose
 * background is not known), inside charts, and in disabled controls (WCAG 1.4.3 exempts
 * "inactive" parts) is not measured.
 */
export function contrastProblems(page: Page): Promise<ContrastProblem[]> {
  return page.evaluate(async () => {
    // Fades and slides (Ant Design animates opacity) end first: text in mid-fade is not
    // what people read. Endless animations (spinners, pulsing markers) are not waited for.
    await Promise.all(
      document
        .getAnimations()
        .filter((animation) => animation.effect?.getTiming().iterations !== Infinity)
        .map((animation) => animation.finished.catch(() => undefined)),
    );
    type Rgba = [number, number, number, number];
    const parse = (value: string): Rgba | null => {
      const match = /rgba?\(([^)]+)\)/.exec(value);
      if (!match?.[1]) {
        return null;
      }
      const parts = match[1]
        .split(/[\s,/]+/)
        .filter(Boolean)
        .map(Number);
      return [parts[0] ?? 0, parts[1] ?? 0, parts[2] ?? 0, parts.length > 3 ? (parts[3] ?? 1) : 1];
    };
    const over = (top: Rgba, bottom: Rgba): Rgba => {
      const alpha = top[3] + bottom[3] * (1 - top[3]);
      const mix = (i: 0 | 1 | 2) =>
        alpha === 0 ? 0 : (top[i] * top[3] + bottom[i] * bottom[3] * (1 - top[3])) / alpha;
      return [mix(0), mix(1), mix(2), alpha];
    };
    const luminance = ([r, g, b]: Rgba) => {
      const channel = (value: number) => {
        const c = value / 255;
        return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
    };
    const skip = [
      ".leaflet-container",
      "svg",
      ".recharts-wrapper",
      "[disabled]",
      "[aria-disabled='true']",
      ".ant-btn-disabled",
      ".ant-select-disabled",
      ".ant-input-disabled",
      ".ant-input-number-disabled",
      ".ant-picker-disabled",
      ".ant-checkbox-wrapper-disabled",
      ".ant-radio-wrapper-disabled",
      ".ant-menu-item-disabled",
      ".ant-pagination-disabled",
      ".ant-segmented-item-disabled",
      ".ant-tabs-tab-disabled",
      ".ant-switch-disabled",
    ].join(",");

    /** What is behind an element: its own and its ancestors' colours, white at the end. */
    const backdrop = (element: Element): Rgba | null => {
      const layers: Rgba[] = [];
      for (let node: Element | null = element; node; node = node.parentElement) {
        const style = getComputedStyle(node);
        if (style.backgroundImage !== "none") {
          return null; // an image or gradient: not measurable here
        }
        const color = parse(style.backgroundColor);
        if (color && color[3] > 0) {
          layers.push(color);
          if (color[3] >= 1) {
            break;
          }
        }
      }
      let result: Rgba = [255, 255, 255, 1];
      for (const layer of layers.reverse()) {
        result = over(layer, result);
      }
      return result;
    };

    const problems: Array<{
      text: string;
      ratio: number;
      needed: number;
      color: string;
      background: string;
    }> = [];
    const seen = new Set<Element>();
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const element = node.parentElement;
      const text = node.textContent?.trim() ?? "";
      if (!element || !text || seen.has(element) || element.closest(skip)) {
        continue;
      }
      seen.add(element);
      const box = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      if (box.width === 0 || box.height === 0 || style.visibility === "hidden") {
        continue;
      }
      let opacity = 1;
      for (let up: Element | null = element; up; up = up.parentElement) {
        opacity *= Number(getComputedStyle(up).opacity);
      }
      if (opacity < 0.05) {
        continue; // not shown
      }
      const background = backdrop(element);
      const color = parse(style.color);
      if (!background || !color) {
        continue;
      }
      const shown = over([color[0], color[1], color[2], color[3] * opacity], background);
      const [lighter, darker] = [luminance(shown), luminance(background)].sort((a, b) => b - a);
      const ratio = ((lighter ?? 0) + 0.05) / ((darker ?? 0) + 0.05);
      const size = parseFloat(style.fontSize);
      const bold = Number(style.fontWeight) >= 700;
      const needed = size >= 24 || (bold && size >= 18.66) ? 3 : 4.5;
      if (ratio < needed - 0.005) {
        problems.push({
          text: text.slice(0, 60),
          ratio: Math.round(ratio * 100) / 100,
          needed,
          color: style.color,
          background: `rgb(${background.slice(0, 3).map(Math.round).join(", ")})`,
        });
      }
    }
    return problems;
  });
}

/** The problems grouped by colour pair: "<color> on <background> (ratio, needed)" -> texts. */
export function byColourPair(problems: ContrastProblem[]): Record<string, string[]> {
  const groups: Record<string, string[]> = {};
  for (const problem of problems) {
    const key = `${problem.color} on ${problem.background} (${problem.ratio}:1, needs ${problem.needed}:1)`;
    const texts = (groups[key] ??= []);
    if (!texts.includes(problem.text) && texts.length < 5) {
      texts.push(problem.text);
    }
  }
  return groups;
}

export interface ClippedLabel {
  kind: string;
  text: string;
}

/**
 * Key labels whose text does not fit their box and is cut off or hidden: sidebar entries,
 * page titles, breadcrumbs, column headers, buttons, tabs, form and filter labels, header
 * controls. Tabs moved into Ant Design's "more" menu count as cut off too.
 */
export function clippedLabels(page: Page): Promise<ClippedLabel[]> {
  return page.evaluate(() => {
    const kinds: Record<string, string> = {
      "sidebar entry": ".ant-menu-title-content",
      "page title": "h4.ant-typography",
      breadcrumb: ".ant-breadcrumb-link",
      "column header": ".ant-table-thead th",
      button: ".ant-btn > span:not(.anticon)",
      tab: ".ant-tabs-tab-btn",
      "form label": ".ant-form-item-label > label",
      "segmented option": ".ant-segmented-item-label",
    };
    const found: Array<{ kind: string; text: string }> = [];
    for (const [kind, selector] of Object.entries(kinds)) {
      for (const element of document.querySelectorAll<HTMLElement>(selector)) {
        const box = element.getBoundingClientRect();
        if (box.width === 0 || box.height === 0 || element.closest(".ant-tabs-dropdown")) {
          continue;
        }
        const overflowX = element.scrollWidth > element.clientWidth + 1;
        const overflowY = element.scrollHeight > element.clientHeight + 1;
        const style = getComputedStyle(element);
        const hides =
          style.overflow !== "visible" ||
          style.textOverflow === "ellipsis" ||
          [...ancestors(element)].some((up) => getComputedStyle(up).overflow !== "visible");
        if ((overflowX || overflowY) && hides) {
          found.push({ kind, text: element.innerText.trim().slice(0, 80) });
        }
      }
    }
    for (const more of document.querySelectorAll<HTMLElement>(".ant-tabs-nav-more")) {
      if (getComputedStyle(more).visibility !== "hidden" && more.offsetWidth > 0) {
        found.push({ kind: "tab", text: "(tabs moved into the More menu)" });
      }
    }
    return found;

    function* ancestors(element: HTMLElement) {
      // Only the label's own small containers: the cell, button or tab it sits in.
      let up = element.parentElement;
      for (let depth = 0; up && depth < 2; depth += 1, up = up.parentElement) {
        yield up;
      }
    }
  });
}

/** Wait until a page shows its title and no loading spinner is left. */
export async function waitUntilReady(page: Page, title: string): Promise<void> {
  await expect(page.getByRole("heading", { name: title }).first()).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".ant-spin-spinning, .ant-skeleton-active")).toHaveCount(0, {
    timeout: 30_000,
  });
}
