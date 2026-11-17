import { describe, expect, it } from "vitest";

import { insertCorner, midpoints, moveCorner, removeCorner, round } from "./outline";

const TRIANGLE = [
  [127.0, 36.0],
  [127.2, 36.0],
  [127.0, 36.2],
];

describe("outline", () => {
  it("moves, inserts and removes corners without changing the original", () => {
    expect(moveCorner(TRIANGLE, 1, [127.3, 36.0])[1]).toEqual([127.3, 36.0]);
    expect(insertCorner(TRIANGLE, 1, [127.1, 35.9])).toEqual([
      [127.0, 36.0],
      [127.1, 35.9],
      [127.2, 36.0],
      [127.0, 36.2],
    ]);
    expect(removeCorner(TRIANGLE, 0)).toEqual([
      [127.2, 36.0],
      [127.0, 36.2],
    ]);
    expect(TRIANGLE).toHaveLength(3);
  });

  it("puts a handle halfway along every side, the closing side once there are three corners", () => {
    expect(midpoints([])).toEqual([]);
    expect(midpoints(TRIANGLE.slice(0, 2))).toEqual([{ index: 1, position: [127.1, 36.0] }]);
    expect(midpoints(TRIANGLE).map((handle) => handle.index)).toEqual([1, 2, 3]);
    expect(midpoints(TRIANGLE)[2]).toEqual({ index: 3, position: [127.0, 36.1] });
  });

  it("rounds positions to 7 decimals", () => {
    expect(round(127.123456789)).toBe(127.1234568);
  });
});
