// The stop form's values, rules and request bodies (FR-MAP-07), kept apart from the components
// so they can be tested on their own.
//
// Names and direction labels have one field per console language ("name.ko", "name.en",
// "direction_label.ko"...), named like the server's field errors. The region's own language
// is required for the name; direction labels are optional.
import type { Rule } from "antd/es/form";

import type {
  AreaGeometry,
  Region,
  ServiceArea,
  Stop,
  StopCallType,
  StopCategory,
  StopIn,
  StopStatus,
  StopUpdate,
} from "../../api/types";
import { type Locale, SUPPORTED_LOCALES } from "../../i18n/resources";
import type { useT } from "../../i18n/useT";

type Translate = ReturnType<typeof useT>["t"];

export const CALL_TYPES: StopCallType[] = ["on_demand", "reservation", "both"];
export const CATEGORIES: StopCategory[] = ["existing", "new", "temporary"];
export const STATUSES: StopStatus[] = ["permanent", "temporary", "inactive"];
const MAX_CODE = 20;
const MAX_TEXT = 200;
/** "No service area" in the area select (the API's null). */
export const NO_AREA = "";

type LanguageField<P extends string> = `${P}.${Locale}`;

export type StopFormValues = Partial<Record<LanguageField<"name" | "direction_label">, string>> & {
  code?: string;
  lat?: number;
  lng?: number;
  call_type: StopCallType;
  category: StopCategory;
  status: StopStatus;
  service_area_id: string;
};

export function languageField<P extends "name" | "direction_label">(
  prefix: P,
  locale: Locale,
): LanguageField<P> {
  return `${prefix}.${locale}`;
}

/** Every form field, also the server's field names. */
export const STOP_FIELDS: readonly string[] = [
  "code",
  ...SUPPORTED_LOCALES.map((locale) => languageField("name", locale)),
  ...SUPPORTED_LOCALES.map((locale) => languageField("direction_label", locale)),
  "call_type",
  "category",
  "status",
  "service_area_id",
  "lat",
  "lng",
];

/** A stored stop as form values. */
export function stopValues(stop: Stop): StopFormValues {
  const values: StopFormValues = {
    code: stop.code,
    lat: stop.lat,
    lng: stop.lng,
    call_type: stop.call_type,
    category: stop.category,
    status: stop.status,
    service_area_id: stop.service_area_id ?? NO_AREA,
  };
  for (const locale of SUPPORTED_LOCALES) {
    values[languageField("name", locale)] = stop.name[locale] ?? "";
    values[languageField("direction_label", locale)] = stop.direction_label?.[locale] ?? "";
  }
  return values;
}

/** A new stop's starting values, where the map was clicked. */
export function newStopValues(
  position: { lat: number; lng: number },
  code: string,
  areaId: string | null,
): StopFormValues {
  return {
    code,
    lat: position.lat,
    lng: position.lng,
    call_type: "both",
    category: "new",
    status: "temporary",
    service_area_id: areaId ?? NO_AREA,
  };
}

function texts(values: StopFormValues, prefix: "name" | "direction_label") {
  const result: Record<string, string> = {};
  for (const locale of SUPPORTED_LOCALES) {
    const text = values[languageField(prefix, locale)]?.trim();
    if (text) {
      result[locale] = text;
    }
  }
  return result;
}

function sameTexts(a: Record<string, string>, b: Record<string, string> | null | undefined) {
  const other = b ?? {};
  const keys = new Set([...Object.keys(a), ...Object.keys(other)]);
  return [...keys].every((key) => a[key] === other[key]);
}

/** The body of POST /stops. */
export function toStopIn(values: StopFormValues): StopIn {
  const label = texts(values, "direction_label");
  return {
    fleet_type: "drt",
    code: values.code?.trim() ?? "",
    name: texts(values, "name"),
    direction_label: Object.keys(label).length > 0 ? label : null,
    lat: values.lat ?? 0,
    lng: values.lng ?? 0,
    call_type: values.call_type,
    category: values.category,
    status: values.status,
    service_area_id: values.service_area_id || null,
  };
}

/** The body of PATCH /stops/{id}: only what changed (empty = nothing to save). */
export function changedStop(stop: Stop, values: StopFormValues): StopUpdate {
  const next = toStopIn(values);
  const body: StopUpdate = {};
  if (next.code !== stop.code) {
    body.code = next.code;
  }
  if (!sameTexts(next.name, stop.name)) {
    body.name = next.name;
  }
  if (!sameTexts(next.direction_label ?? {}, stop.direction_label)) {
    body.direction_label = next.direction_label;
  }
  for (const field of ["lat", "lng", "call_type", "category", "status"] as const) {
    if (next[field] !== stop[field]) {
      Object.assign(body, { [field]: next[field] });
    }
  }
  if (next.service_area_id !== (stop.service_area_id ?? null)) {
    body.service_area_id = next.service_area_id;
  }
  return body;
}

/** The browser-side rules, the same as the server's (same messages, errors:field.*). */
export function stopRules(
  t: Translate,
  region: Pick<Region, "default_locale">,
  usedCodes: ReadonlySet<string>,
): Record<string, Rule[]> {
  const required: Rule = { required: true, whitespace: true, message: t("errors:field.missing") };
  const maxLength = (max: number): Rule => ({
    max,
    message: t("errors:field.string_too_long", { max_length: max }),
  });
  const coordinate = (limit: number): Rule[] => [
    { required: true, message: t("errors:field.missing") },
    {
      type: "number",
      min: -limit,
      max: limit,
      message: t("errors:field.less_than_equal", { le: limit }),
    },
  ];
  const rules: Record<string, Rule[]> = {
    code: [
      required,
      maxLength(MAX_CODE),
      {
        validator: (_rule, value: string | undefined) =>
          value && usedCodes.has(value.trim().toLowerCase())
            ? Promise.reject(new Error(t("errors:field.code_taken")))
            : Promise.resolve(),
      },
    ],
    lat: coordinate(90),
    lng: coordinate(180),
  };
  for (const locale of SUPPORTED_LOCALES) {
    rules[languageField("name", locale)] = [
      ...(locale === region.default_locale ? [required] : []),
      maxLength(MAX_TEXT),
    ];
    rules[languageField("direction_label", locale)] = [maxLength(MAX_TEXT)];
  }
  return rules;
}

/**
 * The next free code like the region's others: the most common letter prefix with one more
 * than its highest number ("DJ41" after DJ1..DJ40); "1" if there is no stop yet.
 */
export function suggestCode(codes: string[]): string {
  const byPrefix = new Map<string, number[]>();
  for (const code of codes) {
    const match = /^(.*?)(\d+)$/.exec(code);
    if (match) {
      const [, prefix = "", number = "0"] = match;
      byPrefix.set(prefix, [...(byPrefix.get(prefix) ?? []), Number(number)]);
    }
  }
  const [prefix, numbers] = [...byPrefix.entries()].sort(
    (a, b) => b[1].length - a[1].length,
  )[0] ?? ["", [0]];
  return `${prefix}${Math.max(0, ...numbers) + 1}`;
}

/** Is [lng, lat] inside the polygon (outline minus holes), by ray casting? */
export function contains(geometry: AreaGeometry, [lng, lat]: [number, number]): boolean {
  const inRing = (ring: number[][]) => {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
      const [xi = 0, yi = 0] = ring[i] ?? [];
      const [xj = 0, yj = 0] = ring[j] ?? [];
      if (yi > lat !== yj > lat && lng < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) {
        inside = !inside;
      }
    }
    return inside;
  };
  const polygons = geometry.type === "Polygon" ? [geometry.coordinates] : geometry.coordinates;
  return polygons.some(
    ([outline = [], ...holes]) => inRing(outline) && !holes.some((hole) => inRing(hole)),
  );
}

/** The service area a new stop belongs to: the first boundary that contains it, else none. */
export function areaAt(
  areas: ServiceArea[],
  position: { lat: number; lng: number },
): string | null {
  const point: [number, number] = [position.lng, position.lat];
  return (
    areas.find((area) => area.kind === "boundary" && contains(area.geometry, point))?.id ?? null
  );
}
