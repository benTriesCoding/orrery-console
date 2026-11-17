"""Rich text for app content (FR-APP-03): an allow-list HTML cleaner.

Notice bodies arrive as HTML from the console's editor, but the server never trusts the
browser: every body is cleaned here before it is stored, so the rider app and the console
only ever receive these tags:

    p br strong em u s h2 h3 ul ol li blockquote hr
    a  with href only, and only http, https or mailto links

Everything else is removed: other tags (their text stays), scripts and styles (with their
content), comments, event handlers, style and class attributes, and javascript: or data:
links. Links get rel="noopener noreferrer nofollow". nh3 (the Rust "ammonia" cleaner)
parses the HTML the way browsers do, so broken or nested markup cannot slip through.

text_of() gives the text a reader sees, for the "is it empty" and length checks. It counts
exactly what the editor's character counter counts: the characters of the text itself,
with nothing added between paragraphs.
"""

from html.parser import HTMLParser

import nh3

ALLOWED_TAGS = frozenset(
    {"p", "br", "strong", "em", "u", "s", "h2", "h3", "ul", "ol", "li", "blockquote", "hr", "a"}
)
ALLOWED_ATTRIBUTES = {"a": frozenset({"href"})}
URL_SCHEMES = frozenset({"http", "https", "mailto"})
LINK_REL = "noopener noreferrer nofollow"

_CLEANER = nh3.Cleaner(
    tags=set(ALLOWED_TAGS),
    clean_content_tags={"script", "style"},
    attributes={tag: set(names) for tag, names in ALLOWED_ATTRIBUTES.items()},
    url_schemes=set(URL_SCHEMES),
    link_rel=LINK_REL,
    strip_comments=True,
)


def clean_html(value: str) -> str:
    """The HTML with only the allowed tags, attributes and links left, trimmed."""
    return _CLEANER.clean(value).strip()


class _TextCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)  # &lt; and &nbsp; arrive decoded
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def text_of(cleaned: str) -> str:
    """The text of HTML that clean_html() returned: tags removed, entities decoded."""
    collector = _TextCollector()
    collector.feed(cleaned)
    collector.close()
    return "".join(collector.parts)
