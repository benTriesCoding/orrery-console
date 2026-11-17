// RichTextView: a stored body as React elements, never as HTML put into the page.
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { RichTextView } from "./RichTextView";

function view(html: string): HTMLElement {
  return render(<RichTextView html={html} />).container.firstElementChild as HTMLElement;
}

describe("RichTextView", () => {
  it("keeps the formatting the server keeps", () => {
    const root = view(
      "<h2>Title</h2><p>A <strong>b</strong> <em>c</em> <u>d</u> <s>e</s><br>f</p>" +
        "<ul><li>one</li></ul><ol><li>two</li></ol><blockquote><p>q</p></blockquote><hr>",
    );

    expect(root.innerHTML).toBe(
      "<h2>Title</h2><p>A <strong>b</strong> <em>c</em> <u>d</u> <s>e</s><br>f</p>" +
        "<ul><li>one</li></ul><ol><li>two</li></ol><blockquote><p>q</p></blockquote><hr>",
    );
  });

  it("shows only the text of anything else, and nothing runs or loads", () => {
    const root = view(
      '<p onclick="alert(1)" style="color:red">Hi <img src="x" onerror="alert(2)">' +
        "<script>alert(3)</script><span>there</span></p><iframe src='x'></iframe>",
    );

    expect(root.innerHTML).toBe("<p>Hi there</p>");
    expect(root.querySelector("img, script, iframe, [onclick], [style]")).toBeNull();
  });

  it("keeps only http, https and mailto links, opening in a new tab", () => {
    const root = view(
      '<p><a href="https://example.test/a">safe</a> <a href="javascript:alert(1)">bad</a></p>',
    );

    const links = root.querySelectorAll("a");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "https://example.test/a");
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer nofollow");
    expect(root).toHaveTextContent("safe bad");
  });

  it("shows nothing for an empty body", () => {
    expect(view("").innerHTML).toBe("");
  });
});
