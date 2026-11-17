// What the rider-app preview shows for the values in a content drawer (saved or not): the
// item as the app would show it, whether it includes unsaved changes, and why the app would
// not show it now (OFF, or outside its publish window).
import { orderedImageUrl } from "../../api/queries";
import type { ContentItem, Region } from "../../api/types";
import { formatContextFor, formatLocalDate, toRegionDate } from "../../format";
import {
  type ArticleFormValues,
  type ArticleKindConfig,
  changedArticleFields,
} from "./articleForm";
import {
  type OrderedFormValues,
  type OrderedKindConfig,
  savePlan,
  showsImage,
  toOrderedIn,
  visibility,
} from "./orderedContent";
import type { PreviewContent } from "./RiderPreview";

/** Why the app would not show the item now; null when it would. */
export type HiddenReason = "off" | "outsideWindow" | null;

export interface Preview {
  content: PreviewContent;
  /** The values differ from the stored item (or it is not registered yet). */
  unsaved: boolean;
  hidden: HiddenReason;
}

/** A notice's date: the day it was registered (today for a new one), in its own language. */
function noticeDate(item: ContentItem | null, region: Region, locale: string, now: Date): string {
  const day = toRegionDate(item?.created_at ?? now, region.timezone);
  return formatLocalDate(day, formatContextFor(region, locale));
}

export function articlePreview(
  config: ArticleKindConfig,
  values: ArticleFormValues,
  item: ContentItem | null,
  region: Region,
  now: Date = new Date(),
): Preview {
  return {
    content: {
      kind: config.kind,
      locale: values.locale,
      title: values.title.trim(),
      body: values.body,
      category: config.hasCategory ? values.category.trim() : null,
      date: config.kind === "notice" ? noticeDate(item, region, values.locale, now) : null,
    },
    unsaved: item ? Object.keys(changedArticleFields(config, item, values)).length > 0 : true,
    hidden: values.status ? null : "off",
  };
}

export function orderedPreview(
  config: OrderedKindConfig,
  values: OrderedFormValues,
  item: ContentItem | null,
  region: Region,
  now: Date = new Date(),
): Preview {
  const choice = values.file;
  const stored =
    item?.image_url != null
      ? orderedImageUrl(config.kind, region.id, item.id, item.updated_at)
      : null;
  const imageSrc =
    typeof choice === "object" ? choice.preview : choice === "remove" ? null : stored;
  const body = toOrderedIn(config, values, region.timezone);
  const plan = savePlan(config, item, values, region.timezone);
  const shown = visibility(
    { status: body.status, publish_from: body.publish_from, publish_to: body.publish_to },
    now,
  );
  return {
    content: {
      kind: config.kind,
      locale: values.locale,
      title: values.title.trim(),
      body: config.kind === "popup" && values.popup_type === "text" ? values.body : null,
      imageSrc: showsImage(config, values.popup_type) ? imageSrc : null,
      linkUrl: values.link_url.trim() || null,
      popupType: config.kind === "popup" ? values.popup_type : null,
    },
    unsaved: Boolean(plan.create ?? plan.upload ?? plan.update ?? plan.removeImage),
    hidden: shown === "off" ? "off" : shown === "showing" ? null : "outsideWindow",
  };
}
