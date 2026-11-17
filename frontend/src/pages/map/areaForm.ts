// The service-area form's values, rules and request bodies (FR-MAP-01), kept apart from the
// components so they can be tested on their own.
//
// The name has one field per console language, named like the server's field errors
// ("name.ko", "name.en"), so an error lands next to its field. The region's own language is
// required (when the console has it), the others are optional, as on the server.
import type { Rule } from "antd/es/form";

import type {
  AreaGeometry,
  AreaKind,
  Region,
  ServiceArea,
  ServiceAreaIn,
  ServiceAreaUpdate,
} from "../../api/types";
import type { Outline } from "../../map/outline";
import { SUPPORTED_LOCALES, type Locale } from "../../i18n/resources";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

export const AREA_KINDS: AreaKind[] = ["boundary", "green_zone", "restricted", "other"];
const MAX_NAME = 200;
export const MAX_DESCRIPTION = 500;

export type NameField = `name.${Locale}`;

export type AreaFormValues = Partial<Record<NameField, string>> & {
  kind: AreaKind;
  description?: string;
  visible_on_map: boolean;
  geometry?: AreaGeometry;
};

/** The fewest corners an outline needs (the server's ring_too_short: 4 positions, closed). */
export const MIN_CORNERS = 3;

/** A name field, e.g. "name.ko". */
export function nameField(locale: Locale): NameField {
  return `name.${locale}`;
}

/** The console's languages, the region's own language first (the required one). */
export function nameLanguages(region: Pick<Region, "default_locale">): Locale[] {
  return [...SUPPORTED_LOCALES].sort(
    (a, b) => Number(b === region.default_locale) - Number(a === region.default_locale),
  );
}

/** Every form field, also the server's field names. */
export const AREA_FIELDS: readonly string[] = [
  ...SUPPORTED_LOCALES.map(nameField),
  "kind",
  "description",
  "visible_on_map",
  "geometry",
];

/** A stored area as form values. */
export function areaValues(area: ServiceArea): AreaFormValues {
  const values: AreaFormValues = {
    kind: area.kind,
    description: area.description ?? "",
    visible_on_map: area.visible_on_map,
    geometry: area.geometry,
  };
  for (const locale of SUPPORTED_LOCALES) {
    values[nameField(locale)] = area.name[locale] ?? "";
  }
  return values;
}

/** A new area's starting values (Register). */
export const NEW_AREA_VALUES: AreaFormValues = { kind: "other", visible_on_map: true };

/**
 * The outline the editor can draw: a Polygon without holes, as its corners (the closing
 * position left out). Nothing yet: an empty outline. Several parts or holes: null (not drawable).
 */
export function outlineOf(geometry: AreaGeometry | undefined): Outline | null {
  if (!geometry) {
    return [];
  }
  if (geometry.type !== "Polygon" || geometry.coordinates.length !== 1) {
    return null;
  }
  const ring = geometry.coordinates[0] ?? [];
  const [first, last] = [ring[0], ring[ring.length - 1]];
  const closed = ring.length > 1 && first?.[0] === last?.[0] && first?.[1] === last?.[1];
  return closed ? ring.slice(0, -1) : ring;
}

/** An outline as a GeoJSON Polygon (closed), or undefined when it has no corner yet. */
export function geometryOf(outline: Outline): AreaGeometry | undefined {
  const first = outline[0];
  return first ? { type: "Polygon", coordinates: [[...outline, first]] } : undefined;
}

/** The body of POST /service-areas. */
export function toAreaIn(values: AreaFormValues): ServiceAreaIn {
  return {
    fleet_type: "drt",
    name: namesOf(values),
    kind: values.kind,
    description: values.description?.trim() || null,
    visible_on_map: values.visible_on_map,
    geometry: values.geometry as AreaGeometry, // the form's rules require it
  };
}

/** The names entered, without empty languages. */
export function namesOf(values: AreaFormValues): Record<string, string> {
  const name: Record<string, string> = {};
  for (const locale of SUPPORTED_LOCALES) {
    const text = values[nameField(locale)]?.trim();
    if (text) {
      name[locale] = text;
    }
  }
  return name;
}

function sameNames(a: Record<string, string>, b: Record<string, string>): boolean {
  const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
  return [...keys].every((key) => a[key] === b[key]);
}

/** The body of PATCH /service-areas/{id}: only what changed (empty = nothing to save). */
export function changedArea(area: ServiceArea, values: AreaFormValues): ServiceAreaUpdate {
  const body: ServiceAreaUpdate = {};
  const name = namesOf(values);
  if (!sameNames(name, area.name)) {
    body.name = name;
  }
  if (values.kind !== area.kind) {
    body.kind = values.kind;
  }
  const description = values.description?.trim() ?? "";
  if (description !== (area.description ?? "")) {
    body.description = description; // "" clears it
  }
  if (values.visible_on_map !== area.visible_on_map) {
    body.visible_on_map = values.visible_on_map;
  }
  if (values.geometry && JSON.stringify(values.geometry) !== JSON.stringify(area.geometry)) {
    body.geometry = values.geometry;
  }
  return body;
}

/** The browser-side rules, the same as the server's (same messages, errors:field.*). */
export function areaRules(
  t: Translate,
  region: Pick<Region, "default_locale">,
): Record<string, Rule[]> {
  const maxLength = (max: number): Rule => ({
    max,
    message: t("errors:field.string_too_long", { max_length: max }),
  });
  const rules: Record<string, Rule[]> = {
    kind: [{ required: true, message: t("errors:field.missing") }],
    description: [maxLength(MAX_DESCRIPTION)],
    geometry: [
      {
        validator: (_rule, value: AreaGeometry | undefined) => {
          const outline = outlineOf(value);
          if (!value || (outline !== null && outline.length < MIN_CORNERS)) {
            return Promise.reject(new Error(t("errors:field.ring_too_short", { min: 4 })));
          }
          return Promise.resolve();
        },
      },
    ],
  };
  for (const locale of SUPPORTED_LOCALES) {
    const own = locale === region.default_locale;
    rules[nameField(locale)] = [
      ...(own ? [{ required: true, whitespace: true, message: t("errors:field.missing") }] : []),
      maxLength(MAX_NAME),
    ];
  }
  return rules;
}

/** One area as a GeoJSON Feature (the "Copy GeoJSON" button, FR-MAP-01). */
export function areaFeature(area: ServiceArea) {
  return {
    type: "Feature" as const,
    properties: {
      id: area.id,
      name: area.name,
      kind: area.kind,
      description: area.description ?? null,
      visible_on_map: area.visible_on_map,
    },
    geometry: area.geometry,
  };
}

/** "Area 2 – Polygon: The outline crosses itself." for features.1.geometry; others as they are. */
export function featureProblem(field: string, message: string, t: Translate): string {
  const match = /^features\.(\d+)\.(\w+)/.exec(field);
  if (!match) {
    return message;
  }
  const [, index = "0", name = ""] = match;
  const labels: Record<string, string> = {
    name: t("map:areas.field.name"),
    kind: t("map:areas.field.kind"),
    description: t("map:areas.field.description"),
    geometry: t("map:areas.field.polygon"),
    visible_on_map: t("map:areas.field.visible"),
  };
  return t("map:areas.import.problem", {
    n: Number(index) + 1,
    field: labels[name] ?? name,
    message,
  });
}
