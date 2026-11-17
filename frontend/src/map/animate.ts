// Smooth movement of vehicle markers (FR-DASH-03): positions arrive about once a second, and
// the marker glides from where it is drawn now to the new position instead of jumping.
// It moves the Leaflet marker directly on each animation frame, so React does not re-render
// 60 times a second. Users who ask their system for reduced motion get plain jumps.
import type { LatLngTuple } from "./derive";

export const MOVE_MS = 900; // a little under the 1 s between position updates

export interface MovableMarker {
  getLatLng(): { lat: number; lng: number };
  setLatLng(position: LatLngTuple): unknown;
}

/** Ease-in-out between two positions; t runs from 0 to 1. */
export function between(from: LatLngTuple, to: LatLngTuple, t: number): LatLngTuple {
  const eased = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2;
  return [from[0] + (to[0] - from[0]) * eased, from[1] + (to[1] - from[1]) * eased];
}

/** True when the user asked their system for reduced motion (then the map jumps, never glides). */
export function prefersReducedMotion(): boolean {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
}

/** Glide `marker` to `to` over `durationMs`. Returns a function that stops the glide. */
export function glideTo(marker: MovableMarker, to: LatLngTuple, durationMs = MOVE_MS): () => void {
  const current = marker.getLatLng();
  const from: LatLngTuple = [current.lat, current.lng];
  if ((from[0] === to[0] && from[1] === to[1]) || durationMs <= 0 || prefersReducedMotion()) {
    marker.setLatLng(to);
    return () => undefined;
  }
  let frame = 0;
  let start: number | null = null;
  const step = (now: number) => {
    start ??= now;
    const t = Math.min(1, (now - start) / durationMs);
    marker.setLatLng(between(from, to, t));
    if (t < 1) {
      frame = requestAnimationFrame(step);
    }
  };
  frame = requestAnimationFrame(step);
  return () => cancelAnimationFrame(frame);
}
