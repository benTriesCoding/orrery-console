// A stop's map shape outside the map, for legends and table chips: the same circle, square,
// diamond or ring as the stop's marker (the CSS is in layers.css).
import "./layers.css";

import type { CSSProperties } from "react";

import { STOP_COLORS, type StopKind } from "./style";

export function StopMark({ kind }: { kind: StopKind }) {
  return (
    <span className={`orrery-stop orrery-stop--${kind}`} style={{ width: 16 }} aria-hidden>
      <span style={{ "--orrery-color": STOP_COLORS[kind] } as CSSProperties} />
    </span>
  );
}
