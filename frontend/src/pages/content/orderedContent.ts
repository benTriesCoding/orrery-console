// Ordered app content (FR-APP-01/02): what top banners, spot bubbles and popups have in common,
// kept apart from the components so it can be tested on its own: what the rider app shows now
// (visibility), the publish window in the region's wall-clock time, the form's values and
// rules, and the order of requests a save needs (D-153). Popups add a type: an image popup
// shows its image (needed to be ON), a text popup its rich-text body (D-154).
import type { Rule } from "antd/es/form";
import type { Dayjs } from "dayjs";

import type { OrderedKind } from "../../api/queries";
import type {
  ContentItem,
  HomeContentIn,
  HomeContentUpdate,
  PopupIn,
  PopupType,
  PopupUpdate,
} from "../../api/types";
import type { ChipTone } from "../../components/list/StatusChip";
import { fromWallClock, toWallClock } from "../../format";
import type { useT } from "../../i18n/useT";
import { BODY_TEXT_MAX, htmlText, isBlankHtml, TITLE_MAX, trimTrailingEmpty } from "./richText";

type Translate = ReturnType<typeof useT>["t"];

export interface OrderedKindConfig {
  kind: OrderedKind;
  /** The tab's value in the URL (?tab=...) on a page with several kinds. */
  tab: string;
  /** Which items need an image to be ON: every one, none, or image popups. */
  image: "required" | "optional" | "byType";
}

export const BANNERS: OrderedKindConfig = { kind: "banner", tab: "banners", image: "required" };
export const SPOT_BUBBLES: OrderedKindConfig = {
  kind: "spot_bubble",
  tab: "spot_bubbles",
  image: "optional",
};
export const POPUPS: OrderedKindConfig = { kind: "popup", tab: "popups", image: "byType" };
/** The Home content page's tabs, in order; the first is the default. */
export const HOME_KINDS: readonly OrderedKindConfig[] = [BANNERS, SPOT_BUBBLES];

export const POPUP_TYPES = ["image", "text"] as const satisfies readonly PopupType[];

/** Does an item of this kind, of this popup type, need an image to be ON? */
export function needsImage(config: OrderedKindConfig, popupType?: PopupType | null): boolean {
  return config.image === "required" || (config.image === "byType" && popupType === "image");
}

/** Does the item show an image at all (text popups do not)? */
export function showsImage(config: OrderedKindConfig, popupType?: PopupType | null): boolean {
  return config.image !== "byType" || popupType !== "text";
}

// ---------------------------------------------------------------- what the rider app shows

/** OFF; ON but its window has not started; showing now; ON but its window is over. */
export type Visibility = "off" | "scheduled" | "showing" | "ended";

export const VISIBILITY_TONE: Record<Visibility, ChipTone> = {
  showing: "positive",
  scheduled: "caution",
  ended: "neutral",
  off: "neutral",
};

export function visibility(
  item: Pick<ContentItem, "status" | "publish_from" | "publish_to">,
  now: Date = new Date(),
): Visibility {
  if (item.status !== "on") {
    return "off";
  }
  if (item.publish_from && new Date(item.publish_from) > now) {
    return "scheduled";
  }
  if (item.publish_to && new Date(item.publish_to) <= now) {
    return "ended";
  }
  return "showing";
}

// ---------------------------------------------------------------- window in region time

// toWallClock and fromWallClock live in src/format/wallClock.ts (11.4: scheduled changes use
// them too); they are re-exported here for the content code and its tests.
export { fromWallClock, toWallClock };

// ---------------------------------------------------------------- form

/** A newly chosen image (with a preview), "remove" to take the image off, or unchanged. */
export type ImageChoice = { file: File; preview: string } | "remove" | undefined;

export const ORDERED_FIELDS = [
  "locale",
  "title",
  "popup_type",
  "body",
  "link_url",
  "status",
  "publish_from",
  "publish_to",
  "file",
] as const;
export type OrderedField = (typeof ORDERED_FIELDS)[number];

export interface OrderedFormValues {
  locale: string;
  title: string;
  /** Popups only. */
  popup_type: PopupType;
  /** Text popups only (rich text). */
  body: string;
  link_url: string;
  /** The ON/OFF switch. */
  status: boolean;
  /** Region wall-clock times. */
  publish_from: Dayjs | null;
  publish_to: Dayjs | null;
  /** The image field (named like the server's upload field, so its errors land here). */
  file: ImageChoice;
}

export function newOrderedValues(locale: string): OrderedFormValues {
  return {
    locale,
    title: "",
    popup_type: "image",
    body: "",
    link_url: "",
    status: false,
    publish_from: null,
    publish_to: null,
    file: undefined,
  };
}

export function orderedValues(item: ContentItem, timeZone: string): OrderedFormValues {
  return {
    locale: item.locale,
    title: item.title,
    popup_type: item.popup_type ?? "image",
    body: item.body ?? "",
    link_url: item.link_url ?? "",
    status: item.status === "on",
    publish_from: toWallClock(item.publish_from, timeZone),
    publish_to: toWallClock(item.publish_to, timeZone),
    file: undefined,
  };
}

type OrderedIn = HomeContentIn & Partial<Pick<PopupIn, "popup_type" | "body">>;

/** The body of POST (a popup's with its type, and its body when it is a text popup). */
export function toOrderedIn(
  config: OrderedKindConfig,
  values: OrderedFormValues,
  timeZone: string,
): OrderedIn {
  const body: OrderedIn = {
    locale: values.locale,
    title: values.title.trim(),
    link_url: values.link_url.trim() || null,
    status: values.status ? "on" : "off",
    publish_from: fromWallClock(values.publish_from, timeZone),
    publish_to: fromWallClock(values.publish_to, timeZone),
  };
  if (config.image !== "byType") {
    return body;
  }
  return {
    ...body,
    popup_type: values.popup_type,
    body: values.popup_type === "text" ? trimTrailingEmpty(values.body) : null,
  };
}

const BODY_FIELDS = [
  "locale",
  "title",
  "popup_type",
  "body",
  "link_url",
  "status",
  "publish_from",
  "publish_to",
] as const;

/** The body of PATCH: only the fields that changed (an empty object: nothing to send). */
export function changedOrderedFields(
  config: OrderedKindConfig,
  item: ContentItem,
  values: OrderedFormValues,
  timeZone: string,
): HomeContentUpdate & PopupUpdate {
  const next = toOrderedIn(config, values, timeZone);
  const stored = toOrderedIn(config, orderedValues(item, timeZone), timeZone);
  const changes: HomeContentUpdate & PopupUpdate = {};
  for (const field of BODY_FIELDS) {
    if (field in next && next[field] !== stored[field]) {
      changes[field] = next[field] as never;
    }
  }
  return changes;
}

/** What one Save sends, in this order: create or upload, update, remove the image. */
export interface SavePlan {
  /** A new item: POST this (OFF while its image still has to be uploaded). */
  create?: OrderedIn;
  /** The new image, uploaded once the item exists (before the update). */
  upload?: File;
  /** PATCH this afterwards: the changes, or turning a new item ON after its upload. */
  update?: HomeContentUpdate & PopupUpdate;
  /** Remove the image (after the update, so the item is OFF by then if it needs one). */
  removeImage: boolean;
}

export function savePlan(
  config: OrderedKindConfig,
  item: ContentItem | null,
  values: OrderedFormValues,
  timeZone: string,
): SavePlan {
  const upload = typeof values.file === "object" ? values.file.file : undefined;
  const removeImage = values.file === "remove";
  if (!item) {
    const body = toOrderedIn(config, values, timeZone);
    // An item that needs its image cannot be ON before it has one: register it OFF, turn it
    // ON after the upload.
    if (needsImage(config, values.popup_type) && body.status === "on") {
      return { create: { ...body, status: "off" }, upload, update: { status: "on" }, removeImage };
    }
    return { create: body, upload, removeImage };
  }
  const changes = changedOrderedFields(config, item, values, timeZone);
  return {
    upload,
    update: Object.keys(changes).length > 0 ? changes : undefined,
    removeImage,
  };
}

// ---------------------------------------------------------------- rules

const LINK = /^https?:\/\/[^\s/?#]+\S*$/i;
export const IMAGE_MAX_MB = 2;
const IMAGE_TYPES = ["image/png", "image/jpeg"];

export function orderedRules(
  t: Translate,
  config: OrderedKindConfig,
  { hasStoredImage }: { hasStoredImage: boolean },
): Record<OrderedField, Rule[]> {
  return {
    locale: [{ required: true, message: t("errors:field.enum") }],
    title: [
      { required: true, whitespace: true, message: t("errors:field.missing") },
      { max: TITLE_MAX, message: t("errors:field.string_too_long", { max_length: TITLE_MAX }) },
    ],
    popup_type: [{ required: config.image === "byType", message: t("errors:field.enum") }],
    body: [
      ({ getFieldValue }) => ({
        validator: (_rule, value: string | undefined) => {
          if (config.image !== "byType" || getFieldValue("popup_type") !== "text") {
            return Promise.resolve();
          }
          if (isBlankHtml(value)) {
            return Promise.reject(new Error(t("errors:field.missing")));
          }
          if (htmlText(value).length > BODY_TEXT_MAX) {
            return Promise.reject(
              new Error(t("errors:field.string_too_long", { max_length: BODY_TEXT_MAX })),
            );
          }
          return Promise.resolve();
        },
      }),
    ],
    link_url: [
      {
        validator: (_rule, value: string | undefined) =>
          !value?.trim() || LINK.test(value.trim())
            ? Promise.resolve()
            : Promise.reject(new Error(t("errors:field.link_url"))),
      },
    ],
    status: [
      ({ getFieldValue }) => ({
        validator: (_rule, on: boolean) => {
          const choice = getFieldValue("file") as ImageChoice;
          const hasImage = typeof choice === "object" || (hasStoredImage && choice !== "remove");
          const popupType = getFieldValue("popup_type") as PopupType | undefined;
          return on && needsImage(config, popupType) && !hasImage
            ? Promise.reject(new Error(t("errors:field.image_required")))
            : Promise.resolve();
        },
      }),
    ],
    publish_from: [],
    publish_to: [
      ({ getFieldValue }) => ({
        validator: (_rule, end: Dayjs | null) => {
          const start = getFieldValue("publish_from") as Dayjs | null;
          return start && end && !end.isAfter(start)
            ? Promise.reject(new Error(t("errors:field.window_order")))
            : Promise.resolve();
        },
      }),
    ],
    file: [
      {
        validator: (_rule, choice: ImageChoice) => {
          if (typeof choice !== "object") {
            return Promise.resolve();
          }
          if (!IMAGE_TYPES.includes(choice.file.type)) {
            return Promise.reject(new Error(t("errors:field.image_type")));
          }
          if (choice.file.size > IMAGE_MAX_MB * 1024 * 1024) {
            return Promise.reject(
              new Error(t("errors:field.file_too_large", { max_mb: IMAGE_MAX_MB })),
            );
          }
          return Promise.resolve();
        },
      },
    ],
  };
}
