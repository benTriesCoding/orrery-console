// A rich-text body shown as text, as the rider app shows it (the preview, 10.5). The HTML is
// never put into the page as HTML (no dangerouslySetInnerHTML): DOMParser reads it into an
// inert document, and only the elements the server keeps (D-146) become React elements;
// anything else shows only its text (scripts and styles not even that, as on the server).
// Links keep only an http, https or mailto address and open in a new tab.
import { Fragment, type ReactNode } from "react";

import { isAllowedLink } from "./richText";

const BLOCKS = {
  p: "p",
  h2: "h2",
  h3: "h3",
  ul: "ul",
  ol: "ol",
  li: "li",
  blockquote: "blockquote",
} as const;
const MARKS = { strong: "strong", em: "em", u: "u", s: "s" } as const;
/** Elements whose content is not text to read (the server drops them with their content). */
const DROPPED = new Set(["script", "style", "template", "noscript", "iframe", "object", "svg"]);

function isKey<T extends object>(map: T, key: string): key is Extract<keyof T, string> {
  return Object.hasOwn(map, key);
}

function render(node: Node, key: number): ReactNode {
  if (node.nodeType === Node.TEXT_NODE) {
    return node.textContent;
  }
  if (node.nodeType !== Node.ELEMENT_NODE) {
    return null;
  }
  const element = node as Element;
  const tag = element.tagName.toLowerCase();
  if (DROPPED.has(tag)) {
    return null;
  }
  const children = Array.from(element.childNodes).map(render);
  if (tag === "br") {
    return <br key={key} />;
  }
  if (tag === "hr") {
    return <hr key={key} />;
  }
  if (tag === "a") {
    const href = element.getAttribute("href") ?? "";
    return isAllowedLink(href) ? (
      <a key={key} href={href} target="_blank" rel="noopener noreferrer nofollow">
        {children}
      </a>
    ) : (
      <Fragment key={key}>{children}</Fragment>
    );
  }
  if (isKey(BLOCKS, tag)) {
    const Tag = BLOCKS[tag];
    return <Tag key={key}>{children}</Tag>;
  }
  if (isKey(MARKS, tag)) {
    const Tag = MARKS[tag];
    return <Tag key={key}>{children}</Tag>;
  }
  return <Fragment key={key}>{children}</Fragment>;
}

/** The body's allowed elements as React elements. */
function richTextNodes(html: string | null | undefined): ReactNode[] {
  if (!html) {
    return [];
  }
  const body = new DOMParser().parseFromString(html, "text/html").body;
  return Array.from(body.childNodes).map(render);
}

export function RichTextView({
  html,
  className,
}: {
  html: string | null | undefined;
  className?: string;
}) {
  return <div className={className}>{richTextNodes(html)}</div>;
}
