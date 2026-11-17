// Marker icons for the live map and the trip replay map, drawn as small HTML snippets
// (Leaflet divIcons) styled by map/layers.css. Any text in them comes from data, so it is
// always HTML-escaped.
import "./layers.css";

import { divIcon, type DivIcon } from "leaflet";

import type { LiveStatus } from "../api/types";
import {
  DESTINATION_COLOR,
  REPLAY_COLOR,
  STOP_COLORS,
  type StopKind,
  VEHICLE_COLORS,
  WAITING_COLOR,
} from "./style";

export function escapeHtml(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

const ARROW = '<path d="M12 2 20 21 12 16.5 4 21Z"/>';

/**
 * An arrow coloured by status with the vehicle's name below. The arrow starts at `headingDeg`;
 * later turns are applied with turnVehicleIcon(), so the icon is not rebuilt every second
 * and the turn can be animated.
 */
export function vehicleIcon(
  name: string,
  status: LiveStatus,
  headingDeg: number,
  suspended = false,
): DivIcon {
  const angle = Math.round(headingDeg);
  return divIcon({
    className: `orrery-vehicle orrery-vehicle--${status}${suspended ? " orrery-suspended" : ""}`,
    html:
      `<svg class="orrery-vehicle__arrow" viewBox="0 0 24 24" aria-hidden="true" ` +
      `data-angle="${angle}" ` +
      `style="transform: rotate(${angle}deg); fill: ${VEHICLE_COLORS[status]}">${ARROW}</svg>` +
      `<span class="orrery-vehicle__label">${escapeHtml(name)}</span>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  });
}

/** The angle to rotate to from `previous` so the arrow turns the short way round. */
export function nextAngle(previous: number, headingDeg: number): number {
  const delta = ((((Math.round(headingDeg) - previous) % 360) + 540) % 360) - 180;
  return previous + delta;
}

/** Point the arrow of a vehicle marker's element along `headingDeg` (the short way round). */
export function turnVehicleIcon(element: HTMLElement | undefined, headingDeg: number): void {
  const arrow = element?.querySelector<SVGElement>(".orrery-vehicle__arrow");
  if (arrow) {
    const angle = nextAngle(Number(arrow.dataset.angle ?? 0), headingDeg);
    arrow.dataset.angle = String(angle);
    arrow.style.transform = `rotate(${angle}deg)`;
  }
}

const STOP_ICONS = new Map<string, DivIcon>();

/** A small dot, square or diamond by call type (cached: 40 stops share 4 icons). */
export function stopIcon(kind: StopKind, suspended = false): DivIcon {
  const key = `${kind}${suspended ? ":suspended" : ""}`;
  let icon = STOP_ICONS.get(key);
  if (!icon) {
    icon = divIcon({
      className: `orrery-stop orrery-stop--${kind}${suspended ? " orrery-suspended" : ""}`,
      html: `<span style="--orrery-color: ${STOP_COLORS[kind]}"></span>`,
      iconSize: [12, 12],
      iconAnchor: [6, 6],
    });
    STOP_ICONS.set(key, icon);
  }
  return icon;
}

const BADGE_ICONS = new Map<string, DivIcon>();

/** A count badge beside a stop: riders waiting (above) or riders going there (below). */
export function badgeIcon(kind: "waiting" | "destination", count: number): DivIcon {
  const key = `${kind}:${count}`;
  let icon = BADGE_ICONS.get(key);
  if (!icon) {
    icon = divIcon({
      className: `orrery-badge orrery-badge--${kind}`,
      html:
        `<span style="background: ${kind === "waiting" ? WAITING_COLOR : DESTINATION_COLOR}">` +
        `${count}</span>`,
      iconSize: [22, 16],
      iconAnchor: kind === "waiting" ? [-4, 20] : [-4, -4],
    });
    BADGE_ICONS.set(key, icon);
  }
  return icon;
}

/** A stop on the trip replay map, labelled with the time the vehicle got there (FR-OPS-08). */
export function replayStopIcon(time: string): DivIcon {
  return divIcon({
    className: "orrery-replay-stop",
    html:
      `<span class="orrery-replay-stop__dot" style="--orrery-color: ${REPLAY_COLOR}"></span>` +
      `<span class="orrery-replay-stop__time">${escapeHtml(time)}</span>`,
    iconSize: [14, 14],
    iconAnchor: [7, 7],
  });
}
