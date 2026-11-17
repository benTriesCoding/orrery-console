import { describe, expect, it } from "vitest";

import type { ServiceArea } from "../../api/types";
import { serviceArea } from "../../test/live";
import {
  areaFeature,
  areaValues,
  changedArea,
  geometryOf,
  nameLanguages,
  outlineOf,
  toAreaIn,
} from "./areaForm";

const AREA: ServiceArea = {
  ...serviceArea("a1"),
  name: { ko: "서비스 권역", en: "Service area" },
  description: "Demo zone",
};

describe("areaForm", () => {
  it("puts the region's own language first", () => {
    expect(nameLanguages({ default_locale: "ko" })).toEqual(["ko", "en"]);
    expect(nameLanguages({ default_locale: "en" })).toEqual(["en", "ko"]);
    expect(nameLanguages({ default_locale: "ja" })).toEqual(["en", "ko"]);
  });

  it("turns an area into form values and back without changes", () => {
    const values = areaValues(AREA);

    expect(values).toEqual({
      "name.en": "Service area",
      "name.ko": "서비스 권역",
      kind: "boundary",
      description: "Demo zone",
      visible_on_map: true,
      geometry: AREA.geometry,
    });
    expect(changedArea(AREA, values)).toEqual({});
  });

  it("sends only what changed; an emptied language leaves the name, a blank description clears it", () => {
    const values = {
      ...areaValues(AREA),
      "name.en": "  ",
      kind: "green_zone" as const,
      description: " ",
      visible_on_map: false,
    };

    expect(changedArea(AREA, values)).toEqual({
      name: { ko: "서비스 권역" },
      kind: "green_zone",
      description: "",
      visible_on_map: false,
    });
  });

  it("copies an area as a GeoJSON Feature", () => {
    const feature = areaFeature(AREA);

    expect(feature.type).toBe("Feature");
    expect(feature.geometry).toEqual(AREA.geometry);
    expect(feature.properties).toEqual({
      id: "a1",
      name: AREA.name,
      kind: "boundary",
      description: "Demo zone",
      visible_on_map: true,
    });
  });

  it("turns a polygon into the editor's outline and back", () => {
    const outline = outlineOf(AREA.geometry);

    expect(outline).toHaveLength(4); // the closing position left out
    expect(geometryOf(outline ?? [])).toEqual(AREA.geometry);
    expect(outlineOf(undefined)).toEqual([]);
    expect(geometryOf([])).toBeUndefined();
    const holed = { type: "Polygon" as const, coordinates: [[], []] };
    expect(outlineOf(holed)).toBeNull();
    expect(
      outlineOf({ type: "MultiPolygon", coordinates: [AREA.geometry.coordinates as number[][][]] }),
    ).toBeNull();
  });

  it("sends a redrawn polygon, and a new area whole", () => {
    const redrawn = geometryOf([
      [127.0, 36.0],
      [127.1, 36.0],
      [127.1, 36.1],
    ]);

    expect(changedArea(AREA, { ...areaValues(AREA), geometry: redrawn })).toEqual({
      geometry: redrawn,
    });
    expect(
      toAreaIn({
        "name.ko": " 새 권역 ",
        kind: "other",
        description: " ",
        visible_on_map: false,
        geometry: redrawn,
      }),
    ).toEqual({
      fleet_type: "drt",
      name: { ko: "새 권역" },
      kind: "other",
      description: null,
      visible_on_map: false,
      geometry: redrawn,
    });
  });
});
