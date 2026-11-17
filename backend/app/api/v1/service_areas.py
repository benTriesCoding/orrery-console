"""Map > Service areas (requirements 7.2, FR-MAP-01..03).

    GET   /service-areas         map.view    list: kind, q (name or description),
                                             sort kind | created_at
    GET   /service-areas/export  map.export  the same list as a GeoJSON file
    POST  /service-areas/import  map.create  a GeoJSON file (multipart "file"); with
                                 + map.edit  dry_run=true only checks it and answers the
                                             plan, else creates and updates the areas
    GET   /service-areas/{id}    map.view
    POST  /service-areas         map.create  201 + the stored area (a polygon is required)
    PATCH /service-areas/{id}    map.edit    name, kind, description, geometry,
                                             visible_on_map; only the fields sent change

The live map draws the areas marked visible_on_map (FR-DASH-01/02); the Service areas page
lists them, draws the same ones and edits them (FR-MAP-01..03). map.view is every role's
(requirements 8.1); only administrators may change, import and export. The network is shared by
every operator in a region, so operator accounts see all of it. Names and polygons follow
app/api/area_rules.py and app/core/geometry.py; files app/core/area_files.py and
app/api/area_import.py. Every real change is audited with the changed fields.

Areas are never deleted (FR-MAP-03 does not ask for it): an area no longer wanted is
unticked, so no map shows it.
"""

from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import PurePath
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Response, UploadFile
from fastapi import Query as Param
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.area_import import prepare_import
from app.api.area_rules import audit_area, name_problem
from app.api.deps import get_region_scope, require_permission
from app.api.listing import current_region, list_params, with_filters
from app.core.area_files import (
    GEOJSON_MEDIA_TYPE,
    MAX_FILE_BYTES,
    AreaFileError,
    feature_collection,
    read_features,
)
from app.core.db import get_session
from app.core.errors import ForbiddenError
from app.core.geometry import problems as geometry_problem
from app.core.permissions import Action, CurrentUser, Module
from app.export.xlsx import collect_rows
from app.providers.base import DispatchProvider
from app.providers.errors import ProviderValidationError
from app.providers.factory import get_provider
from app.schemas.enums import AreaKind
from app.schemas.network import AreaImportResult, ServiceArea, ServiceAreaIn, ServiceAreaUpdate
from app.schemas.query import Page, Query, RegionScope
from app.schemas.region import Region

router = APIRouter(tags=["network"])

AREA_SORT_FIELDS = ("kind", "created_at")
AREA_SEARCH_FIELDS = ("name", "description")
GEOJSON_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {"content": {GEOJSON_MEDIA_TYPE: {}}, "description": "GeoJSON file"}
}


def _area_query(query: Query, kind: AreaKind | None) -> Query:
    return with_filters(query, kind=kind)


def _check(area: ServiceAreaIn, region: Region) -> None:
    """The rules every saved area follows (422 with the first problem)."""
    problem = name_problem(area.name, region) or geometry_problem(area.geometry)
    if problem is not None:
        raise ProviderValidationError([problem])


@router.get("/service-areas", response_model=Page[ServiceArea], summary="Service areas")
async def list_service_areas(
    kind: AreaKind | None = None,
    query: Query = Depends(list_params(sort_fields=AREA_SORT_FIELDS, q_fields=AREA_SEARCH_FIELDS)),
    user: CurrentUser = Depends(require_permission(Module.MAP, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> Page[ServiceArea]:
    """Default order: by kind (boundary, green zone, restricted, other), then registration."""
    return await provider.list_service_areas(scope, _area_query(query, kind))


@router.get(
    "/service-areas/export",
    response_class=Response,
    responses=GEOJSON_RESPONSE,
    summary="Service areas as a GeoJSON file",
)
async def export_service_areas(
    kind: AreaKind | None = None,
    query: Query = Depends(list_params(sort_fields=AREA_SORT_FIELDS, q_fields=AREA_SEARCH_FIELDS)),
    user: CurrentUser = Depends(require_permission(Module.MAP, Action.EXPORT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    provider: DispatchProvider = Depends(get_provider),
) -> Response:
    """The filtered, sorted list as a FeatureCollection (app/core/area_files.py), saved as
    service_areas_<region>_<YYYYMMDD-HHmm>.geojson; the same file can be imported again."""
    areas = await collect_rows(
        lambda q: provider.list_service_areas(scope, q), _area_query(query, kind)
    )
    local = datetime.now(UTC).astimezone(ZoneInfo(region.timezone))
    filename = f"service_areas_{region.code}_{local:%Y%m%d-%H%M}.geojson"
    disposition = f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quote(filename)}"
    return Response(
        content=feature_collection(areas),
        media_type=GEOJSON_MEDIA_TYPE,
        headers={"Content-Disposition": disposition, "Cache-Control": "no-store"},
    )


@router.post(
    "/service-areas/import", response_model=AreaImportResult, summary="Import service areas"
)
async def import_service_areas(
    file: UploadFile = File(description="A GeoJSON file (.geojson or .json), at most 2 MB"),
    dry_run: bool = Param(default=False, description="Only check the file and answer the plan"),
    user: CurrentUser = Depends(require_permission(Module.MAP, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> AreaImportResult:
    """All or nothing: every Feature is checked first (field errors features.<n>.<field>,
    or file for the file itself). A Feature whose id is an area of the region updates it,
    so an exported file can be edited and imported again; the others become new areas."""
    if not user.can(Module.MAP, Action.EDIT):
        raise ForbiddenError("Requires the map.edit permission")
    content = await file.read(MAX_FILE_BYTES + 1)
    file_name = PurePath(file.filename or "areas.geojson").name
    try:
        features = read_features(content)
    except AreaFileError as exc:
        raise ProviderValidationError([exc.error]) from exc
    existing = {
        area.id: area
        for area in await collect_rows(lambda q: provider.list_service_areas(scope, q), Query())
    }
    items = prepare_import(
        features, file_stem=PurePath(file_name).stem, region=region, existing=existing
    )
    if not dry_run:
        for item in items:
            before = existing.get(item.area_id or "")
            after = await provider.upsert_service_area(scope, item.area, item.area_id)
            item.area_id = after.id
            await audit_area(db, user.id, before, after)
        await db.commit()
    return AreaImportResult(
        file_name=file_name,
        created=sum(1 for item in items if item.action == "create"),
        updated=sum(1 for item in items if item.action == "update"),
        items=items,
    )


@router.get("/service-areas/{area_id}", response_model=ServiceArea, summary="One service area")
async def get_service_area(
    area_id: str,
    user: CurrentUser = Depends(require_permission(Module.MAP, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> ServiceArea:
    return await provider.get_service_area(scope, area_id)


@router.post(
    "/service-areas",
    response_model=ServiceArea,
    status_code=HTTPStatus.CREATED,
    summary="Register a service area",
)
async def create_service_area(
    body: ServiceAreaIn,
    user: CurrentUser = Depends(require_permission(Module.MAP, Action.CREATE)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> ServiceArea:
    """A drawn or pasted polygon with its name, kind, description and "show on map"."""
    _check(body, region)
    area = await provider.upsert_service_area(scope, body)
    await audit_area(db, user.id, None, area)
    await db.commit()
    return area


@router.patch("/service-areas/{area_id}", response_model=ServiceArea, summary="Edit a service area")
async def update_service_area(
    area_id: str,
    body: ServiceAreaUpdate,
    user: CurrentUser = Depends(require_permission(Module.MAP, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> ServiceArea:
    """Fields left out keep their value; the result is checked like a new area. Ticking or
    unticking "show on map" sends only visible_on_map."""
    before = await provider.get_service_area(scope, area_id)
    stored = before.model_dump(include=set(ServiceAreaIn.model_fields))
    try:
        merged = ServiceAreaIn.model_validate({**stored, **body.model_dump(exclude_unset=True)})
    except ValidationError as exc:  # same 422 field errors as a bad request body
        raise RequestValidationError(exc.errors()) from exc
    _check(merged, region)
    after = await provider.upsert_service_area(scope, merged, area_id)
    if await audit_area(db, user.id, before, after):
        await db.commit()
    return after
