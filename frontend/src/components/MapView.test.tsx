import { render, waitFor } from "@testing-library/react";
import { type Map as LeafletMap, TileLayer } from "leaflet";
import { describe, expect, it } from "vitest";

import { AppConfigContext } from "../app/appConfig";
import { META_CONFIG } from "../test/fetch";
import { MapView } from "./MapView";

describe("MapView", () => {
  it("loads tiles from the configured source and sends the tile host only the origin", async () => {
    let map: LeafletMap | null = null;
    render(
      <AppConfigContext.Provider value={META_CONFIG}>
        <MapView
          viewport={{ center: [36.35, 127.38], zoom: 13 }}
          label="Map"
          onMap={(m) => (map = m)}
        />
      </AppConfigContext.Provider>,
    );

    await waitFor(() => expect(map).not.toBeNull());
    const tiles: TileLayer[] = [];
    map!.eachLayer((layer) => {
      if (layer instanceof TileLayer) tiles.push(layer);
    });

    expect(tiles).toHaveLength(1);
    expect(tiles[0]!.options.referrerPolicy).toBe("strict-origin-when-cross-origin");
    expect((tiles[0] as unknown as { _url: string })._url).toBe(META_CONFIG.map.tile_url);
  });
});
