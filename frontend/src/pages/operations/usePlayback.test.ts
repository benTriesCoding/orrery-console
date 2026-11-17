// The playback clock: it runs at the chosen speed while playing, stops at the end of the
// window, starts over when played again, and keeps a seek inside the window.
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { TICK_MS, usePlayback } from "./usePlayback";

const START = Date.parse("2026-10-05T00:30:00Z");
const END = Date.parse("2026-10-05T01:00:00Z");

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

/** Let `ms` of real time pass, one playback step at a time (each step plans the next). */
function wait(ms: number) {
  for (let passed = 0; passed < ms; passed += TICK_MS) {
    act(() => vi.advanceTimersByTime(TICK_MS));
  }
}

describe("usePlayback", () => {
  it("runs at the chosen speed while playing and stands still when paused", () => {
    const { result } = renderHook(() => usePlayback(START, END));

    act(() => result.current.play());
    wait(1000);
    expect(result.current.at).toBe(START + 1000);

    act(() => result.current.setSpeed(16));
    wait(1000);
    expect(result.current.at).toBe(START + 17_000);

    act(() => result.current.pause());
    wait(5000);
    expect(result.current.at).toBe(START + 17_000);
    expect(result.current.playing).toBe(false);
  });

  it("stops at the end and starts over when played again", () => {
    const { result } = renderHook(() => usePlayback(START, END));

    act(() => result.current.seek(END - 2000));
    act(() => result.current.setSpeed(4));
    act(() => result.current.play());
    wait(1000);
    expect(result.current.at).toBe(END);
    expect(result.current.playing).toBe(false);

    act(() => result.current.play());
    expect(result.current.at).toBe(START);
    expect(result.current.playing).toBe(true);
  });

  it("keeps a seek inside the window", () => {
    const { result } = renderHook(() => usePlayback(START, END));

    act(() => result.current.seek(START - 60_000));
    expect(result.current.at).toBe(START);
    act(() => result.current.seek(END + 60_000));
    expect(result.current.at).toBe(END);
  });
});
