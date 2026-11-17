// The map adapter: tiles from /meta/config, each region's opening view.
import { describe, expect, it } from "vitest";

import { REGION_DJ } from "../test/backend";
import { META_CONFIG } from "../test/fetch";
import { MAX_ZOOM, MIN_ZOOM, regionViewport, tileSourceFrom } from "./adapter";

describe("map adapter", () => {
  it("takes the tile source from the configuration", () => {
    expect(tileSourceFrom(META_CONFIG)).toEqual({
      url: "https://tiles.example.org/{z}/{x}/{y}.png",
      attribution: "Test tiles",
    });
  });

  it("opens on the region's centre and keeps the zoom within the tiles' range", () => {
    expect(regionViewport(REGION_DJ)).toEqual({ center: [36.37, 127.35], zoom: 14 });
    expect(regionViewport({ ...REGION_DJ, map_zoom: 25 }).zoom).toBe(MAX_ZOOM);
    expect(regionViewport({ ...REGION_DJ, map_zoom: 0 }).zoom).toBe(MIN_ZOOM);
  });
});
