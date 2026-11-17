// Draw and edit one polygon outline on a map (FR-MAP-03), with plain Leaflet markers (no
// drawing library):
// - a click on the map adds a corner after the last one;
// - a corner is a square handle: drag it to move it; right-click it, or focus it (Tab) and
//   press Delete or Backspace, to remove it;
// - a round handle sits halfway along each side: click or drag it to add a corner there.
// The outline is a list of [lng, lat] positions (GeoJSON order) without the closing one.
// Disabled, it only draws the outline.
import "./layers.css";

import { divIcon, type LeafletMouseEvent, type Marker as LeafletMarker } from "leaflet";
import { useEffect, useMemo, useRef } from "react";
import { Marker, Polygon, Polyline, useMapEvents } from "react-leaflet";

import { type LatLngTuple } from "./derive";
import { insertCorner, midpoints, moveCorner, type Outline, removeCorner, round } from "./outline";

const EDIT_COLOR = "#0F766E";

const cornerIcon = divIcon({
  className: "orrery-corner",
  html: "<span></span>",
  iconSize: [14, 14],
  iconAnchor: [7, 7],
});
const midpointIcon = divIcon({
  className: "orrery-midpoint",
  html: "<span></span>",
  iconSize: [12, 12],
  iconAnchor: [6, 6],
});

function toLatLng([lng = 0, lat = 0]: number[]): LatLngTuple {
  return [lat, lng];
}

function fromEvent(event: { latlng: { lat: number; lng: number } }): number[] {
  return [round(event.latlng.lng), round(event.latlng.lat)];
}

/** Adds a corner where the map is clicked (not on a handle). */
function AddOnClick({ onAdd }: { onAdd: (position: number[]) => void }) {
  useMapEvents({ click: (event: LeafletMouseEvent) => onAdd(fromEvent(event)) });
  return null;
}

interface CornerProps {
  position: number[];
  label: string;
  onMove: (position: number[]) => void;
  onRemove: () => void;
}

/** One corner handle: drag to move; right-click, or Delete / Backspace when focused, to remove. */
function Corner({ position, label, onMove, onRemove }: CornerProps) {
  const marker = useRef<LeafletMarker>(null);
  const remove = useRef(onRemove);
  useEffect(() => {
    remove.current = onRemove;
  }, [onRemove]);
  useEffect(() => {
    const element = marker.current?.getElement();
    if (!element) {
      return undefined;
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Delete" || event.key === "Backspace") {
        event.preventDefault();
        remove.current();
      }
    };
    element.addEventListener("keydown", onKey);
    return () => element.removeEventListener("keydown", onKey);
  }, []);
  return (
    <Marker
      ref={marker}
      position={toLatLng(position)}
      icon={cornerIcon}
      draggable
      keyboard
      title={label}
      alt={label}
      eventHandlers={{
        dragend: (event) => {
          const { lat, lng } = (event.target as LeafletMarker).getLatLng();
          onMove([round(lng), round(lat)]);
        },
        contextmenu: () => onRemove(),
      }}
    />
  );
}

interface PolygonEditorProps {
  outline: Outline;
  onChange: (outline: Outline) => void;
  disabled?: boolean;
  /** Accessible name of corner n (from 1), e.g. "Corner 3". */
  cornerLabel: (n: number) => string;
  /** Accessible name of the handle that adds a corner after corner n. */
  midpointLabel: (n: number) => string;
}

export function PolygonEditor({
  outline,
  onChange,
  disabled = false,
  cornerLabel,
  midpointLabel,
}: PolygonEditorProps) {
  const positions = useMemo(() => outline.map(toLatLng), [outline]);
  const style = { color: EDIT_COLOR, weight: 2, fillColor: EDIT_COLOR, fillOpacity: 0.12 };

  return (
    <>
      {positions.length >= 3 ? (
        <Polygon positions={positions} pathOptions={style} interactive={false} />
      ) : (
        positions.length === 2 && (
          <Polyline positions={positions} pathOptions={style} interactive={false} />
        )
      )}
      {!disabled && (
        <>
          <AddOnClick onAdd={(position) => onChange([...outline, position])} />
          {outline.map((corner, index) => (
            <Corner
              // The index is the corner's identity: corners have no other.
              key={`corner-${index}`}
              position={corner}
              label={cornerLabel(index + 1)}
              onMove={(position) => onChange(moveCorner(outline, index, position))}
              onRemove={() => onChange(removeCorner(outline, index))}
            />
          ))}
          {midpoints(outline).map(({ index, position }) => (
            <Marker
              key={`mid-${index}`}
              position={toLatLng(position)}
              icon={midpointIcon}
              draggable
              keyboard
              title={midpointLabel(index)}
              alt={midpointLabel(index)}
              eventHandlers={{
                click: () => onChange(insertCorner(outline, index, position)),
                dragend: (event) => {
                  const { lat, lng } = (event.target as LeafletMarker).getLatLng();
                  onChange(insertCorner(outline, index, [round(lng), round(lat)]));
                },
              }}
            />
          ))}
        </>
      )}
    </>
  );
}
