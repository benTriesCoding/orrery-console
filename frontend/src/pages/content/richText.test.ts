// The text of rich-text bodies (measured like the server) and the link addresses it keeps.
import { describe, expect, it } from "vitest";

import { htmlText, isAllowedLink, isBlankHtml, trimTrailingEmpty } from "./richText";

describe("rich-text helpers", () => {
  it("counts only the text, with nothing added between paragraphs", () => {
    expect(htmlText("<p>1 &lt; 2</p><p><strong>ab</strong><br>c</p>")).toBe("1 < 2abc");
    expect(htmlText(null)).toBe("");
  });

  it("treats an empty editor, spaces and dividers as blank", () => {
    expect(isBlankHtml("<p></p>")).toBe(true);
    expect(isBlankHtml("<p>&nbsp;</p><hr>")).toBe(true);
    expect(isBlankHtml("")).toBe(true);
    expect(isBlankHtml("<p>x</p>")).toBe(false);
  });

  it("drops the empty lines the editor keeps at the end, and only those", () => {
    expect(trimTrailingEmpty("<p>a</p><ul><li><p>b</p></li></ul><p></p><p><br></p>")).toBe(
      "<p>a</p><ul><li><p>b</p></li></ul>",
    );
    expect(trimTrailingEmpty("<p></p><p>a</p>")).toBe("<p></p><p>a</p>");
    expect(trimTrailingEmpty("<p>a</p>")).toBe("<p>a</p>");
  });

  it("measures without running anything in the body", () => {
    const html = '<img src="x" onerror="window.__ran = true"><p>ok</p>';

    expect(htmlText(html)).toBe("ok");
    expect((window as { __ran?: boolean }).__ran).toBeUndefined();
  });

  it("allows only https, http and mailto links", () => {
    expect(isAllowedLink("https://example.com/a?b=c")).toBe(true);
    expect(isAllowedLink(" http://example.com ")).toBe(true);
    expect(isAllowedLink("mailto:help@example.com")).toBe(true);
    expect(isAllowedLink("javascript:alert(1)")).toBe(false);
    expect(isAllowedLink("data:text/html,hi")).toBe(false);
    expect(isAllowedLink("example.com")).toBe(false);
    expect(isAllowedLink("https://")).toBe(false);
  });
});
