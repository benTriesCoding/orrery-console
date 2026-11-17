// Which layers the live map shows (FR-DASH-02). The toolbar's checkboxes change these; every
// layer starts switched on.
export interface LayerVisibility {
  serviceAreas: boolean;
  stops: boolean;
  vehicles: boolean;
  routes: boolean;
  waiting: boolean;
  destinations: boolean;
}

export type LayerKey = keyof LayerVisibility;

/** The layers in the order the toolbar lists them. */
export const LAYER_KEYS: readonly LayerKey[] = [
  "serviceAreas",
  "stops",
  "vehicles",
  "waiting",
  "destinations",
  "routes",
];

export const ALL_LAYERS: LayerVisibility = {
  serviceAreas: true,
  stops: true,
  vehicles: true,
  routes: true,
  waiting: true,
  destinations: true,
};

/** No vehicle taken off the map: every vehicle shows, including ones that appear later. */
export const NO_HIDDEN_VEHICLES: ReadonlySet<string> = new Set();
