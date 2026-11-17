"""Rider-app content in the console store (FR-APP-01..05): list, read, create, edit, delete.

Content is console data (Q-3 default: written here, not in the dispatch system); the
API (app/api/v1/content.py) checks permissions, the region and the request body. These
functions only read and write content_items, always for one region and one kind, so an
item of another region or kind is "not found". They never commit; the caller commits
once per request.

Ordered kinds (banners, spot bubbles, popups) keep a sort_order: a new item goes last,
move_content() swaps an item with its neighbour of the same language, and lists show them
in that order. Their Publish (FR-APP-01) is recorded in content_publications with a
fingerprint of what was sent, so the page can tell whether anything changed since.

seed_demo_content() adds the invented demo items of seed/<region>/content.json. Like
every seed (D-025) it only inserts, keyed by external_ref "seed:<key>", and an item that
was deleted in the console is not brought back on the next start.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import new_id, utcnow
from app.providers.errors import NotFoundError
from app.schemas.content import ContentItem, ContentPublication
from app.schemas.enums import AuditAction, ContentKind, ContentStatus, SortDirection
from app.schemas.query import Query
from app.store.files import IMAGE_KINDS, detect_kind, save_upload
from app.store.models import AuditLogRow, ContentItemRow, ContentPublicationRow
from app.store.users import display_names

AUDIT_ENTITY = "content_item"
CONTENT_SORT_FIELDS = ("created_at", "title")
ORDERED_SORT_FIELDS = ("sort_order", "created_at", "title")
CONTENT_SEARCH_FIELDS = ("title",)
SEED_REF_PREFIX = "seed:"
ORDERED_KINDS = frozenset({ContentKind.BANNER, ContentKind.SPOT_BUBBLE, ContentKind.POPUP})

# The fields the audit log compares; the body is logged only as changed (it can be long).
AUDIT_FIELDS = (
    "kind",
    "locale",
    "category",
    "title",
    "body",
    "image_url",
    "link_url",
    "popup_type",
    "status",
    "sort_order",
    "publish_from",
    "publish_to",
    "external_ref",
)
AUDIT_REDACT = ("body",)

# What a Publish sends of each item; the fingerprint covers exactly these, in order.
PUBLISHED_FIELDS = (
    "id",
    "locale",
    "category",
    "title",
    "body",
    "image_url",
    "link_url",
    "popup_type",
    "publish_from",
    "publish_to",
)


def _entity(kind: ContentKind) -> str:
    """The name in "not found" messages: "notice", "faq", ..."""
    return kind.value


def _statement(region_id: str, kind: ContentKind, query: Query) -> Select[Any]:
    statement = select(ContentItemRow).where(
        ContentItemRow.region_id == region_id, ContentItemRow.kind == kind.value
    )
    for name in ("locale", "status", "category"):
        value = query.filters.get(name)
        if isinstance(value, str):
            statement = statement.where(getattr(ContentItemRow, name) == value)
    if query.q:
        fields = [query.q_field] if query.q_field else list(CONTENT_SEARCH_FIELDS)
        text = query.q.casefold()
        statement = statement.where(
            or_(
                *(
                    func.lower(getattr(ContentItemRow, field)).contains(text, autoescape=True)
                    for field in fields
                )
            )
        )
    order: list[Any] = []
    for spec in query.sort:
        column = getattr(ContentItemRow, spec.field)
        order.append(column.desc() if spec.direction == SortDirection.DESC else column.asc())
    if kind in ORDERED_KINDS:
        # The rider app's order by default; the ID keeps the order stable between pages.
        return statement.order_by(*order, *_ORDER)
    # Newest first by default.
    return statement.order_by(*order, ContentItemRow.created_at.desc(), ContentItemRow.id)


_ORDER = (ContentItemRow.sort_order, ContentItemRow.created_at, ContentItemRow.id)


async def list_content(
    db: AsyncSession, region_id: str, kind: ContentKind, query: Query
) -> tuple[list[ContentItemRow], int]:
    """One page of the region's items of this kind, and the total.

    Filters: locale, status. q searches the title (case-insensitive, part of the text).
    """
    statement = _statement(region_id, kind, query)
    total = await db.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    rows = (await db.scalars(statement.offset(query.offset).limit(query.page_size))).all()
    return list(rows), int(total or 0)


async def get_content(
    db: AsyncSession, region_id: str, kind: ContentKind, item_id: str
) -> ContentItemRow:
    row = await db.get(ContentItemRow, item_id)
    if row is None or row.region_id != region_id or row.kind != kind.value:
        raise NotFoundError(_entity(kind), item_id)
    return row


async def get_many(
    db: AsyncSession, region_id: str, kind: ContentKind, ids: Sequence[str]
) -> list[ContentItemRow]:
    """The items with these IDs, in the order given; the first that is missing (or of another
    region or kind) is a NotFoundError, so a bulk action changes all of them or none."""
    rows = await db.scalars(
        select(ContentItemRow).where(
            ContentItemRow.id.in_(ids),
            ContentItemRow.region_id == region_id,
            ContentItemRow.kind == kind.value,
        )
    )
    found = {row.id: row for row in rows}
    for item_id in ids:
        if item_id not in found:
            raise NotFoundError(_entity(kind), item_id)
    return [found[item_id] for item_id in ids]


async def create_content(
    db: AsyncSession,
    region_id: str,
    kind: ContentKind,
    values: dict[str, Any],
    user_id: str | None,
    *,
    external_ref: str | None = None,
) -> ContentItemRow:
    """A new item; an item of an ordered kind goes after every other item of its kind."""
    if kind in ORDERED_KINDS and "sort_order" not in values:
        last = await db.scalar(
            select(func.max(ContentItemRow.sort_order)).where(
                ContentItemRow.region_id == region_id, ContentItemRow.kind == kind.value
            )
        )
        values = {**values, "sort_order": (last or 0) + 1}
    row = ContentItemRow(
        id=new_id(),
        region_id=region_id,
        kind=kind.value,
        created_by=user_id,
        updated_by=user_id,
        external_ref=external_ref,
        **values,
    )
    db.add(row)
    await db.flush()
    return row


async def update_content(
    db: AsyncSession, row: ContentItemRow, values: dict[str, Any], user_id: str
) -> ContentItemRow:
    """Set the values; the item counts as changed (by this user) only if one differs."""
    changed = False
    for name, value in values.items():
        if getattr(row, name) != value:
            setattr(row, name, value)
            changed = True
    if changed:
        row.updated_by = user_id
        row.updated_at = utcnow()
        await db.flush()
    return row


async def delete_content(db: AsyncSession, row: ContentItemRow) -> None:
    await db.delete(row)
    await db.flush()


async def move_content(
    db: AsyncSession, row: ContentItemRow, direction: Literal["up", "down"], user_id: str
) -> ContentItemRow | None:
    """Swap the item's place with the nearest item of the same kind and language above or
    below it; returns that neighbour, or None when the item is already first or last."""
    ordered = list(
        (
            await db.scalars(
                select(ContentItemRow)
                .where(
                    ContentItemRow.region_id == row.region_id,
                    ContentItemRow.kind == row.kind,
                    ContentItemRow.locale == row.locale,
                )
                .order_by(*_ORDER)
            )
        ).all()
    )
    index = ordered.index(row)
    other_index = index - 1 if direction == "up" else index + 1
    if not 0 <= other_index < len(ordered):
        return None
    other = ordered[other_index]
    if row.sort_order == other.sort_order:  # equal places (e.g. seeded): spread them out first
        for place, item in enumerate(ordered, start=1):
            item.sort_order = place
    row.sort_order, other.sort_order = other.sort_order, row.sort_order
    now = utcnow()
    for item in (row, other):
        item.updated_by = user_id
        item.updated_at = now
    await db.flush()
    return other


async def categories(
    db: AsyncSession, region_id: str, kind: ContentKind, locale: str | None = None
) -> list[str]:
    """The categories the region's items of this kind use (in one language, if given)."""
    statement = (
        select(ContentItemRow.category)
        .where(
            ContentItemRow.region_id == region_id,
            ContentItemRow.kind == kind.value,
            ContentItemRow.category.is_not(None),
        )
        .distinct()
    )
    if locale:
        statement = statement.where(ContentItemRow.locale == locale)
    found = (await db.scalars(statement)).all()
    return sorted((category for category in found if category), key=str.casefold)


def audit_values(row: ContentItemRow) -> dict[str, Any]:
    return {name: getattr(row, name) for name in AUDIT_FIELDS}


async def to_items(db: AsyncSession, rows: Sequence[ContentItemRow]) -> list[ContentItem]:
    """The API's view of the rows, with the display names of who registered and changed."""
    names = await display_names(
        db, [user for row in rows for user in (row.created_by, row.updated_by)]
    )
    return [
        ContentItem.model_validate(row).model_copy(
            update={
                "created_by_name": names.get(row.created_by or ""),
                "updated_by_name": names.get(row.updated_by or ""),
            }
        )
        for row in rows
    ]


# ---------------------------------------------------------------- publish (ordered kinds)


async def publishable(db: AsyncSession, region_id: str, kind: ContentKind) -> list[ContentItemRow]:
    """What a Publish sends: every ON item of the kind, in the rider app's order."""
    rows = await db.scalars(
        select(ContentItemRow)
        .where(
            ContentItemRow.region_id == region_id,
            ContentItemRow.kind == kind.value,
            ContentItemRow.status == ContentStatus.ON.value,
        )
        .order_by(*_ORDER)
    )
    return list(rows)


def fingerprint(rows: Sequence[ContentItemRow]) -> str:
    """A SHA-256 of what a Publish of these rows sends (the fields and their order)."""
    data = [{name: _plain(getattr(row, name)) for name in PUBLISHED_FIELDS} for row in rows]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _plain(value: object) -> object:
    return value.isoformat() if hasattr(value, "isoformat") else value


async def record_publication(
    db: AsyncSession,
    region_id: str,
    kind: ContentKind,
    rows: Sequence[ContentItemRow],
    user_id: str,
) -> ContentPublicationRow:
    row = ContentPublicationRow(
        id=new_id(),
        region_id=region_id,
        kind=kind.value,
        published_at=utcnow(),
        published_by=user_id,
        item_count=len(rows),
        fingerprint=fingerprint(rows),
    )
    db.add(row)
    await db.flush()
    return row


async def last_publication(
    db: AsyncSession, region_id: str, kind: ContentKind
) -> ContentPublicationRow | None:
    return await db.scalar(
        select(ContentPublicationRow)
        .where(
            ContentPublicationRow.region_id == region_id,
            ContentPublicationRow.kind == kind.value,
        )
        .order_by(ContentPublicationRow.published_at.desc(), ContentPublicationRow.id.desc())
        .limit(1)
    )


async def to_publication(db: AsyncSession, row: ContentPublicationRow) -> ContentPublication:
    names = await display_names(db, [row.published_by])
    return ContentPublication(
        kind=ContentKind(row.kind),
        published_at=row.published_at,
        published_by=row.published_by,
        published_by_name=names.get(row.published_by or ""),
        item_count=row.item_count,
    )


# ---------------------------------------------------------------- demo seed


@dataclass(frozen=True)
class SeedItem:
    key: str
    kind: ContentKind
    values: dict[str, Any]
    image: bytes | None = None  # PNG or JPEG, saved as an upload when the item is created


async def seed_demo_content(
    db: AsyncSession, region_id: str, items: Sequence[SeedItem]
) -> tuple[int, int]:
    """Insert the missing demo items; returns (created, existing or deleted in the console).

    An item counts as present when a row carries its external_ref, and as deleted when the
    audit log has a delete of a content item with that external_ref in this region.
    """
    refs = [SEED_REF_PREFIX + item.key for item in items]
    present = set(
        (
            await db.scalars(
                select(ContentItemRow.external_ref).where(
                    ContentItemRow.region_id == region_id, ContentItemRow.external_ref.in_(refs)
                )
            )
        ).all()
    )
    deletions = (
        await db.scalars(
            select(AuditLogRow.before).where(
                AuditLogRow.entity == AUDIT_ENTITY,
                AuditLogRow.action == AuditAction.DELETE.value,
                AuditLogRow.region_id == region_id,
            )
        )
    ).all()
    deleted = {before.get("external_ref") for before in deletions if before}
    created = 0
    for item, ref in zip(items, refs, strict=True):
        if ref in present or ref in deleted:
            continue
        values = dict(item.values)
        if item.image is not None:
            kind = detect_kind(item.image, IMAGE_KINDS)
            assert kind is not None  # read_content_seed checked it
            values["image_url"] = save_upload(item.image, kind)
        await create_content(db, region_id, item.kind, values, None, external_ref=ref)
        created += 1
    return created, len(items) - created
