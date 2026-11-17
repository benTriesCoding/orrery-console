// App content > Home content (FR-APP-01, FR-LIST-09) in the whole app: the two tabs in the URL,
// Publish, ▲/▼ once a language is chosen, registering a banner with its image (registered OFF,
// image uploaded, then turned ON), and a region account that may only look.
//
// Speed: like the fleet page tests, these skip jsdom's slow visibility checks (D-095).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { fakeOrderedContent, notice } from "../../test/content";

type User = ReturnType<typeof userEvent.setup>;

const BANNERS = [
  notice("b1", {
    kind: "banner",
    body: null,
    title: "Holiday hours",
    image_url: "local:b1.png",
    status: "on",
  }),
  notice("b2", { kind: "banner", body: null, title: "Draft banner", status: "off" }),
];
const BUBBLES = [notice("s1", { kind: "spot_bubble", body: null, title: "Reserve a ride" })];

function homeBackend(user = USERS.admin) {
  const banners = fakeOrderedContent("banners", "banner", BANNERS);
  const bubbles = fakeOrderedContent("spot-bubbles", "spot_bubble", BUBBLES);
  fakeBackend({ user, extra: { ...banners.routes, ...bubbles.routes } });
  return { banners: banners.calls, bubbles: bubbles.calls };
}

function setupUser(): User {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
}

function button(name: string | RegExp, container: HTMLElement = document.body): HTMLElement {
  return within(container).getByRole("button", { name, hidden: true });
}

async function rowWith(text: string): Promise<HTMLElement> {
  return (await screen.findByText(text, { selector: "td, td *" })).closest("tr") as HTMLElement;
}

async function drawer(title: string): Promise<HTMLElement> {
  const heading = await screen.findByText(title, {
    selector: ".ant-drawer-title, .ant-drawer-title *",
  });
  return heading.closest(".ant-drawer-content") as HTMLElement;
}

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("HomeContentPage", () => {
  it("lists banners with their image and what the app shows, and switches tabs", async () => {
    const calls = homeBackend();
    const user = setupUser();
    const { router } = renderAppAt("/app/home");

    const first = await rowWith("Holiday hours");
    expect(within(first).getByRole("img", { name: "Holiday hours", hidden: true })).toHaveAttribute(
      "src",
      expect.stringContaining("/api/v1/content/banners/b1/image?region_id=region-dj"),
    );
    expect(within(first).getByText("Showing")).toBeInTheDocument();
    expect(within(await rowWith("Draft banner")).getByText("OFF")).toBeInTheDocument();
    expect(await screen.findByText("Not published yet")).toBeInTheDocument();
    expect(screen.getByText("Changes not published")).toBeInTheDocument();
    // The order is per language: without one there is no ▲/▼, only a hint.
    expect(screen.queryByRole("button", { name: /Move "Holiday hours"/, hidden: true })).toBeNull();
    expect(screen.getByText(/To change the order, choose a language/)).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Spot bubbles", hidden: true }));

    await waitFor(() => expect(router.state.location.search).toBe("?tab=spot_bubbles"));
    expect(await rowWith("Reserve a ride")).toBeInTheDocument();
    expect(calls.bubbles.listQueries).not.toHaveLength(0);
  });

  it("publishes after asking, and says when it was published", async () => {
    const calls = homeBackend();
    const user = setupUser();
    renderAppAt("/app/home");

    await rowWith("Holiday hours");
    await user.click(button(/Publish/));
    const question = await screen.findAllByText("Publish 1 item to the rider app?");
    const dialog = question.at(-1)?.closest(".ant-modal") as HTMLElement;
    await user.click(button(/Publish/, dialog));

    expect(await screen.findByText("Published 1 item")).toBeInTheDocument();
    expect(calls.banners.publishes).toBe(1);
    expect(
      await screen.findByText(/Last published .* by Demo Admin \(1 item\)/),
    ).toBeInTheDocument();
  });

  it("offers ▲/▼ once a language is chosen and moves an item", async () => {
    const calls = homeBackend();
    const user = setupUser();
    renderAppAt("/app/home?locale=en");
    const row = await rowWith("Holiday hours");
    expect(button('Move "Holiday hours" up', row)).toBeDisabled(); // already first
    await user.click(button('Move "Holiday hours" down', row));

    await waitFor(() => expect(calls.banners.moves).toEqual([{ id: "b1", direction: "down" }]));
  });

  it("registers a banner OFF, uploads its image, then turns it ON", async () => {
    const calls = homeBackend();
    const append = vi.spyOn(FormData.prototype, "append");
    const user = setupUser();
    renderAppAt("/app/home?locale=en");

    await user.click(await screen.findByRole("button", { name: /Register banner/, hidden: true }));
    const form = await drawer("New top banner");
    await user.click(within(form).getByLabelText("Title"));
    await user.paste("Service on the 9th");
    await user.click(within(form).getByRole("switch", { hidden: true }));
    await user.click(button("Save", form));
    expect(
      await within(form).findByText("Add an image before turning this ON."),
    ).toBeInTheDocument();

    const chooser = form.querySelector("input[type=file]") as HTMLInputElement;
    await user.upload(chooser, new File(["png"], "banner.png", { type: "image/png" }));
    expect(
      await within(form).findByRole("img", { name: "top banner", hidden: true }),
    ).toHaveAttribute("src", expect.stringMatching(/^data:image\/png/));
    await user.click(button("Save", form));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.banners.created).toEqual([
      {
        locale: "en",
        title: "Service on the 9th",
        link_url: null,
        status: "off",
        publish_from: null,
        publish_to: null,
      },
    ]);
    expect(calls.banners.uploads).toEqual(["new-banners"]);
    expect(append).toHaveBeenCalledWith("file", expect.objectContaining({ name: "banner.png" }));
    expect(calls.banners.updated).toEqual([{ id: "new-banners", body: { status: "on" } }]);
  });

  it("shows a region account the lists without Publish, Register or ▲/▼", async () => {
    homeBackend(USERS.region);
    const user = setupUser();
    renderAppAt("/app/home?locale=en");

    await user.click(await rowWith("Holiday hours"));
    const form = await drawer("Holiday hours");

    expect(within(form).getByLabelText("Title")).toBeDisabled();
    expect(
      within(form).queryByRole("button", { name: /Choose image|Replace image/, hidden: true }),
    ).toBeNull();
    expect(within(form).queryByRole("button", { name: "Save", hidden: true })).toBeNull();
    expect(screen.queryByRole("button", { name: /Publish/, hidden: true })).toBeNull();
    expect(screen.queryByRole("button", { name: /Register banner/, hidden: true })).toBeNull();
    expect(screen.queryByRole("button", { name: /Move "/, hidden: true })).toBeNull();
  });
});
