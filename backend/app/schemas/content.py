"""Rider-app content and app versions (requirements 5.2; pages in Phase 10).

ContentItem is what the API answers for every kind of content. Each kind has its own
request bodies with its own rules:
- notices (FR-APP-03): language, title, rich-text body, ON/OFF;
- home content, i.e. top banners and spot bubbles (FR-APP-01): language, title, link,
  ON/OFF and a publish window; the image is uploaded on its own (PUT .../image);
- popups (FR-APP-02): as home content, plus a type: an image popup shows its image, a text
  popup a rich-text body;
- FAQ (FR-APP-05): language, category, question (title), rich-text answer (body), ON/OFF.
"""

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
)
from pydantic_core import PydanticCustomError

from app.core.richtext import clean_html, text_of
from app.schemas.common import InputModel, LocaleCode, LongText, RegionScoped, UtcDatetime
from app.schemas.enums import AppKind, AppPlatform, ContentKind, ContentStatus, PopupType

TITLE_MAX = 200
BODY_INPUT_MAX = 100_000
"""Most characters a body may have as sent, before cleaning (keeps the cleaner's work small)."""
BODY_HTML_MAX = 20_000
"""Most characters a body's HTML may have once cleaned (markup included)."""
BODY_TEXT_MAX = 5_000
"""Most characters of text a body may have (what the reader sees; the editor counts it)."""
LINK_MAX = 500
_LINK = re.compile(r"https?://[^\s/?#]+[^\s]*", re.IGNORECASE)


def _check_link(value: str | None) -> str | None:
    """An http or https address, or nothing (an empty text means no link)."""
    if not value:
        return None
    if not _LINK.fullmatch(value):
        raise PydanticCustomError("link_url", "Use an address that starts with https:// or http://")
    return value


LinkUrl = Annotated[
    str | None,
    Field(default=None, max_length=LINK_MAX, description="Where a tap leads (http or https)"),
    AfterValidator(_check_link),
]


def _clean_body(value: str) -> str:
    """Cleaned HTML that has some text and not too much (the codes the UI translates)."""
    cleaned = clean_html(value)
    text = text_of(cleaned)
    if not text.strip():
        raise PydanticCustomError("missing", "Field required")
    if len(text) > BODY_TEXT_MAX:
        raise PydanticCustomError(
            "string_too_long",
            "Text should have at most {max_length} characters",
            {"max_length": BODY_TEXT_MAX},
        )
    # Checked on the cleaned HTML, so checking a stored body again always passes.
    if len(cleaned) > BODY_HTML_MAX:
        raise PydanticCustomError(
            "html_too_long",
            "Too much formatting; at most {max} characters of HTML",
            {"max": BODY_HTML_MAX},
        )
    return cleaned


RichTextBody = Annotated[
    str,
    Field(
        max_length=BODY_INPUT_MAX,
        description=(
            "HTML. Kept: p br strong em u s h2 h3 ul ol li blockquote hr, and a with an "
            "http, https or mailto href; everything else is removed before storing. "
            f"At most {BODY_TEXT_MAX} characters of text and {BODY_HTML_MAX} of HTML."
        ),
    ),
    AfterValidator(_clean_body),
]


class ContentItem(RegionScoped):
    kind: ContentKind
    locale: LocaleCode
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    body: str | None = Field(default=None, description="Cleaned HTML (notices, popups, FAQ)")
    image_url: str | None = None
    link_url: str | None = None
    category: str | None = Field(default=None, max_length=40, description="FAQ only")
    popup_type: PopupType | None = Field(default=None, description="Popups only")
    status: ContentStatus = ContentStatus.OFF
    sort_order: int = 0
    publish_from: UtcDatetime | None = None
    publish_to: UtcDatetime | None = None
    created_by: str | None = Field(default=None, description="Console user who registered it")
    updated_by: str | None = Field(default=None, description="Console user who last changed it")
    created_by_name: str | None = None
    updated_by_name: str | None = None


class NoticeIn(InputModel):
    """POST /content/notices (and a PATCH merged with the stored notice)."""

    locale: LocaleCode = Field(description="The language the notice is written in")
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    body: RichTextBody
    status: ContentStatus = ContentStatus.OFF


class NoticeUpdate(BaseModel):
    """PATCH /content/notices/{id}: only the fields to change; the result is checked as a
    NoticeIn, so the rules are the same as on create."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    locale: str | None = None
    title: str | None = None
    body: str | None = None
    status: ContentStatus | None = None


class _Windowed(InputModel):
    """The publish window: shown from publish_from until publish_to (either may be open)."""

    publish_from: UtcDatetime | None = Field(default=None, description="Shown from (UTC)")
    publish_to: UtcDatetime | None = Field(default=None, description="Shown until (UTC)")

    @field_validator("publish_to")
    @classmethod
    def _after_start(cls, value: datetime | None, info: ValidationInfo) -> datetime | None:
        start = info.data.get("publish_from")
        if value is not None and start is not None and value <= start:
            raise PydanticCustomError("window_order", "The end must be after the start")
        return value


class HomeContentIn(_Windowed):
    """POST /content/banners and /content/spot-bubbles (and a PATCH merged with the stored
    item). The image is uploaded with PUT .../image once the item exists."""

    locale: LocaleCode = Field(description="The language of the rider app that shows it")
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    link_url: LinkUrl = None
    status: ContentStatus = ContentStatus.OFF


class HomeContentUpdate(BaseModel):
    """PATCH /content/banners/{id} and /content/spot-bubbles/{id}: only the fields to change;
    the result is checked as a HomeContentIn."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    locale: str | None = None
    title: str | None = None
    link_url: str | None = None
    status: ContentStatus | None = None
    publish_from: datetime | None = None
    publish_to: datetime | None = None


CATEGORY_MAX = 40


class PopupIn(_Windowed):
    """POST /content/popups (and a PATCH merged with the stored popup). An image popup needs
    its image to be ON; a text popup needs a body (an image popup's body is dropped)."""

    locale: LocaleCode = Field(description="The language of the rider app that shows it")
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    popup_type: PopupType = Field(description="image: shows its image; text: shows its body")
    body: str | None = Field(
        default=None,
        max_length=BODY_INPUT_MAX,
        validate_default=True,
        description="Text popups only: HTML, cleaned like a notice's body",
    )
    link_url: LinkUrl = None
    status: ContentStatus = ContentStatus.OFF

    @field_validator("body")
    @classmethod
    def _body_for_type(cls, value: str | None, info: ValidationInfo) -> str | None:
        if info.data.get("popup_type") != PopupType.TEXT:
            return None
        if value is None:
            raise PydanticCustomError("missing", "Field required")
        return _clean_body(value)


class PopupUpdate(BaseModel):
    """PATCH /content/popups/{id}: only the fields to change; checked as a PopupIn."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    locale: str | None = None
    title: str | None = None
    popup_type: PopupType | None = None
    body: str | None = None
    link_url: str | None = None
    status: ContentStatus | None = None
    publish_from: datetime | None = None
    publish_to: datetime | None = None


class FaqIn(InputModel):
    """POST /content/faq (and a PATCH merged with the stored item): a question (title) and its
    rich-text answer (body) in one language and category."""

    locale: LocaleCode = Field(description="The language the question is written in")
    category: str = Field(min_length=1, max_length=CATEGORY_MAX, examples=["Booking"])
    title: str = Field(min_length=1, max_length=TITLE_MAX, description="The question")
    body: RichTextBody = Field(description="The answer")
    status: ContentStatus = ContentStatus.OFF


class FaqUpdate(BaseModel):
    """PATCH /content/faq/{id}: only the fields to change; checked as a FaqIn."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    locale: str | None = None
    category: str | None = None
    title: str | None = None
    body: str | None = None
    status: ContentStatus | None = None


class MoveIn(InputModel):
    """Move an item one place up or down among the items of its kind and language."""

    direction: Literal["up", "down"]


BULK_MAX = 100
"""Most items one bulk action may change (a page of the list at its largest)."""


class BulkIn(InputModel):
    """POST /content/<kind>/bulk (FR-LIST-08): one action on the checked items. Every item
    must exist, or nothing changes (404); turning ON checks every item first (422)."""

    action: Literal["on", "off", "delete"] = Field(
        description="on or off: set the status (app_content.edit); delete (app_content.delete)"
    )
    ids: list[str] = Field(min_length=1, max_length=BULK_MAX, description="The checked items")

    @field_validator("ids")
    @classmethod
    def _unique(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


class BulkResult(BaseModel):
    """What a bulk action did."""

    action: Literal["on", "off", "delete"]
    changed: int = Field(description="Items changed; items already ON (or OFF) are not counted")


class ContentPublication(BaseModel):
    """One Publish: what was sent to the rider app, when and by whom (FR-APP-01)."""

    kind: ContentKind
    published_at: UtcDatetime
    published_by: str | None = None
    published_by_name: str | None = None
    item_count: int = Field(description="Items sent: every ON item, in order")


class PublicationState(BaseModel):
    """The last Publish of a kind and whether the items changed since (GET .../publication)."""

    last: ContentPublication | None = None
    changed: bool = Field(description="The ON items or their order differ from the last Publish")
    item_count: int = Field(description="ON items a Publish would send now")


class AppVersion(RegionScoped):
    app: AppKind
    platform: AppPlatform
    version_name: str = Field(max_length=20, examples=["1.4.2"])
    version_code: int = Field(ge=1)
    min_required_code: int = Field(ge=1)
    download_url: str
    released_at: UtcDatetime = Field(description="When it was registered (the upload date)")
    release_notes: LongText | None = None
    created_by: str | None = Field(default=None, description="Console user who registered it")
    created_by_name: str | None = None


VERSION_CODE_MAX = 2_100_000_000
"""The highest version code the app stores accept (Android's limit)."""
RELEASE_NOTES_MAX = 2_000
_VERSION_NAME = r"^[0-9A-Za-z][0-9A-Za-z.+\-]*$"
_HTTPS = re.compile(r"https://[^\s/?#]+[^\s]*", re.IGNORECASE)


def _check_download(value: str) -> str:
    if not _HTTPS.fullmatch(value):
        raise PydanticCustomError("https_url", "Use an address that starts with https://")
    return value


class AppVersionIn(InputModel):
    """POST /app-versions (FR-APP-04): a new release of an app on one platform. Versions are
    registered, never edited (D-156); the code must be higher than every earlier one for
    the same app and platform, which the API checks."""

    app: AppKind
    platform: AppPlatform
    version_name: str = Field(
        min_length=1, max_length=20, pattern=_VERSION_NAME, examples=["1.4.2"]
    )
    version_code: int = Field(ge=1, le=VERSION_CODE_MAX, description="The build number")
    min_required_code: int = Field(
        ge=1, le=VERSION_CODE_MAX, description="Older builds must update before use"
    )
    download_url: Annotated[str, Field(max_length=LINK_MAX), AfterValidator(_check_download)]
    release_notes: str | None = Field(default=None, max_length=RELEASE_NOTES_MAX)

    @field_validator("min_required_code")
    @classmethod
    def _not_above_version(cls, value: int, info: ValidationInfo) -> int:
        version = info.data.get("version_code")
        if version is not None and value > version:
            raise PydanticCustomError(
                "min_above_version",
                "Must be at most the version code ({max})",
                {"max": version},
            )
        return value

    @field_validator("release_notes")
    @classmethod
    def _empty_is_none(cls, value: str | None) -> str | None:
        return value or None
