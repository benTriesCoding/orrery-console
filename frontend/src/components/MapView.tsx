// The base map every map page uses (FR-DASH-01, FR-OPS-05): tiles from the configured source,
// opening on the current region. Layers (stops, vehicles, routes...) are passed as children.
// When the region changes, the map moves to the new region's centre and zoom. When the map's
// box changes size (panels, banners, window), Leaflet is told, so centring stays exact.
// Pages that steer the map from outside it (search, Track) receive the Leaflet map via onMap.
import "leaflet/dist/leaflet.css";

import type { Map as LeafletMap } from "leaflet";
import { type ReactNode, useEffect } from "react";
import { MapContainer, TileLayer, useMap } from "react-leaflet";

import { useAppConfig } from "../app/appConfig";
import { type MapViewport, MAX_ZOOM, MIN_ZOOM, tileSourceFrom } from "../map/adapter";

// The site sends Referrer-Policy: same-origin (D-038), so tile requests would carry no
// Referer, and OpenStreetMap's tile servers block those ("Access blocked"). Tiles alone
// send the site's origin (never the page's path) to the tile host (D-118).
const TILE_REFERRER_POLICY = "strict-origin-when-cross-origin";

/** MapContainer only reads center/zoom once; this moves the map when they change later. */
function FollowViewport({ viewport }: { viewport: MapViewport }) {
  const map = useMap();
  const [lat, lng] = viewport.center;
  useEffect(() => {
    map.setView([lat, lng], viewport.zoom);
  }, [map, lat, lng, viewport.zoom]);
  return null;
}

/** Leaflet only notices window resizes; this also catches layout changes around the map. */
function FollowContainerSize() {
  const map = useMap();
  useEffect(() => {
    if (typeof ResizeObserver === "undefined") {
      return undefined; // test environment
    }
    const observer = new ResizeObserver(() => map.invalidateSize({ pan: false }));
    observer.observe(map.getContainer());
    return () => observer.disconnect();
  }, [map]);
  return null;
}

interface MapViewProps {
  viewport: MapViewport;
  /** Accessible name of the map, e.g. "Live map". */
  label: string;
  /** Called with the Leaflet map once it exists (and with null when it goes away). */
  onMap?: (map: LeafletMap | null) => void;
  children?: ReactNode;
}

export function MapView({ viewport, label, onMap, children }: MapViewProps) {
  const config = useAppConfig();
  const tiles = tileSourceFrom(config);

  return (
    <div role="region" aria-label={label} style={{ height: "100%" }}>
      <MapContainer
        ref={onMap}
        center={viewport.center}
        zoom={viewport.zoom}
        minZoom={MIN_ZOOM}
        maxZoom={MAX_ZOOM}
        style={{ height: "100%", width: "100%", borderRadius: 8 }}
      >
        <TileLayer
          url={tiles.url}
          attribution={tiles.attribution}
          maxZoom={MAX_ZOOM}
          referrerPolicy={TILE_REFERRER_POLICY}
        />
        <FollowViewport viewport={viewport} />
        <FollowContainerSize />
        {children}
      </MapContainer>
    </div>
  );
}
