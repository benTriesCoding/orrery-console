// What the rider-app preview shows for a drawer's values: unsaved changes, the image to show,
// and why the app would not show the item now.
import dayjs from "dayjs";
import { describe, expect, it } from "vitest";

import { REGION_DJ } from "../../test/backend";
import { notice } from "../../test/content";
import { articleValues, NOTICES, FAQ } from "./articleForm";
import { BANNERS, orderedValues, POPUPS, SPOT_BUBBLES } from "./orderedContent";
import { articlePreview, orderedPreview } from "./preview";

const NOW = new Date("2026-10-10T03:00:00Z");

describe("articlePreview", () => {
  it("shows a stored notice with its registration date in its own language", () => {
    const item = notice("n1", { locale: "ko", status: "on" });

    const preview = articlePreview(NOTICES, articleValues(item), item, REGION_DJ, NOW);

    expect(preview.unsaved).toBe(false);
    expect(preview.hidden).toBeNull();
    expect(preview.content).toMatchObject({ kind: "notice", locale: "ko", title: item.title });
    expect(preview.content.date).toBe("2026. 10. 5.");
  });

  it("marks a new or changed item as unsaved, and an OFF one as hidden", () => {
    const item = notice("f1", { kind: "faq", category: "Booking", status: "off" });
    const changed = { ...articleValues(item), title: " New question " };

    const preview = articlePreview(FAQ, changed, item, REGION_DJ, NOW);
    const fresh = articlePreview(FAQ, { ...changed, status: true }, null, REGION_DJ, NOW);

    expect(preview).toMatchObject({ unsaved: true, hidden: "off" });
    expect(preview.content).toMatchObject({ title: "New question", category: "Booking" });
    expect(fresh).toMatchObject({ unsaved: true, hidden: null });
  });
});

describe("orderedPreview", () => {
  const banner = notice("b1", {
    kind: "banner",
    status: "on",
    image_url: "local:b1.png",
    updated_at: "2026-10-06T00:00:00Z",
  });

  it("shows the stored image, a newly chosen one, or none once removed", () => {
    const values = orderedValues(banner, REGION_DJ.timezone);

    const stored = orderedPreview(BANNERS, values, banner, REGION_DJ, NOW);
    const chosen = orderedPreview(
      BANNERS,
      {
        ...values,
        file: { file: new File(["x"], "a.png"), preview: "data:image/png;base64,eA==" },
      },
      banner,
      REGION_DJ,
      NOW,
    );
    const removed = orderedPreview(BANNERS, { ...values, file: "remove" }, banner, REGION_DJ, NOW);

    expect(stored.content.imageSrc).toBe(
      "/api/v1/content/banners/b1/image?region_id=region-dj&v=2026-10-06T00%3A00%3A00Z",
    );
    expect(stored.unsaved).toBe(false);
    expect(chosen.content.imageSrc).toBe("data:image/png;base64,eA==");
    expect(chosen.unsaved).toBe(true);
    expect(removed.content.imageSrc).toBeNull();
  });

  it("says when the item is outside its publish window", () => {
    const values = orderedValues(banner, REGION_DJ.timezone);
    const later = { ...values, publish_from: dayjs("2026-11-01 09:00") };
    const ended = { ...values, publish_to: dayjs("2026-10-01 09:00") };

    expect(orderedPreview(BANNERS, later, banner, REGION_DJ, NOW).hidden).toBe("outsideWindow");
    expect(orderedPreview(BANNERS, ended, banner, REGION_DJ, NOW).hidden).toBe("outsideWindow");
    expect(
      orderedPreview(SPOT_BUBBLES, { ...values, status: false }, null, REGION_DJ, NOW),
    ).toMatchObject({ hidden: "off", unsaved: true });
  });

  it("shows a text popup's body and no image, an image popup no body", () => {
    const popup = notice("p1", { kind: "popup", popup_type: "text", body: "<p>Hi</p>" });
    const values = orderedValues(popup, REGION_DJ.timezone);

    const text = orderedPreview(POPUPS, values, popup, REGION_DJ, NOW);
    const image = orderedPreview(POPUPS, { ...values, popup_type: "image" }, popup, REGION_DJ, NOW);

    expect(text.content).toMatchObject({ popupType: "text", body: "<p>Hi</p>", imageSrc: null });
    expect(image.content).toMatchObject({ popupType: "image", body: null });
  });
});
