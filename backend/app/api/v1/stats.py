"""Statistics: KPIs, their export and the charts.

Requirements 6.3, 7.2; FR-DASH-05, FR-STAT-01/04/05.

    GET /stats/kpis         dashboard.view     the KPI set for a period (D-042: every role sees
                                               the dashboard's Key stats panel; the Statistics
                                               page itself needs statistics.view in the UI)
    GET /stats/kpis/export  statistics.export  the same KPI set as an .xlsx file (FR-STAT-01)
    GET /stats/charts       statistics.view    calls by outcome, pooled or solo, by hour of
                                               day and by day (FR-STAT-04)

All three take operator_id (FR-STAT-05): only that operator's fleet, as the provider
scopes operator accounts. An operator of another region, or one that does not exist,
is a 404. Operator accounts always get their own fleet; naming another operator is a 404.

The period is either a name in the region's calendar (today, week, month; default
today) or a date range date_from..date_to (YYYY-MM-DD, both included, at most 366 days,
checked by the shared list parameters in app/api/listing.py). It is converted to UTC
here (D-018), and the provider computes the KPIs (C-5). Operator accounts get their
own fleet's KPIs (the provider applies the scope).
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import get_region_scope, require_permission
from app.api.listing import DateRange, ListParamError, current_region, date_range_params
from app.api.v1.fleet import XLSX_RESPONSE
from app.core.periods import PeriodName, date_range, named_period
from app.core.permissions import Action, CurrentUser, Module
from app.core.units import metres_to
from app.export.labels import text
from app.export.xlsx import (
    CellValue,
    Column,
    build_workbook,
    export_filename,
    export_locale,
    xlsx_response,
)
from app.providers.base import DispatchProvider
from app.providers.errors import NotFoundError
from app.providers.factory import get_provider
from app.schemas.query import RegionScope
from app.schemas.region import Region
from app.schemas.stats import KpiSet, StatsCharts

router = APIRouter(prefix="/stats", tags=["stats"])

PERIOD_PARAM = Query(
    default=None, description="today, week or month in the region's calendar (default today)"
)


def _period(
    period: PeriodName | None, dates: DateRange, region: Region
) -> tuple[datetime, datetime]:
    """The UTC [start, end) of a named period or a date range (not both; default today)."""
    if dates.date_from is None or dates.date_to is None:
        name = period or PeriodName.TODAY
        return named_period(name, _now(), region.timezone, region.first_day_of_week)
    if period is not None:
        raise ListParamError.for_field(
            "period", "Give a period or a date range, not both", "period_conflict"
        )
    return date_range(dates.date_from, dates.date_to, region.timezone)


async def stats_scope(
    operator_id: str | None = Query(
        default=None, description="Only this operator's fleet (FR-STAT-05)"
    ),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> RegionScope:
    """The request's scope, limited to one operator when operator_id is given."""
    if operator_id is None or operator_id == scope.operator_id:
        return scope
    if scope.operator_id is not None:  # an operator account naming another operator
        raise NotFoundError("operator", operator_id)
    await provider.get_operator(scope, operator_id)  # 404 if not in this region
    return scope.model_copy(update={"operator_id": operator_id})


@router.get("/kpis", response_model=KpiSet, summary="KPIs for a period")
async def get_kpis(
    period: PeriodName | None = PERIOD_PARAM,
    # Dependencies run in this order: permission (403), then scope (404), then the dates.
    user: CurrentUser = Depends(require_permission(Module.DASHBOARD, Action.VIEW)),
    scope: RegionScope = Depends(stats_scope),
    region: Region = Depends(current_region),
    dates: DateRange = Depends(date_range_params),
    provider: DispatchProvider = Depends(get_provider),
) -> KpiSet:
    start, end = _period(period, dates, region)
    return await provider.get_kpis(scope, start, end)


@router.get("/charts", response_model=StatsCharts, summary="Statistics charts for a period")
async def get_charts(
    period: PeriodName | None = PERIOD_PARAM,
    user: CurrentUser = Depends(require_permission(Module.STATISTICS, Action.VIEW)),
    scope: RegionScope = Depends(stats_scope),
    region: Region = Depends(current_region),
    dates: DateRange = Depends(date_range_params),
    provider: DispatchProvider = Depends(get_provider),
) -> StatsCharts:
    """Calls by outcome, pooled or solo, by hour of day and by day (zeros included)."""
    start, end = _period(period, dates, region)
    return await provider.get_charts(scope, start, end)


# ---------------------------------------------------------------- export (FR-STAT-01)


@dataclass(frozen=True)
class KpiRow:
    """One line of the statistics file: a label key, the value and a unit key ("" = none)."""

    label: str
    value: CellValue
    unit: str = ""


def _rounded(value: float | None, digits: int, factor: float = 1.0) -> float | None:
    return None if value is None else round(value * factor, digits)


def kpi_rows(kpis: KpiSet, region: Region) -> list[KpiRow]:
    """The period, then every requirements 6.3 KPI in the region's units (empty value = no data).

    Waits are in minutes, distance in the region's unit, rates and the pooling ratio in %.
    """
    zone = ZoneInfo(region.timezone)
    first_day: date = kpis.period_start.astimezone(zone).date()
    last_day: date = (kpis.period_end.astimezone(zone) - timedelta(days=1)).date()
    distance_unit = f"distance_unit.{region.distance_unit.value}"
    return [
        KpiRow("kpi.period_start", first_day),
        KpiRow("kpi.period_end", last_day),
        KpiRow("kpi.calls", kpis.calls, "unit.calls"),
        KpiRow("kpi.completed_trips", kpis.completed_trips, "unit.calls"),
        KpiRow("kpi.riders_served", kpis.riders_served, "unit.riders"),
        KpiRow("kpi.cancellations", kpis.cancellations, "unit.calls"),
        KpiRow("kpi.no_shows", kpis.no_shows, "unit.calls"),
        KpiRow(
            "kpi.distance",
            round(metres_to(kpis.distance_m, region.distance_unit), 1),
            distance_unit,
        ),
        KpiRow("kpi.avg_wait", _rounded(kpis.avg_wait_s, 1, 1 / 60), "unit.minutes"),
        KpiRow(
            "kpi.avg_expected_wait_cancelled",
            _rounded(kpis.avg_expected_wait_cancelled_s, 1, 1 / 60),
            "unit.minutes",
        ),
        KpiRow("kpi.detour_rate_distance", _rounded(kpis.detour_rate_distance_pct, 1), "unit.pct"),
        KpiRow("kpi.detour_rate_time", _rounded(kpis.detour_rate_time_pct, 1), "unit.pct"),
        KpiRow("kpi.occupancy", _rounded(kpis.occupancy, 2), "unit.riders_per_vehicle"),
        KpiRow("kpi.pooling_ratio", _rounded(kpis.pooling_ratio, 1, 100), "unit.pct"),
    ]


@router.get(
    "/kpis/export",
    response_class=Response,
    responses=XLSX_RESPONSE,
    summary="KPIs for a period as an Excel file",
)
async def export_kpis(
    period: PeriodName | None = PERIOD_PARAM,
    user: CurrentUser = Depends(require_permission(Module.STATISTICS, Action.EXPORT)),
    scope: RegionScope = Depends(stats_scope),
    region: Region = Depends(current_region),
    dates: DateRange = Depends(date_range_params),
    locale: str = Depends(export_locale),
    provider: DispatchProvider = Depends(get_provider),
) -> Response:
    """One row per KPI (name, value, unit) after the period's first and last day."""
    start, end = _period(period, dates, region)
    kpis = await provider.get_kpis(scope, start, end)
    columns: list[Column[KpiRow]] = [
        Column("col.kpi", lambda row: text(locale, row.label), width=36),
        Column("col.value", lambda row: row.value, width=14),
        Column("col.unit", lambda row: text(locale, row.unit) if row.unit else "", width=20),
    ]
    content = build_workbook(
        columns,
        kpi_rows(kpis, region),
        locale=locale,
        timezone=region.timezone,
        sheet_title="sheet.statistics",
    )
    return xlsx_response(content, export_filename("statistics", region.code, region.timezone))


def _now() -> datetime:
    return datetime.now(UTC)
