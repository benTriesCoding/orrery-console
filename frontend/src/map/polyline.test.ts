// Encoded polylines from the API (D-191).
import { describe, expect, it } from "vitest";

import { decodePolyline } from "./polyline";

describe("decodePolyline", () => {
  it("decodes the standard example", () => {
    // The example of the encoded polyline format's documentation.
    expect(decodePolyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")).toEqual([
      [38.5, -120.2],
      [40.7, -120.95],
      [43.252, -126.453],
    ]);
  });

  it("gives nothing for an empty string and stops at a broken end", () => {
    expect(decodePolyline("")).toEqual([]);
    expect(decodePolyline("_p~iF~ps|U_ulL")).toEqual([[38.5, -120.2]]);
  });
});
