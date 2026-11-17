// The trip replay's playback clock (FR-OPS-09): a playhead inside the window that runs at
// 1x-16x while playing (1x is real time), can be moved, and stops at the end of the window.
// Playing again from the end starts over at the beginning.
import { useCallback, useEffect, useState } from "react";

import { advancePlayhead, type PlaybackSpeed } from "./replay";

/** How often the playhead moves while playing. */
export const TICK_MS = 200;

export interface Playback {
  /** The playhead, epoch milliseconds. */
  at: number;
  playing: boolean;
  speed: PlaybackSpeed;
  play: () => void;
  pause: () => void;
  /** Move the playhead (kept inside the window); playing goes on from there. */
  seek: (at: number) => void;
  setSpeed: (speed: PlaybackSpeed) => void;
}

export function usePlayback(startMs: number, endMs: number): Playback {
  const [at, setAt] = useState(startMs);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<PlaybackSpeed>(1);

  // One step at a time: each step moves the playhead by the real time since it was planned,
  // and the next step is planned from the new playhead (so a seek while playing goes on from
  // there). The step that reaches the end stops the playback.
  useEffect(() => {
    if (!playing) {
      return undefined;
    }
    const planned = Date.now();
    const timer = setTimeout(() => {
      const next = advancePlayhead(at, Date.now() - planned, speed, endMs);
      setAt(next);
      if (next >= endMs) {
        setPlaying(false);
      }
    }, TICK_MS);
    return () => clearTimeout(timer);
  }, [playing, at, speed, endMs]);

  const play = useCallback(() => {
    setAt((current) => (current >= endMs ? startMs : current));
    setPlaying(true);
  }, [startMs, endMs]);
  const pause = useCallback(() => setPlaying(false), []);
  const seek = useCallback(
    (moment: number) => setAt(Math.min(endMs, Math.max(startMs, moment))),
    [startMs, endMs],
  );

  return { at, playing, speed, play, pause, seek, setSpeed };
}
