// Encoded polylines (precision 5), as the API sends paths (D-191): each point is its
// difference from the point before, in 5-bit chunks, as text. The backend writes them with
// simulator/geo.py encode_polyline.
import type { LatLngTuple } from "./derive";

/** The points of an encoded polyline, as [lat, lng]; a broken string ends the list early. */
export function decodePolyline(encoded: string, precision = 5): LatLngTuple[] {
  const factor = 10 ** precision;
  const points: LatLngTuple[] = [];
  let index = 0;
  let lat = 0;
  let lng = 0;
  while (index < encoded.length) {
    const deltas: number[] = [];
    for (let part = 0; part < 2; part++) {
      let shift = 0;
      let result = 0;
      let byte: number;
      do {
        if (index >= encoded.length) {
          return points; // cut off in the middle of a number
        }
        byte = encoded.charCodeAt(index++) - 63;
        result |= (byte & 0x1f) << shift;
        shift += 5;
      } while (byte >= 0x20);
      deltas.push(result & 1 ? ~(result >> 1) : result >> 1);
    }
    lat += deltas[0] ?? 0;
    lng += deltas[1] ?? 0;
    points.push([lat / factor, lng / factor]);
  }
  return points;
}
