// A service area's look outside the map, for legends and table cells: a small square in the
// kind's colour, outlined like the polygon (dashed for the boundary).
import type { AreaKind } from "../api/types";
import { AREA_COLORS } from "./style";

export function AreaMark({ kind }: { kind: AreaKind }) {
  const { color } = AREA_COLORS[kind];
  return (
    <span
      aria-hidden
      style={{
        display: "inline-block",
        flex: "none",
        width: 14,
        height: 14,
        borderRadius: 3,
        border: `2px ${kind === "boundary" ? "dashed" : "solid"} ${color}`,
        // The map's fill is very light; a stronger tint keeps the swatch readable.
        background: `color-mix(in srgb, ${color} 22%, transparent)`,
      }}
    />
  );
}
