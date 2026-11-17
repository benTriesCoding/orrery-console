// The rich-text editor (FR-APP-03): stored bodies show through the editor's own elements only,
// typing and the toolbar report HTML, links take only the addresses the server keeps, and the
// read-only view has no toolbar.
import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { applyLocale } from "../../i18n";
import { renderWithQuery } from "../../test/render";
import RichTextEditor from "./RichTextEditor";

function Harness({
  initial,
  editable = true,
  onChange,
}: {
  initial: string;
  editable?: boolean;
  onChange?: (html: string) => void;
}) {
  const [value, setValue] = useState(initial);
  return (
    <RichTextEditor
      label="Content"
      value={value}
      editable={editable}
      onChange={(html) => {
        setValue(html);
        onChange?.(html);
      }}
    />
  );
}

function area(): HTMLElement {
  return screen.getByRole("textbox", { name: "Content" });
}

beforeEach(() => {
  applyLocale("en");
});

describe("RichTextEditor", () => {
  it("shows a stored body through its own elements and drops anything else", async () => {
    renderWithQuery(
      <Harness
        initial={
          '<h2>Hours</h2><p>Open <strong>daily</strong><img src="x" onerror="alert(1)"></p>' +
          "<script>alert(1)</script><ul><li><p>06:00</p></li></ul>"
        }
      />,
    );

    await waitFor(() => expect(area()).toHaveTextContent("HoursOpen daily06:00"));
    expect(area().querySelector("h2")).toHaveTextContent("Hours");
    expect(area().querySelector("strong")).toHaveTextContent("daily");
    expect(area().querySelector("img, script")).toBeNull();
    expect(screen.getByRole("toolbar", { name: "Formatting" })).toBeInTheDocument();
  });

  // jsdom drops some typed characters inside ProseMirror, so the text is pasted (one event);
  // typing itself is checked in a real browser (D-148).
  it("reports new text and formatting as HTML", async () => {
    const changed = vi.fn();
    const user = userEvent.setup();
    renderWithQuery(<Harness initial="" onChange={changed} />);

    await user.click(area());
    await user.paste("Hello");
    await waitFor(() => expect(changed).toHaveBeenLastCalledWith("<p>Hello</p>"));
    await user.keyboard("{Control>}a{/Control}");
    await user.click(screen.getByRole("button", { name: "Bold" }));

    await waitFor(() => expect(changed).toHaveBeenLastCalledWith("<p><strong>Hello</strong></p>"));
    expect(screen.getByRole("button", { name: "Bold" })).toHaveAttribute("aria-pressed", "true");
  });

  it("links the selected text only to https, http or mailto addresses", async () => {
    const changed = vi.fn();
    const user = userEvent.setup();
    renderWithQuery(<Harness initial="<p>Timetable</p>" onChange={changed} />);
    await waitFor(() => expect(area()).toHaveTextContent("Timetable"));

    await user.click(area());
    await user.keyboard("{Control>}a{/Control}");
    await user.click(screen.getByRole("button", { name: "Link" }));
    const address = await screen.findByLabelText("Address");
    await user.type(address, "javascript:alert(1)");
    await user.click(screen.getByRole("button", { name: "Apply" }));
    expect(
      await screen.findByText("Enter an address that starts with https://, http:// or mailto:."),
    ).toBeInTheDocument();

    await user.clear(address);
    await user.type(address, "https://example.com/times");
    await act(async () => {
      await user.click(screen.getByRole("button", { name: "Apply" }));
    });

    await waitFor(() =>
      expect(changed).toHaveBeenLastCalledWith(
        '<p><a rel="noopener noreferrer nofollow" href="https://example.com/times">Timetable</a></p>',
      ),
    );
  });

  it("is read-only without a toolbar when not editable", async () => {
    renderWithQuery(<Harness initial="<p>Read me</p>" editable={false} />);

    await waitFor(() => expect(area()).toHaveTextContent("Read me"));
    expect(area()).toHaveAttribute("contenteditable", "false");
    expect(screen.queryByRole("toolbar")).not.toBeInTheDocument();
  });
});
