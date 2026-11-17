// Customer center > Inquiries (FR-CS-04) in the whole app: the list with its columns and the
// "Waiting for an answer" tab in the URL; a counselor answering an inquiry; and a role that may
// only look reading the inquiry without the answer editor.
//
// Speed: like the fleet page tests, these skip jsdom's slow visibility checks (D-095).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent, { PointerEventsCheckLevel } from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { apiSession } from "../../api/session";
import { applyLocale } from "../../i18n";
import { renderAppAt } from "../../test/app";
import { fakeBackend, USERS } from "../../test/backend";
import { fakeInquiries, inquiry } from "../../test/riders";

type User = ReturnType<typeof userEvent.setup>;

const INQUIRIES = [
  inquiry("q1"),
  inquiry("q2", {
    type: "usage",
    title: "Service hours",
    status: "answered",
    answer: "Until 10 pm.",
    answered_by: "user-admin",
    answered_at: "2026-10-09T01:00:00Z",
    answered_by_name: "Demo Admin",
  }),
];

function inquiriesBackend(user = USERS.counselor) {
  const fake = fakeInquiries(INQUIRIES);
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

beforeEach(() => {
  apiSession.setCsrfToken(null);
  applyLocale("en");
});

describe("InquiriesPage", () => {
  it("lists inquiries and filters by the waiting tab", async () => {
    const calls = inquiriesBackend();
    const user = setupUser();
    const { router } = renderAppAt("/support/inquiries");

    const first = await rowWith("Lost umbrella");
    for (const text of ["DJ000101", "Lost item", "Waiting for an answer"]) {
      expect(within(first).getByText(text)).toBeInTheDocument();
    }
    expect(within(await rowWith("Service hours")).getByText("Answered")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Waiting for an answer", hidden: true }));
    await waitFor(() => expect(router.state.location.search).toBe("?status=pending"));
    await waitFor(() => expect(calls.listQueries.at(-1)?.get("status")).toBe("pending"));
  });

  it("lets a counselor answer an inquiry", async () => {
    const calls = inquiriesBackend();
    const user = setupUser();
    renderAppAt("/support/inquiries");

    await user.click(await rowWith("Lost umbrella"));
    const details = await drawer("Inquiry from DJ000101");
    expect(within(details).getByText("I left my umbrella in V1.")).toBeInTheDocument();
    await user.click(within(details).getByLabelText("Answer"));
    await user.paste("It is waiting at the depot.");
    await user.click(within(details).getByRole("button", { name: "Save answer", hidden: true }));

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(calls.answers).toEqual([{ id: "q1", answer: "It is waiting at the depot." }]);
  });

  it("shows the answer read-only to a role that may only look", async () => {
    inquiriesBackend(USERS.region);
    const user = setupUser();
    renderAppAt("/support/inquiries");

    await user.click(await rowWith("Service hours"));
    const details = await drawer("Inquiry from DJ000101");

    expect(within(details).getByLabelText("Answer")).toHaveValue("Until 10 pm.");
    expect(within(details).getByLabelText("Answer")).toBeDisabled();
    expect(within(details).getByText(/Demo Admin/)).toBeInTheDocument();
    expect(within(details).queryByRole("button", { name: "Save answer", hidden: true })).toBeNull();
  });
});
