// The map adapter (requirements 4.1): the one place that knows where map tiles come from and how a
// region's map starts. Pages and layers never name a tile server; changing MAP_TILE_URL /
// MAP_ATTRIBUTION in the backend's .env (served by GET /meta/config) changes every map.
// The Content-Security-Policy already allows images from that tile host (D-038).
import type { MetaConfig, Region } from "../api/types";

export interface TileSource {
  /** URL template, e.g. https://tile.openstreetmap.org/{z}/{x}/{y}.png */
  url: string;
  /** Credit line the tile provider requires, shown in the map's corner (may contain HTML). */
  attribution: string;
}

export interface MapViewport {
  center: [lat: number, lng: number];
  zoom: number;
}

/** Zoom levels the standard tile servers provide. */
export const MIN_ZOOM = 3;
export const MAX_ZOOM = 19;

export function tileSourceFrom(config: MetaConfig): TileSource {
  return { url: config.map.tile_url, attribution: config.map.attribution };
}

/** Where a region's map opens: its configured centre and zoom (kept within MIN/MAX_ZOOM). */
export function regionViewport(region: Region): MapViewport {
  const zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round(region.map_zoom)));
  return { center: [region.map_center.lat, region.map_center.lng], zoom };
}
