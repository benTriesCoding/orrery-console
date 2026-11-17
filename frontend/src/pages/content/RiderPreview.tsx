// How one content item appears in the rider app (requirements 8.7: every item "can be previewed as
// the rider app would show them"): a phone-sized screen in the item's own language, whatever
// the console's language. A top banner sits on top of the home screen, a spot bubble on its
// map, a popup over it; a notice and an FAQ item are shown on their own screens. It is a
// sketch of where and how the item shows, not the real app's design.
import "./riderPreview.css";

import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { PopupType } from "../../api/types";
import type { ContentKind } from "../../api/queries";
import { RichTextView } from "./RichTextView";

/** What the preview shows: an item's values, saved or not. */
export interface PreviewContent {
  kind: ContentKind;
  locale: string;
  title: string;
  body?: string | null;
  /** The image to show (stored, or newly chosen), if any. */
  imageSrc?: string | null;
  linkUrl?: string | null;
  popupType?: PopupType | null;
  category?: string | null;
  /** The date a notice shows, already formatted in the item's language. */
  date?: string | null;
}

export function RiderPreview({ content, label }: { content: PreviewContent; label: string }) {
  // The app's own words (Home, Close...) in the item's language.
  const { t } = useTranslation("content", { lng: content.locale });
  const app = (
    key: "home" | "where" | "book" | "notices" | "faq" | "close" | "hideToday" | "more",
  ) => t(`preview.app.${key}`);
  const image = (alt: string) =>
    content.imageSrc ? (
      <img src={content.imageSrc} alt={alt} />
    ) : (
      <div className="rider-placeholder">{t("preview.noImage")}</div>
    );

  const home = (overMap?: ReactNode) => (
    <>
      <div className="rider-appbar">{app("home")}</div>
      <div className="rider-body">
        {content.kind === "banner" && (
          <>
            <div className="rider-banner">{image(content.title)}</div>
            {content.linkUrl && <div className="rider-more">{app("more")} ›</div>}
          </>
        )}
        <div className="rider-search">{app("where")}</div>
        <div className="rider-map">{overMap}</div>
        <div className="rider-book">{app("book")}</div>
      </div>
    </>
  );

  let screen: ReactNode;
  switch (content.kind) {
    case "banner":
      screen = home();
      break;
    case "spot_bubble":
      screen = home(
        <div className="rider-bubble">
          {content.imageSrc && <img src={content.imageSrc} alt="" />}
          <div style={{ minWidth: 0 }}>
            <div style={{ fontWeight: 600 }}>{content.title}</div>
            {content.linkUrl && <div className="rider-more">{app("more")} ›</div>}
          </div>
        </div>,
      );
      break;
    case "popup":
      screen = (
        <>
          {home()}
          <div className="rider-dim">
            <div className="rider-popup">
              {content.popupType === "text" ? (
                <div className="rider-popup-text">
                  <p className="rider-title">{content.title}</p>
                  <RichTextView className="rider-text" html={content.body} />
                  {content.linkUrl && <div className="rider-more">{app("more")} ›</div>}
                </div>
              ) : (
                <div className="rider-popup-image">{image(content.title)}</div>
              )}
              <div className="rider-popup-actions">
                <span>{app("hideToday")}</span>
                <span>{app("close")}</span>
              </div>
            </div>
          </div>
        </>
      );
      break;
    case "notice":
      screen = (
        <>
          <div className="rider-appbar">‹ {app("notices")}</div>
          <div className="rider-body">
            <p className="rider-title">{content.title}</p>
            {content.date && <div className="rider-date">{content.date}</div>}
            <RichTextView className="rider-text" html={content.body} />
          </div>
        </>
      );
      break;
    case "faq":
      screen = (
        <>
          <div className="rider-appbar">‹ {app("faq")}</div>
          <div className="rider-body">
            {content.category && <span className="rider-chip">{content.category}</span>}
            <div className="rider-question">{content.title}</div>
            <RichTextView className="rider-text rider-answer" html={content.body} />
          </div>
        </>
      );
      break;
  }

  return (
    <figure className="rider-phone" aria-label={label}>
      <div className="rider-screen" lang={content.locale}>
        <div className="rider-status" aria-hidden="true">
          9:41
        </div>
        {screen}
      </div>
    </figure>
  );
}
