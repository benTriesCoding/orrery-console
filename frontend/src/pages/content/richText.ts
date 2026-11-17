// Rich-text bodies of app content (FR-APP-03): the limits the server checks and the text a
// reader sees. The server cleans every body against its own allow-list (D-146); the browser
// only measures it, with the same rule: the characters of the text, nothing added between
// paragraphs (what the editor's counter shows).

/** Most characters of text a body may have (the server's BODY_TEXT_MAX). */
export const BODY_TEXT_MAX = 5000;

/** Most characters of a title (the server's TITLE_MAX). */
export const TITLE_MAX = 200;

/** The link addresses the server keeps (any other link loses its address). */
const LINK_PATTERN = /^(https?:\/\/[^\s]+|mailto:[^\s@]+@[^\s@]+)$/i;

/**
 * The text of an HTML body. DOMParser builds an inert document: nothing in it runs or loads,
 * so measuring a body is safe whatever it contains.
 */
export function htmlText(html: string | null | undefined): string {
  if (!html) {
    return "";
  }
  return new DOMParser().parseFromString(html, "text/html").body.textContent ?? "";
}

/**
 * The body without the empty paragraphs the editor keeps at its end (it always leaves a line
 * to type on after a list or a divider), so a stored body never ends in blank lines.
 */
export function trimTrailingEmpty(html: string): string {
  return html.replace(/(?:<p>(?:<br[^>]*>)?<\/p>)+$/, "");
}

/** True when the body has no visible text (an empty editor gives "<p></p>"). */
export function isBlankHtml(html: string | null | undefined): boolean {
  return htmlText(html).trim() === "";
}

/** True for an address the server keeps on a link: http://, https:// or mailto:. */
export function isAllowedLink(address: string): boolean {
  return LINK_PATTERN.test(address.trim());
}
