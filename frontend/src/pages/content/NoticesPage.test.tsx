// App content > Notices (FR-APP-03) in the whole app: the list with its columns and filters in
// the URL; an administrator registering, editing and deleting a notice, turning checked
// notices OFF at once (FR-LIST-08) and previewing one as the rider app shows it; and a region
// account reading a notice without Save, Delete, checkboxes or the editor's toolbar.
//
// Speed: like the fleet page tests, these skip jsdom's slow visibility checks (D-095).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeAll, beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { fakeNotices, notice } from "../../test/content";

type User = ReturnType<typeof userEvent.setup>;

const NOTICES = [
  notice("n1", { title: "Holiday hours", locale: "en", status: "on" }),
  notice("n2", { title: "운행 시간 안내", locale: "ko", status: "off", created_by_name: null }),
];

function noticesBackend(user = USERS.admin) {
  const fake = fakeNotices(NOTICES);
  fakeBackend({ user, extra: fake.routes });
  return fake.calls;
}

function setupUser(): User {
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

async function editorIn(container: HTMLElement): Promise<HTMLElement> {
  return within(container).findByRole("textbox", { name: "Content", hidden: true });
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

describe("NoticesPage", () => {
  it("lists notices with language and status, and filters by status in the URL", async () => {
    const calls = noticesBackend();
    const user = setupUser();
    const { router } = renderAppAt("/app/notices");

    const first = await rowWith("Holiday hours");
    expect(within(first).getByText("English")).toBeInTheDocument();
    expect(within(first).getByText("ON")).toBeInTheDocument();
    const second = await rowWith("운행 시간 안내");
    expect(within(second).getByText("한국어")).toBeInTheDocument();
    expect(within(second).getByText("OFF")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Export/, hidden: true })).not.toBeInTheDocument();

    await user.click(screen.getByRole("combobox", { name: "Status", hidden: true }));
    await user.click(await screen.findByTitle("OFF"));
    await user.click(screen.getByRole("button", { name: /Search/, hidden: true }));

    await waitFor(() => expect(router.state.location.search).toBe("?status=off"));
    await waitFor(() => expect(calls.listQueries.at(-1)?.get("status")).toBe("off"));
  });

  it("lets an administrator register a notice in the region's language", async () => {
    const calls = noticesBackend();
    const user = setupUser();
    renderAppAt("/app/notices");

    await user.click(await screen.findByRole("button", { name: /Register notice/, hidden: true }));
    const form = await drawer("New notice");
    expect(within(form).getByText("한국어")).toBeInTheDocument(); // the region's language
    await user.click(within(form).getByRole("button", { name: "Save", hidden: true }));
    await waitFor(() =>
      expect(within(form).getAllByText("This field is required.")).toHaveLength(2),
    );

    await user.click(within(form).getByLabelText("Title"));
    await user.paste("Service on the 9th");
    await user.click(await editorIn(form));
    await user.paste("Buses run as usual.");
    await user.click(within(form).getByRole("switch", { hidden: true }));
    await user.click(within(form).getByRole("button", { name: "Save", hidden: true }));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.created).toEqual([
      {
        locale: "ko",
        title: "Service on the 9th",
        body: "<p>Buses run as usual.</p>",
        status: "on",
      },
    ]);
  });

  it("sends only the changed fields and deletes after asking", async () => {
    const calls = noticesBackend();
    const user = setupUser();
    renderAppAt("/app/notices");

    await user.click(await rowWith("Holiday hours"));
    const form = await drawer("Holiday hours");
    expect(await editorIn(form)).toHaveTextContent("Invented test text.");
    expect(within(form).getAllByText(/Demo Admin/, { selector: "td, td *" })).toHaveLength(2);
    await user.click(within(form).getByRole("switch", { hidden: true }));
    await user.click(within(form).getByRole("button", { name: "Save", hidden: true }));
    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.updated).toEqual([{ id: "n1", body: { status: "off" } }]);

    await user.click(await rowWith("Holiday hours"));
    const again = await drawer("Holiday hours");
    await user.click(within(again).getByRole("button", { name: /Delete/, hidden: true }));
    const question = await screen.findByText(/"Holiday hours" is removed from the rider app/);
    const confirm = question.closest(".ant-modal") as HTMLElement;
    await user.click(within(confirm).getByRole("button", { name: /Delete/, hidden: true }));

    expect(await screen.findByText("Notice deleted")).toBeInTheDocument();
    expect(calls.deleted).toEqual(["n1"]);
  });

  it("shows a notice read-only to a region account", async () => {
    noticesBackend(USERS.region);
    const user = setupUser();
    renderAppAt("/app/notices");

    await user.click(await rowWith("운행 시간 안내"));
    const form = await drawer("운행 시간 안내");
    const body = await editorIn(form);

    expect(body).toHaveAttribute("contenteditable", "false");
    expect(within(form).queryByRole("toolbar", { hidden: true })).toBeNull();
    expect(within(form).getByLabelText("Title")).toBeDisabled();
    expect(within(form).queryByRole("button", { name: "Save", hidden: true })).toBeNull();
    expect(within(form).queryByRole("button", { name: /Delete/, hidden: true })).toBeNull();
    expect(screen.queryByRole("button", { name: /Register notice/, hidden: true })).toBeNull();
    expect(screen.queryByRole("checkbox", { name: /^Check/, hidden: true })).toBeNull();
    expect(within(form).getByRole("button", { name: /Preview/, hidden: true })).toBeInTheDocument();
  });

  it("turns checked notices OFF at once, without opening them", async () => {
    const calls = noticesBackend();
    const user = setupUser();
    renderAppAt("/app/notices");

    const first = await screen.findByRole("checkbox", {
      name: 'Check "Holiday hours"',
      hidden: true,
    });
    await user.click(first);
    expect(screen.queryByText("Holiday hours", { selector: ".ant-drawer-title *" })).toBeNull();
    await user.click(
      screen.getByRole("checkbox", { name: 'Check "운행 시간 안내"', hidden: true }),
    );
    const bar = screen.getByRole("toolbar", { name: "Actions on the checked rows", hidden: true });
    expect(within(bar).getByText("2 checked")).toBeInTheDocument();
    await user.click(within(bar).getByRole("button", { name: /Turn OFF/, hidden: true }));
    const question = await screen.findByText("Turn the 2 checked items OFF?", {
      selector: ".ant-modal-confirm-title",
    });
    const confirm = question.closest(".ant-modal") as HTMLElement;
    expect(
      within(confirm).getByText("They are no longer shown in the rider app."),
    ).toBeInTheDocument();
    await user.click(within(confirm).getByRole("button", { name: /Turn OFF/, hidden: true }));

    expect(await screen.findByText("1 item turned OFF")).toBeInTheDocument(); // n2 was OFF
    expect(calls.bulk).toEqual([{ action: "off", ids: ["n1", "n2"] }]);
    await waitFor(() => expect(screen.queryByText("2 checked")).toBeNull());
  });

  it("previews a notice in its own language, with the changes not saved yet", async () => {
    noticesBackend();
    const user = setupUser();
    renderAppAt("/app/notices");

    await user.click(await rowWith("운행 시간 안내"));
    const form = await drawer("운행 시간 안내");
    await editorIn(form);
    await user.clear(within(form).getByLabelText("Title"));
    await user.paste("새 운행 안내");
    await user.click(within(form).getByRole("button", { name: /Preview/, hidden: true }));

    const phone = await screen.findByRole("figure", { name: "Phone screen", hidden: true });
    const dialog = phone.closest(".ant-modal") as HTMLElement;
    expect(within(phone).getByText("새 운행 안내")).toBeInTheDocument();
    expect(within(phone).getByText(/공지사항/)).toBeInTheDocument(); // the app's words in Korean
    expect(within(phone).getByText("test", { selector: "strong" })).toBeInTheDocument();
    expect(within(dialog).getByText("Includes changes not saved yet")).toBeInTheDocument();
    expect(within(dialog).getByText("OFF: the app does not show it.")).toBeInTheDocument();
  });
});
