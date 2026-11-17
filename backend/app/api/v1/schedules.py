"""Operations > Schedule (requirements 7.2 GET /schedules/current, FR-OPS-01..04).

    GET  /schedules           operations.view  operator_id: the operator's schedule versions,
                                               newest effective date first (without blocks)
    GET  /schedules/current   operations.view  operator_id and on (YYYY-MM-DD; default: today
                                               in the region): the version in effect that
                                               day, with its blocks
    GET  /schedules/template  operations.view  operator_id: the .xlsx template, in the
                                               request's language, filled with the schedule
                                               in effect today (FR-OPS-04, Q-7 default)
    POST /schedules/check     operations.edit  operator_id and a filled-in template
                                               (multipart "file"): the blocks it would
                                               store, or every problem (rows.<n>.<column>)

A schedule is an operator's weekly timetable: per vehicle and weekday (0 = Monday), blocks
of a kind (in service, break, preparation...) in the region's own wall-clock time "HH:MM",
which may pass midnight ("25:00" = 01:00 the next morning; NFR-I18N-09). The Schedule page
picks a version by its effective date and asks for the schedule in effect on that date.
Operator accounts may only read their own operator's schedules (others: 404, D-033).
A checked file is applied at a set time as a scheduled change (POST /scheduled-changes,
scheduled_changes.py), never at once.
"""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Response, UploadFile
from fastapi import Query as Param

from app.api.deps import get_region_scope, require_permission
from app.api.listing import current_region
from app.api.schedule_upload import check_schedule_file, operator_vehicles
from app.api.v1.fleet import XLSX_RESPONSE
from app.core.permissions import Action, CurrentUser, Module
from app.core.schedule_files import TemplateRow, build_template
from app.export.xlsx import export_filename, export_locale, xlsx_response
from app.providers.base import DispatchProvider
from app.providers.errors import NotFoundError
from app.providers.factory import get_provider
from app.schemas.admin import SchedulePreview
from app.schemas.operations import Schedule, ScheduleVersion
from app.schemas.query import RegionScope
from app.schemas.region import Region

router = APIRouter(tags=["operations"])


@router.get("/schedules", response_model=list[ScheduleVersion], summary="Schedule versions")
async def list_schedules(
    operator_id: str,
    user: CurrentUser = Depends(require_permission(Module.OPERATIONS, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> list[ScheduleVersion]:
    """The operator's schedule versions, newest effective date first (drafts left out)."""
    return await provider.list_schedules(scope, operator_id)


@router.get(
    "/schedules/current",
    response_model=Schedule,
    summary="The schedule in effect on a day",
)
async def current_schedule(
    operator_id: str,
    on: date | None = Param(
        default=None, description="Day in the region's calendar; default: today there"
    ),
    user: CurrentUser = Depends(require_permission(Module.OPERATIONS, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    provider: DispatchProvider = Depends(get_provider),
) -> Schedule:
    """404 if the operator has no schedule in effect that day (e.g. before its first one)."""
    day = on or datetime.now(UTC).astimezone(ZoneInfo(region.timezone)).date()
    return await provider.get_schedule(scope, operator_id, day)


@router.get(
    "/schedules/template",
    response_class=Response,
    responses=XLSX_RESPONSE,
    summary="The schedule template, filled with the schedule in effect",
)
async def schedule_template(
    operator_id: str,
    user: CurrentUser = Depends(require_permission(Module.OPERATIONS, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    region: Region = Depends(current_region),
    locale: str = Depends(export_locale),
    provider: DispatchProvider = Depends(get_provider),
) -> Response:
    """Saved as schedule_<region>_<YYYYMMDD-HHmm>.xlsx; empty rows if there is no schedule
    in effect today. The Vehicle column offers the operator's vehicles."""
    vehicles = await operator_vehicles(provider, scope, operator_id)
    names = {vehicle_id: name for name, vehicle_id in vehicles.items()}
    today = datetime.now(UTC).astimezone(ZoneInfo(region.timezone)).date()
    rows: list[TemplateRow] = []
    try:
        schedule = await provider.get_schedule(scope, operator_id, today)
    except NotFoundError:
        schedule = None
    if schedule is not None:
        rows = [
            TemplateRow(
                names[block.vehicle_id], block.weekday, block.start_time, block.end_time, block.kind
            )
            for block in sorted(
                schedule.blocks,
                key=lambda b: (names.get(b.vehicle_id, ""), b.weekday, b.start_time),
            )
            if block.vehicle_id in names
        ]
    content = build_template(locale, sorted(vehicles), rows)
    return xlsx_response(content, export_filename("schedule", region.code, region.timezone))


@router.post("/schedules/check", response_model=SchedulePreview, summary="Check a schedule file")
async def check_schedule(
    operator_id: str,
    file: UploadFile = File(description="The filled-in .xlsx template, at most 2 MB"),
    user: CurrentUser = Depends(require_permission(Module.OPERATIONS, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> SchedulePreview:
    """Nothing is stored: the answer is the preview, or 422 with every problem."""
    return await check_schedule_file(provider, scope, operator_id, file)
