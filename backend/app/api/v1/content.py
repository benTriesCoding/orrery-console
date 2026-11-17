"""App content (FR-APP-01..05; requirements 8.1: admin V E, region V, others no access).

Every kind has the same five endpoints under its own path, region-scoped:

    GET    /content/<kind>          app_content.view    locale, status (on | off), q + q_field
                                                        (title); see the order below
    GET    /content/<kind>/{id}     app_content.view
    POST   /content/<kind>          app_content.create  201
    PATCH  /content/<kind>/{id}     app_content.edit    only the fields sent change
    DELETE /content/<kind>/{id}     app_content.delete  204 (its image goes too)
    POST   /content/<kind>/bulk     app_content.edit    {action: on | off, ids}: set the status
                                    app_content.delete  {action: delete, ids}
                                                        (not FAQ: its page has no checkboxes)

    <kind>: notices (FR-APP-03), banners and spot-bubbles (FR-APP-01, "home content"),
    popups (FR-APP-02) and faq (FR-APP-05).

Notices and FAQ are listed newest first; FAQ also filter and sort by category, and
GET /content/faq/categories lists the categories in use. Banners, spot bubbles and popups
are ordered: listed in the rider app's order (sort sort_order, created_at or title), and
they add

    PUT    .../{id}/image       app_content.edit    PNG or JPEG, at most 2 MB; replaces it
    DELETE .../{id}/image       app_content.edit
    GET    .../{id}/image       app_content.view    the image, to show (404 without one)
    POST   .../{id}/move        app_content.edit    {direction: up | down}: one place, among
                                                    the items of the same language
    GET    .../publication      app_content.view    the last Publish; changed since?
    POST   .../publish          app_content.edit    send every ON item, in order, to the
                                                    rider app through the provider

A banner, and an image popup, needs an image to be ON (spot bubbles and text popups do
not); an item ON without its image is a 422 image_required. A text popup needs a body.

Content is console data (Q-3 default), so an item of another region or kind is the same 404
as a missing one; only Publish reaches the dispatch system. App content has no export
(requirements 8.1).

Writes are audited as content_item with the changed fields (the body only as changed),
a change of status alone as status_change, a save without changes not at all; a Publish as
content_publication. A bulk action writes one entry per item it changed.
"""

from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

from fastapi import APIRouter, Depends, File, Response, UploadFile
from fastapi import Query as Param
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_region_scope, require_permission
from app.api.listing import ListParamError, current_region, list_params, with_filters
from app.core.config import SUPPORTED_LOCALES
from app.core.db import get_session
from app.core.errors import AppError, ForbiddenError
from app.core.permissions import Action, CurrentUser, Module
from app.providers.base import DispatchProvider
from app.providers.errors import NotFoundError
from app.providers.factory import get_provider
from app.schemas.content import (
    CATEGORY_MAX,
    BulkIn,
    BulkResult,
    ContentItem,
    ContentPublication,
    FaqIn,
    FaqUpdate,
    HomeContentIn,
    HomeContentUpdate,
    MoveIn,
    NoticeIn,
    NoticeUpdate,
    PopupIn,
    PopupUpdate,
    PublicationState,
)
from app.schemas.enums import AuditAction, ContentKind, ContentStatus, PopupType
from app.schemas.problem import FieldError
from app.schemas.query import Page, Query, RegionScope
from app.schemas.region import Region
from app.store.audit import write_audit
from app.store.content import (
    AUDIT_ENTITY,
    AUDIT_REDACT,
    CONTENT_SEARCH_FIELDS,
    CONTENT_SORT_FIELDS,
    ORDERED_KINDS,
    ORDERED_SORT_FIELDS,
    audit_values,
    categories,
    create_content,
    delete_content,
    fingerprint,
    get_content,
    get_many,
    last_publication,
    list_content,
    move_content,
    publishable,
    record_publication,
    to_items,
    to_publication,
    update_content,
)
from app.store.files import (
    IMAGE_KINDS,
    MAX_IMAGE_MB,
    delete_upload,
    image_response,
    open_upload,
    read_image,
    save_upload,
)
from app.store.models import ContentItemRow

router = APIRouter(tags=["app content"])

IMAGE_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {"content": {kind.media_type: {} for kind in IMAGE_KINDS}, "description": "The image"}
}


ImageRule = Callable[[dict[str, Any]], bool]
"""Given an item's values: does it need an image to be ON?"""


@dataclass(frozen=True)
class KindRoutes:
    kind: ContentKind
    path: str  # under /content/, e.g. "spot-bubbles"
    singular: str  # in operation names, e.g. "spot_bubble"
    plural: str  # e.g. "spot_bubbles"
    label: str  # in summaries, e.g. "spot bubble"
    needs_image: ImageRule | None = None  # ON only with an image when this says so
    has_category: bool = False  # FAQ: category filter, sort and list
    bulk: bool = True  # POST .../bulk (FR-LIST-08: where the page has checkboxes)

    @property
    def ordered(self) -> bool:
        return self.kind in ORDERED_KINDS

    @property
    def sort_fields(self) -> tuple[str, ...]:
        if self.ordered:
            return ORDERED_SORT_FIELDS
        return (*CONTENT_SORT_FIELDS, "category") if self.has_category else CONTENT_SORT_FIELDS

    def requires_image(self, values: dict[str, Any]) -> bool:
        return self.needs_image is not None and self.needs_image(values)


NOTICES = KindRoutes(ContentKind.NOTICE, "notices", "notice", "notices", "notice")
BANNERS = KindRoutes(
    ContentKind.BANNER,
    "banners",
    "banner",
    "banners",
    "top banner",
    needs_image=lambda values: True,
)
SPOT_BUBBLES = KindRoutes(
    ContentKind.SPOT_BUBBLE, "spot-bubbles", "spot_bubble", "spot_bubbles", "spot bubble"
)
POPUPS = KindRoutes(
    ContentKind.POPUP,
    "popups",
    "popup",
    "popups",
    "popup",
    needs_image=lambda values: values.get("popup_type") == PopupType.IMAGE.value,
)
FAQ = KindRoutes(ContentKind.FAQ, "faq", "faq", "faqs", "FAQ item", has_category=True, bulk=False)


class ContentValidationError(AppError):
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    slug = "validation"
    title = "Validation failed"


def _error(field: str, message: str, code: str, **params: str | int | float | bool) -> FieldError:
    return FieldError(field=field, message=message, code=code, params=params or None)


def _locale_error() -> FieldError:
    allowed = ", ".join(SUPPORTED_LOCALES)
    return _error("locale", f"Use one of: {allowed}", "enum", allowed=allowed)


IMAGE_REQUIRED = "Add an image before turning this ON"


def _check(spec: KindRoutes, values: dict[str, Any], image_url: str | None) -> None:
    """Rules a body alone cannot check: the language and, for banners and image popups, the
    image."""
    errors: list[FieldError] = []
    if values["locale"] not in SUPPORTED_LOCALES:
        errors.append(_locale_error())
    on = values["status"] == ContentStatus.ON.value
    if on and spec.requires_image(values) and not image_url:
        errors.append(_error("status", IMAGE_REQUIRED, "image_required"))
    if errors:
        raise ContentValidationError(errors=errors)


def _merged[T: BaseModel](model: type[T], stored: dict[str, Any], update: BaseModel) -> T:
    """The stored values with the sent ones, checked as a new item (422 like a bad body)."""
    try:
        return model.model_validate({**stored, **update.model_dump(exclude_unset=True)})
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc


async def _one(db: AsyncSession, row: ContentItemRow) -> ContentItem:
    (item,) = await to_items(db, [row])
    return item


async def _audit(
    db: AsyncSession,
    user: CurrentUser,
    row: ContentItemRow,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
    action: AuditAction | None = None,
) -> None:
    """One audit entry; an update of the status alone is a status_change, no change none."""
    if before is not None and after is not None:
        changed = {key for key in after if after[key] != before.get(key)}
        if not changed:
            return
        action = action or (
            AuditAction.STATUS_CHANGE if changed == {"status"} else AuditAction.UPDATE
        )
    await write_audit(
        db,
        action=action or AuditAction.UPDATE,
        entity=AUDIT_ENTITY,
        entity_id=row.id,
        actor_user_id=user.id,
        region_id=row.region_id,
        before=before,
        after=after,
        redact=AUDIT_REDACT,
    )


async def _create(
    db: AsyncSession,
    spec: KindRoutes,
    region: Region,
    user: CurrentUser,
    values: dict[str, Any],
) -> ContentItem:
    _check(spec, values, None)
    row = await create_content(db, region.id, spec.kind, values, user.id)
    await _audit(db, user, row, None, audit_values(row), AuditAction.CREATE)
    await db.commit()
    return await _one(db, row)


async def _update(
    db: AsyncSession,
    spec: KindRoutes,
    row: ContentItemRow,
    user: CurrentUser,
    values: dict[str, Any],
) -> ContentItem:
    _check(spec, values, row.image_url)
    before = audit_values(row)
    await update_content(db, row, values, user.id)
    await _audit(db, user, row, before, audit_values(row))
    await db.commit()
    return await _one(db, row)


async def _can_edit_or_delete(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """A bulk action needs edit (ON/OFF) or delete; the handler checks which one."""
    if not (
        user.can(Module.APP_CONTENT, Action.EDIT) or user.can(Module.APP_CONTENT, Action.DELETE)
    ):
        raise ForbiddenError("Requires the app_content.edit or app_content.delete permission")
    return user


def _bulk_permission(user: CurrentUser, action: str) -> None:
    needed = Action.DELETE if action == "delete" else Action.EDIT
    if not user.can(Module.APP_CONTENT, needed):
        raise ForbiddenError(f"Requires the app_content.{needed.value} permission")


IMAGES_REQUIRED = "Add an image to each of these before turning them ON"


async def _bulk(
    db: AsyncSession, spec: KindRoutes, region: Region, user: CurrentUser, body: BulkIn
) -> BulkResult:
    """All or nothing: every item is found and checked before the first is changed."""
    _bulk_permission(user, body.action)
    rows = await get_many(db, region.id, spec.kind, body.ids)
    if body.action == "delete":
        images = [row.image_url for row in rows]
        for row in rows:
            before = audit_values(row)
            await delete_content(db, row)
            await write_audit(
                db,
                action=AuditAction.DELETE,
                entity=AUDIT_ENTITY,
                entity_id=row.id,
                actor_user_id=user.id,
                region_id=region.id,
                before=before,
                redact=AUDIT_REDACT,
            )
        await db.commit()
        for image in images:  # after the commit, as for one delete
            delete_upload(image)
        return BulkResult(action=body.action, changed=len(rows))

    status = ContentStatus.ON.value if body.action == "on" else ContentStatus.OFF.value
    changing = [row for row in rows if row.status != status]
    if status == ContentStatus.ON.value:
        missing = [
            row for row in changing if spec.requires_image(audit_values(row)) and not row.image_url
        ]
        if missing:
            raise ContentValidationError(
                errors=[_error("ids", IMAGES_REQUIRED, "images_required", count=len(missing))]
            )
    for row in changing:
        before = {"status": row.status}
        await update_content(db, row, {"status": status}, user.id)
        await _audit(db, user, row, before, {"status": row.status})
    await db.commit()
    return BulkResult(action=body.action, changed=len(changing))


# ---------------------------------------------------------------- shared endpoints


def _add_shared_routes(spec: KindRoutes) -> None:
    """List, read and delete for every kind; image, move and Publish for ordered kinds."""
    base = f"/content/{spec.path}"
    item_path = base + "/{item_id}"
    sort_fields = spec.sort_fields
    can_view = require_permission(Module.APP_CONTENT, Action.VIEW)
    can_edit = require_permission(Module.APP_CONTENT, Action.EDIT)
    can_delete = require_permission(Module.APP_CONTENT, Action.DELETE)

    async def list_items(
        locale: str | None = None,
        status: ContentStatus | None = None,
        category: str | None = Param(
            default=None,
            max_length=CATEGORY_MAX,
            include_in_schema=spec.has_category,
            description="FAQ: only this category",
        ),
        user: CurrentUser = Depends(can_view),
        scope: RegionScope = Depends(get_region_scope),
        region: Region = Depends(current_region),
        query: Query = Depends(
            list_params(sort_fields=sort_fields, q_fields=CONTENT_SEARCH_FIELDS)
        ),
        db: AsyncSession = Depends(get_session),
    ) -> Page[ContentItem]:
        if locale is not None and locale not in SUPPORTED_LOCALES:
            allowed = ", ".join(SUPPORTED_LOCALES)
            raise ListParamError.for_field(
                "locale", f"Use one of: {allowed}", "enum", allowed=allowed
            )
        query = with_filters(
            query,
            locale=locale,
            status=status,
            category=category.strip() if spec.has_category and category else None,
        )
        rows, total = await list_content(db, region.id, spec.kind, query)
        return Page[ContentItem](
            items=await to_items(db, rows), total=total, page=query.page, page_size=query.page_size
        )

    async def get_item(
        item_id: str,
        user: CurrentUser = Depends(can_view),
        scope: RegionScope = Depends(get_region_scope),
        region: Region = Depends(current_region),
        db: AsyncSession = Depends(get_session),
    ) -> ContentItem:
        return await _one(db, await get_content(db, region.id, spec.kind, item_id))

    async def delete_item(
        item_id: str,
        user: CurrentUser = Depends(can_delete),
        scope: RegionScope = Depends(get_region_scope),
        region: Region = Depends(current_region),
        db: AsyncSession = Depends(get_session),
    ) -> Response:
        row = await get_content(db, region.id, spec.kind, item_id)
        before, image = audit_values(row), row.image_url
        await delete_content(db, row)
        await write_audit(
            db,
            action=AuditAction.DELETE,
            entity=AUDIT_ENTITY,
            entity_id=item_id,
            actor_user_id=user.id,
            region_id=region.id,
            before=before,
            redact=AUDIT_REDACT,
        )
        await db.commit()
        delete_upload(image)  # after the commit: a failed delete keeps its image
        return Response(status_code=HTTPStatus.NO_CONTENT)

    async def get_image(
        item_id: str,
        user: CurrentUser = Depends(can_view),
        scope: RegionScope = Depends(get_region_scope),
        region: Region = Depends(current_region),
        db: AsyncSession = Depends(get_session),
    ) -> Response:
        row = await get_content(db, region.id, spec.kind, item_id)
        stored = open_upload(row.image_url)
        if stored is None or stored.kind not in IMAGE_KINDS:
            raise NotFoundError("image", item_id)
        return image_response(stored)

    async def put_image(
        item_id: str,
        file: UploadFile = File(description=f"PNG or JPG, at most {MAX_IMAGE_MB} MB"),
        user: CurrentUser = Depends(can_edit),
        scope: RegionScope = Depends(get_region_scope),
        region: Region = Depends(current_region),
        db: AsyncSession = Depends(get_session),
    ) -> ContentItem:
        row = await get_content(db, region.id, spec.kind, item_id)
        content, kind = await read_image(file)
        old = row.image_url
        reference = save_upload(content, kind)
        before = audit_values(row)
        try:
            await update_content(db, row, {"image_url": reference}, user.id)
            await _audit(db, user, row, before, audit_values(row))
            await db.commit()
        except Exception:
            delete_upload(reference)  # nothing points at the new file
            raise
        delete_upload(old)
        return await _one(db, row)

    async def delete_image(
        item_id: str,
        user: CurrentUser = Depends(can_edit),
        scope: RegionScope = Depends(get_region_scope),
        region: Region = Depends(current_region),
        db: AsyncSession = Depends(get_session),
    ) -> ContentItem:
        row = await get_content(db, region.id, spec.kind, item_id)
        if row.status == ContentStatus.ON.value and spec.requires_image(audit_values(row)):
            raise ContentValidationError(
                errors=[_error("file", "Turn it OFF before removing its image", "image_required")]
            )
        old = row.image_url
        before = audit_values(row)
        await update_content(db, row, {"image_url": None}, user.id)
        await _audit(db, user, row, before, audit_values(row))
        await db.commit()
        delete_upload(old)
        return await _one(db, row)

    async def move_item(
        item_id: str,
        body: MoveIn,
        user: CurrentUser = Depends(can_edit),
        scope: RegionScope = Depends(get_region_scope),
        region: Region = Depends(current_region),
        db: AsyncSession = Depends(get_session),
    ) -> ContentItem:
        """Already first (up) or last (down) in its language: nothing changes."""
        row = await get_content(db, region.id, spec.kind, item_id)
        before = {"sort_order": row.sort_order}
        other = await move_content(db, row, body.direction, user.id)
        if other is not None:
            await _audit(db, user, row, before, {"sort_order": row.sort_order})
        await db.commit()
        return await _one(db, row)

    async def get_publication(
        user: CurrentUser = Depends(can_view),
        scope: RegionScope = Depends(get_region_scope),
        region: Region = Depends(current_region),
        db: AsyncSession = Depends(get_session),
    ) -> PublicationState:
        rows = await publishable(db, region.id, spec.kind)
        last = await last_publication(db, region.id, spec.kind)
        if last is None:
            return PublicationState(last=None, changed=bool(rows), item_count=len(rows))
        return PublicationState(
            last=await to_publication(db, last),
            changed=last.fingerprint != fingerprint(rows),
            item_count=len(rows),
        )

    async def publish(
        user: CurrentUser = Depends(can_edit),
        scope: RegionScope = Depends(get_region_scope),
        region: Region = Depends(current_region),
        provider: DispatchProvider = Depends(get_provider),
        db: AsyncSession = Depends(get_session),
    ) -> ContentPublication:
        """Sends every ON item (none at all empties the rider app's list) and records it."""
        rows = await publishable(db, region.id, spec.kind)
        await provider.publish_content(scope, spec.kind, await to_items(db, rows))
        row = await record_publication(db, region.id, spec.kind, rows, user.id)
        await write_audit(
            db,
            action=AuditAction.PUBLISH,
            entity="content_publication",
            entity_id=row.id,
            actor_user_id=user.id,
            region_id=region.id,
            after={"kind": spec.kind.value, "item_count": row.item_count},
        )
        await db.commit()
        return await to_publication(db, row)

    async def bulk_action(
        body: BulkIn,
        user: CurrentUser = Depends(_can_edit_or_delete),
        scope: RegionScope = Depends(get_region_scope),
        region: Region = Depends(current_region),
        db: AsyncSession = Depends(get_session),
    ) -> BulkResult:
        """Every ID must be an item of this kind in the region, else nothing changes (404).
        Turning ON items that need an image and have none is a 422 images_required."""
        return await _bulk(db, spec, region, user, body)

    async def list_categories(
        locale: str | None = None,
        user: CurrentUser = Depends(can_view),
        scope: RegionScope = Depends(get_region_scope),
        region: Region = Depends(current_region),
        db: AsyncSession = Depends(get_session),
    ) -> list[str]:
        """Every category in use (in one language, if given), in alphabetical order."""
        return await categories(db, region.id, spec.kind, locale)

    label, plural = spec.label, spec.plural
    if spec.has_category:  # before {item_id}, so "categories" is not taken for an ID
        router.add_api_route(
            base + "/categories",
            list_categories,
            methods=["GET"],
            response_model=list[str],
            name=f"list_{spec.singular}_categories",
            summary=f"Categories of {plural}",
        )
    if spec.ordered:  # before {item_id}, so "publication" is not taken for an ID
        router.add_api_route(
            base + "/publication",
            get_publication,
            methods=["GET"],
            response_model=PublicationState,
            name=f"get_{plural}_publication",
            summary=f"Last Publish of {plural.replace('_', ' ')}",
        )
        router.add_api_route(
            base + "/publish",
            publish,
            methods=["POST"],
            response_model=ContentPublication,
            name=f"publish_{plural}",
            summary=f"Publish {plural.replace('_', ' ')} to the rider app",
        )
    if spec.bulk:
        router.add_api_route(
            base + "/bulk",
            bulk_action,
            methods=["POST"],
            response_model=BulkResult,
            name=f"bulk_{plural}",
            summary=f"Turn {plural.replace('_', ' ')} ON or OFF, or delete them, at once",
        )
    router.add_api_route(
        base,
        list_items,
        methods=["GET"],
        response_model=Page[ContentItem],
        name=f"list_{plural}",
        summary=plural.replace("_", " ").capitalize(),
    )
    router.add_api_route(
        item_path,
        get_item,
        methods=["GET"],
        response_model=ContentItem,
        name=f"get_{spec.singular}",
        summary=f"One {label}",
    )
    router.add_api_route(
        item_path,
        delete_item,
        methods=["DELETE"],
        status_code=HTTPStatus.NO_CONTENT,
        response_class=Response,
        name=f"delete_{spec.singular}",
        summary=f"Delete a {label}",
    )
    if spec.ordered:
        router.add_api_route(
            item_path + "/image",
            get_image,
            methods=["GET"],
            response_class=Response,
            responses=IMAGE_RESPONSE,
            name=f"get_{spec.singular}_image",
            summary=f"A {label}'s image",
        )
        router.add_api_route(
            item_path + "/image",
            put_image,
            methods=["PUT"],
            response_model=ContentItem,
            name=f"upload_{spec.singular}_image",
            summary=f"Upload a {label}'s image",
        )
        router.add_api_route(
            item_path + "/image",
            delete_image,
            methods=["DELETE"],
            response_model=ContentItem,
            name=f"delete_{spec.singular}_image",
            summary=f"Remove a {label}'s image",
        )
        router.add_api_route(
            item_path + "/move",
            move_item,
            methods=["POST"],
            response_model=ContentItem,
            name=f"move_{spec.singular}",
            summary=f"Move a {label} up or down",
        )


# ---------------------------------------------------------------- notices (FR-APP-03)


def _notice_values(notice: NoticeIn) -> dict[str, Any]:
    return {
        "locale": notice.locale,
        "title": notice.title,
        "body": notice.body,
        "status": notice.status.value,
    }


@router.post(
    "/content/notices",
    response_model=ContentItem,
    status_code=HTTPStatus.CREATED,
    summary="Register a notice",
)
async def create_notice(
    body: NoticeIn,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> ContentItem:
    """OFF unless status says on; the body is stored cleaned."""
    return await _create(db, NOTICES, region, user, _notice_values(body))


@router.patch("/content/notices/{item_id}", response_model=ContentItem, summary="Edit a notice")
async def update_notice(
    item_id: str,
    body: NoticeUpdate,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> ContentItem:
    """Fields left out keep their value; the result is checked like a new notice."""
    row = await get_content(db, region.id, NOTICES.kind, item_id)
    stored = {"locale": row.locale, "title": row.title, "body": row.body, "status": row.status}
    merged = _merged(NoticeIn, stored, body)
    return await _update(db, NOTICES, row, user, _notice_values(merged))


# ---------------------------------------------------------------- home content (FR-APP-01)


def _home_values(item: HomeContentIn) -> dict[str, Any]:
    return {
        "locale": item.locale,
        "title": item.title,
        "link_url": item.link_url,
        "status": item.status.value,
        "publish_from": item.publish_from,
        "publish_to": item.publish_to,
    }


def _home_stored(row: ContentItemRow) -> dict[str, Any]:
    return {
        "locale": row.locale,
        "title": row.title,
        "link_url": row.link_url,
        "status": row.status,
        "publish_from": row.publish_from,
        "publish_to": row.publish_to,
    }


async def _create_home(
    spec: KindRoutes, body: HomeContentIn, user: CurrentUser, region: Region, db: AsyncSession
) -> ContentItem:
    return await _create(db, spec, region, user, _home_values(body))


async def _update_home(
    spec: KindRoutes,
    item_id: str,
    body: HomeContentUpdate,
    user: CurrentUser,
    region: Region,
    db: AsyncSession,
) -> ContentItem:
    row = await get_content(db, region.id, spec.kind, item_id)
    merged = _merged(HomeContentIn, _home_stored(row), body)
    return await _update(db, spec, row, user, _home_values(merged))


@router.post(
    "/content/banners",
    response_model=ContentItem,
    status_code=HTTPStatus.CREATED,
    summary="Register a top banner",
)
async def create_banner(
    body: HomeContentIn,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> ContentItem:
    """Goes last in the order. ON needs an image, so a new banner starts OFF and is turned
    ON after its image is uploaded."""
    return await _create_home(BANNERS, body, user, region, db)


@router.patch("/content/banners/{item_id}", response_model=ContentItem, summary="Edit a banner")
async def update_banner(
    item_id: str,
    body: HomeContentUpdate,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> ContentItem:
    return await _update_home(BANNERS, item_id, body, user, region, db)


@router.post(
    "/content/spot-bubbles",
    response_model=ContentItem,
    status_code=HTTPStatus.CREATED,
    summary="Register a spot bubble",
)
async def create_spot_bubble(
    body: HomeContentIn,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> ContentItem:
    """Goes last in the order; the image is optional."""
    return await _create_home(SPOT_BUBBLES, body, user, region, db)


@router.patch(
    "/content/spot-bubbles/{item_id}", response_model=ContentItem, summary="Edit a spot bubble"
)
async def update_spot_bubble(
    item_id: str,
    body: HomeContentUpdate,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> ContentItem:
    return await _update_home(SPOT_BUBBLES, item_id, body, user, region, db)


# ---------------------------------------------------------------- popups (FR-APP-02)


def _popup_values(popup: PopupIn) -> dict[str, Any]:
    return {
        "locale": popup.locale,
        "title": popup.title,
        "popup_type": popup.popup_type.value,
        "body": popup.body,
        "link_url": popup.link_url,
        "status": popup.status.value,
        "publish_from": popup.publish_from,
        "publish_to": popup.publish_to,
    }


@router.post(
    "/content/popups",
    response_model=ContentItem,
    status_code=HTTPStatus.CREATED,
    summary="Register a popup",
)
async def create_popup(
    body: PopupIn,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> ContentItem:
    """Goes last in the order. An image popup is turned ON after its image is uploaded."""
    return await _create(db, POPUPS, region, user, _popup_values(body))


@router.patch("/content/popups/{item_id}", response_model=ContentItem, summary="Edit a popup")
async def update_popup(
    item_id: str,
    body: PopupUpdate,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> ContentItem:
    """Fields left out keep their value; switching to an image popup drops the body."""
    row = await get_content(db, region.id, POPUPS.kind, item_id)
    stored = {**_home_stored(row), "popup_type": row.popup_type, "body": row.body}
    merged = _merged(PopupIn, stored, body)
    return await _update(db, POPUPS, row, user, _popup_values(merged))


# ---------------------------------------------------------------- FAQ (FR-APP-05)


def _faq_values(faq: FaqIn) -> dict[str, Any]:
    return {
        "locale": faq.locale,
        "category": faq.category,
        "title": faq.title,
        "body": faq.body,
        "status": faq.status.value,
    }


@router.post(
    "/content/faq",
    response_model=ContentItem,
    status_code=HTTPStatus.CREATED,
    summary="Register an FAQ item",
)
async def create_faq(
    body: FaqIn,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> ContentItem:
    """OFF unless status says on; the answer is stored cleaned."""
    return await _create(db, FAQ, region, user, _faq_values(body))


@router.patch("/content/faq/{item_id}", response_model=ContentItem, summary="Edit an FAQ item")
async def update_faq(
    item_id: str,
    body: FaqUpdate,
    user: CurrentUser = Depends(require_permission(Module.APP_CONTENT, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    db: AsyncSession = Depends(get_session),
) -> ContentItem:
    row = await get_content(db, region.id, FAQ.kind, item_id)
    stored = {
        "locale": row.locale,
        "category": row.category,
        "title": row.title,
        "body": row.body,
        "status": row.status,
    }
    merged = _merged(FaqIn, stored, body)
    return await _update(db, FAQ, row, user, _faq_values(merged))


for _spec in (NOTICES, BANNERS, SPOT_BUBBLES, POPUPS, FAQ):
    _add_shared_routes(_spec)
