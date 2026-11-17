// App content > Popups (FR-APP-02) in the whole app: the type column, registering a text popup
// ON in one request (it needs no image), the image field hidden for text popups, a popup's
// preview over the rider app's home screen in its own language, and a bulk ON refused for
// want of an image (FR-LIST-08).
//
// Speed: like the fleet page tests, these skip jsdom's slow visibility checks (D-095).
import { screen, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeAll, beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend } from "../../test/backend";
import { fakeOrderedContent, notice } from "../../test/content";
import { problemResponse } from "../../test/fetch";

const POPUPS = [
  notice("p1", {
    kind: "popup",
    popup_type: "image",
    title: "Try the app",
    image_url: "local:p1.png",
    body: null,
  }),
  notice("p2", { kind: "popup", popup_type: "text", title: "Holiday hours", body: "<p>Hi</p>" }),
];

async function rowWith(text: string): Promise<HTMLElement> {
  return (await screen.findByText(text, { selector: "td, td *" })).closest("tr") as HTMLElement;
}

async function drawer(title: string): Promise<HTMLElement> {
  const heading = await screen.findByText(title, {
    selector: ".ant-drawer-title, .ant-drawer-title *",
  });
  return heading.closest(".ant-drawer-content") as HTMLElement;
}

// The editor is lazy-loaded (D-148). Load it once up front, so a test does not wait for the
// first, slow import of TipTap on a busy machine while it looks for the editing area.
beforeAll(async () => {
  await import("./RichTextEditor");
}, 60_000);

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("PopupsPage", () => {
  it("shows each popup's image, or Text for a text popup", async () => {
    fakeBackend({ extra: fakeOrderedContent("popups", "popup", POPUPS).routes });
    renderAppAt("/app/popups");

    const image = await rowWith("Try the app");
    expect(within(image).getByRole("img", { name: "Try the app", hidden: true })).toHaveAttribute(
      "src",
      expect.stringContaining("/api/v1/content/popups/p1/image"),
    );
    expect(within(await rowWith("Holiday hours")).getByText("Text")).toBeInTheDocument();
  });

  it("registers a text popup ON in one request, without an image", async () => {
    const fake = fakeOrderedContent("popups", "popup", POPUPS);
    fakeBackend({ extra: fake.routes });
    const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
    renderAppAt("/app/popups?locale=en");

    await user.click(await screen.findByRole("button", { name: /Register popup/, hidden: true }));
    const form = await drawer("New popup");
    await user.click(within(form).getByLabelText("Title"));
    await user.paste("Service note");
    await user.click(within(form).getByRole("radio", { name: "Text", hidden: true }));
    expect(within(form).queryByRole("button", { name: "Choose image", hidden: true })).toBeNull();
    await user.click(await within(form).findByRole("textbox", { name: "Content", hidden: true }));
    await user.paste("Buses run as usual.");
    await user.click(within(form).getByRole("switch", { hidden: true }));
    await user.click(within(form).getByRole("button", { name: "Save", hidden: true }));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(fake.calls.created).toEqual([
      {
        locale: "en",
        title: "Service note",
        link_url: null,
        status: "on",
        publish_from: null,
        publish_to: null,
        popup_type: "text",
        body: "<p>Buses run as usual.</p>",
      },
    ]);
    expect(fake.calls.uploads).toEqual([]);
    expect(fake.calls.updated).toEqual([]);
  });

  it("previews a text popup over the home screen in the popup's language", async () => {
    const korean = notice("p3", {
      kind: "popup",
      popup_type: "text",
      locale: "ko",
      title: "연휴 운행 안내",
      body: "<p>평소와 같이 <strong>운행</strong>합니다.</p>",
      status: "on",
    });
    fakeBackend({ extra: fakeOrderedContent("popups", "popup", [korean]).routes });
    const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
    renderAppAt("/app/popups");

    await user.click(await rowWith("연휴 운행 안내"));
    const form = await drawer("연휴 운행 안내");
    await user.click(within(form).getByRole("button", { name: /Preview/, hidden: true }));

    const phone = await screen.findByRole("figure", { name: "Phone screen", hidden: true });
    expect(within(phone).getByText("연휴 운행 안내")).toBeInTheDocument();
    expect(within(phone).getByText("운행", { selector: "strong" })).toBeInTheDocument();
    expect(within(phone).getByText("닫기")).toBeInTheDocument();
    expect(within(phone).getByText("오늘 하루 보지 않기")).toBeInTheDocument();
    expect(within(phone).getByText("홈")).toBeInTheDocument(); // the home screen behind it
    const dialog = phone.closest(".ant-modal") as HTMLElement;
    expect(within(dialog).queryByText("Includes changes not saved yet")).toBeNull();
  });

  it("says why checked popups could not be turned ON", async () => {
    const fake = fakeOrderedContent("popups", "popup", POPUPS);
    fake.routes["POST /api/v1/content/popups/bulk"] = () =>
      problemResponse(422, "validation", {
        errors: [{ field: "ids", message: "-", code: "images_required", params: { count: 1 } }],
      });
    fakeBackend({ extra: fake.routes });
    const user = userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
    renderAppAt("/app/popups");

    // The first one is in the header; antd copies the header into a hidden measuring row.
    const [checkAll] = await screen.findAllByRole("checkbox", {
      name: "Check every row on this page",
      hidden: true,
    });
    await user.click(checkAll as HTMLElement);
    const bar = screen.getByRole("toolbar", { name: "Actions on the checked rows", hidden: true });
    expect(within(bar).getByText("2 checked")).toBeInTheDocument();
    await user.click(within(bar).getByRole("button", { name: /Turn ON/, hidden: true }));
    const question = await screen.findByText("Turn the 2 checked items ON?", {
      selector: ".ant-modal-confirm-title",
    });
    expect(
      within(question.closest(".ant-modal") as HTMLElement).getByText(
        "They are shown in the rider app at once (home content and popups: after the next Publish).",
      ),
    ).toBeInTheDocument();
    await user.click(
      within(question.closest(".ant-modal") as HTMLElement).getByRole("button", {
        name: /Turn ON/,
        hidden: true,
      }),
    );

    expect(
      await screen.findByText("1 of the checked items needs an image before it can be ON."),
    ).toBeInTheDocument();
    expect(within(bar).getByText("2 checked")).toBeInTheDocument(); // still checked, to fix
  });
});
