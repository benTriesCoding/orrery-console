// One polygon outline being drawn (PolygonEditor, FR-MAP-03): a list of [lng, lat] positions
// (GeoJSON order) without the closing one, and the edits the editor makes to it.

export type Outline = number[][];

/** Rounded to 7 decimals (about 1 cm): enough, and short in files. */
export function round(value: number): number {
  return Math.round(value * 1e7) / 1e7;
}

/** The outline with the corner at `index` replaced, inserted or removed. */
export function moveCorner(outline: Outline, index: number, position: number[]): Outline {
  return outline.map((corner, i) => (i === index ? position : corner));
}

export function insertCorner(outline: Outline, index: number, position: number[]): Outline {
  return [...outline.slice(0, index), position, ...outline.slice(index)];
}

export function removeCorner(outline: Outline, index: number): Outline {
  return outline.filter((_corner, i) => i !== index);
}

/** The point halfway between corner i and the next one (the last joins the first). */
export function midpoints(outline: Outline): { index: number; position: number[] }[] {
  if (outline.length < 2) {
    return [];
  }
  const sides = outline.length >= 3 ? outline.length : outline.length - 1;
  return Array.from({ length: sides }, (_unused, i) => {
    const [aLng = 0, aLat = 0] = outline[i] ?? [];
    const [bLng = 0, bLat = 0] = outline[(i + 1) % outline.length] ?? [];
    return { index: i + 1, position: [round((aLng + bLng) / 2), round((aLat + bLat) / 2)] };
  });
}
