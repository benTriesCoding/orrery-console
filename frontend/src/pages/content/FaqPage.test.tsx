// App content > FAQ (FR-APP-05) in the whole app: the category column and filter (in the URL),
// registering a question in a category, and a region account reading an answer.
//
// Speed: like the fleet page tests, these skip jsdom's slow visibility checks (D-095).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeAll, beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { fakeArticles, notice } from "../../test/content";

const FAQ = [
  notice("f1", { kind: "faq", category: "Booking", title: "How do I call a bus?", locale: "en" }),
  notice("f2", {
    kind: "faq",
    category: "Service",
    title: "When do buses run?",
    body: "<p>Every day from <strong>06:00</strong>.</p>",
    locale: "en",
    status: "off",
  }),
];

function faqBackend(user = USERS.admin) {
  const fake = fakeArticles("faq", "faq", FAQ);
  fakeBackend({ user, extra: fake.routes });
  return fake.calls;
}

function setupUser() {
  return userEvent.setup({ pointerEventsCheck: PointerEventsCheckLevel.Never });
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

// The editor is lazy-loaded (D-148). Load it once up front, so a test does not wait for the
// first, slow import of TipTap on a busy machine while it looks for the editing area.
beforeAll(async () => {
  await import("./RichTextEditor");
}, 60_000);

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("FaqPage", () => {
  it("lists questions with their category and filters by category in the URL", async () => {
    const calls = faqBackend();
    const user = setupUser();
    const { router } = renderAppAt("/app/faq");

    const first = await rowWith("How do I call a bus?");
    expect(within(first).getByText("Booking")).toBeInTheDocument();
    expect(within(await rowWith("When do buses run?")).getByText("OFF")).toBeInTheDocument();

    await user.click(screen.getByRole("combobox", { name: "Category", hidden: true }));
    await user.click(await screen.findByTitle("Service"));
    await user.click(screen.getByRole("button", { name: /Search/, hidden: true }));

    await waitFor(() => expect(router.state.location.search).toBe("?category=Service"));
    await waitFor(() => expect(calls.listQueries.at(-1)?.get("category")).toBe("Service"));
  });

  it("registers a question in a category in use", async () => {
    const calls = faqBackend();
    const user = setupUser();
    renderAppAt("/app/faq?locale=en");

    await user.click(await screen.findByRole("button", { name: /Register FAQ/, hidden: true }));
    const form = await drawer("New FAQ");
    await user.click(within(form).getByRole("combobox", { name: "Category", hidden: true }));
    await user.keyboard("Boo");
    await user.click(await screen.findByTitle("Booking"));
    await user.click(within(form).getByLabelText("Question"));
    await user.paste("Can I book ahead?");
    await user.click(await within(form).findByRole("textbox", { name: "Answer", hidden: true }));
    await user.paste("Yes.");
    await user.click(within(form).getByRole("button", { name: "Save", hidden: true }));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.created).toEqual([
      {
        locale: "en",
        category: "Booking",
        title: "Can I book ahead?",
        body: "<p>Yes.</p>",
        status: "off",
      },
    ]);
  });

  it("shows an answer read-only to a region account", async () => {
    faqBackend(USERS.region);
    const user = setupUser();
    renderAppAt("/app/faq");

    await user.click(await rowWith("When do buses run?"));
    const form = await drawer("When do buses run?");

    const answer = await within(form).findByRole("textbox", { name: "Answer", hidden: true });
    await waitFor(() => expect(answer).toHaveTextContent("Every day from 06:00."));
    expect(answer).toHaveAttribute("contenteditable", "false");
    expect(within(form).queryByRole("button", { name: "Save", hidden: true })).toBeNull();
    expect(screen.queryByRole("button", { name: /Register FAQ/, hidden: true })).toBeNull();
  });
});
