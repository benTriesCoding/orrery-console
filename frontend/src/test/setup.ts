// Runs before every test file (vite.config.ts -> test.setupFiles).
// Most tests run in jsdom (a simulated browser); script tests run in plain Node
// ("// @vitest-environment node"), where there is no window.
import "@testing-library/jest-dom/vitest"; // adds matchers such as toBeInTheDocument()
import { cleanup, configure } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";

import { installFakeWebSocket } from "./live";

// findBy... and waitFor wait up to 1 s by default; the whole app (config, session, regions,
// sidebar) can need longer on a slow computer, so they wait up to 10 s.
configure({ asyncUtilTimeout: 10_000 });

// Remove whatever the previous test rendered, so tests never see each other's output.
afterEach(() => {
  cleanup();
});

// No test may open a real WebSocket: the live dashboard connects as soon as it is shown, and
// most whole-app tests land on it. Tests drive FakeWebSocket by hand (test/live.ts).
beforeEach(() => {
  installFakeWebSocket();
});

// jsdom has no ResizeObserver, but the charts' containers (Recharts) use one to follow their
// size. This stand-in never reports a size, so charts draw nothing in tests: tests read their
// legends, captions and table views instead.
if (typeof window !== "undefined" && typeof window.ResizeObserver === "undefined") {
  Object.defineProperty(window, "ResizeObserver", {
    writable: true,
    value: class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  });
}

// jsdom has no window.matchMedia, but Ant Design's responsive components call it.
// This stand-in always answers "the media query does not match".
if (typeof window !== "undefined") {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string): MediaQueryList => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => undefined,
      removeListener: () => undefined,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      dispatchEvent: () => false,
    }),
  });
}

// jsdom does no layout, but the rich-text editor (ProseMirror) measures the selection to keep
// it in view. These stand-ins answer "no size, at the top left", which ProseMirror accepts.
if (typeof window !== "undefined") {
  const emptyRect = (): DOMRect => new DOMRect(0, 0, 0, 0);
  const emptyRects = (): DOMRectList => {
    const list: DOMRect[] = [];
    return Object.assign(list, {
      item: (index: number) => list[index] ?? null,
    }) as unknown as DOMRectList;
  };
  Range.prototype.getBoundingClientRect ??= emptyRect;
  Range.prototype.getClientRects ??= emptyRects;
  document.elementFromPoint ??= () => null;
}
