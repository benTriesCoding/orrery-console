"""Excel export for list pages (requirements 7.1 Export, FR-LIST-04, NFR-PRIV-02).

Every GET <list>/export endpoint does the same four things:

    rows = await collect_rows(lambda q: provider.list_vehicles(scope, q), query)
    content = build_workbook(VEHICLE_COLUMNS, rows, locale=..., timezone=..., reveal_pii=...)
    name = export_filename("vehicles", region.code, region.timezone)
    return xlsx_response(content, name)

- collect_rows() reads every page of the filtered list; more than MAX_EXPORT_ROWS
  (50,000) rows is a 422 "too_many_rows" (narrow the filters), never a silently cut file.
- build_workbook() writes one sheet: localized bold headers (labels.py), then one row per
  item. Timestamps are shown in the region's timezone as real Excel dates; columns marked
  pii="phone" / "email" are masked unless the user has pii.reveal. Text never becomes a
  formula, even if it starts with "=" (spreadsheet formula injection).
- export_filename(): <page>_<region>_<YYYYMMDD-HHmm>.xlsx in the region's local time.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from http import HTTPStatus
from io import BytesIO
from typing import Any, Literal
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import Request, Response
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.masking import mask_email, mask_phone
from app.export.labels import pick_locale, text
from app.schemas.problem import FieldError
from app.schemas.query import Page, Query

MAX_EXPORT_ROWS = 50_000
EXPORT_PAGE_SIZE = 1_000  # rows read from the provider per call
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DATETIME_FORMAT = "yyyy-mm-dd hh:mm"
DATE_FORMAT = "yyyy-mm-dd"

CellValue = str | int | float | bool | date | datetime | None
Pii = Literal["phone", "email"]


class ExportTooLargeError(AppError):
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    slug = "validation"
    title = "Validation failed"

    def __init__(self, total: int) -> None:
        error = FieldError(
            field="export",
            message=f"At most {MAX_EXPORT_ROWS} rows can be exported; narrow the filters",
            code="too_many_rows",
            params={"max": MAX_EXPORT_ROWS, "total": total},
        )
        super().__init__(errors=[error])


@dataclass(frozen=True)
class Column[T]:
    """One spreadsheet column.

    header: a key in labels.py (params fill its {placeholders});
    value:  reads the cell value from a row (str, number, bool, date, aware datetime, None);
    pii:    "phone" or "email" masks the value unless the user may reveal contact data;
    width:  column width in characters.
    """

    header: str
    value: Callable[[T], CellValue]
    pii: Pii | None = None
    width: int = 16
    header_params: tuple[tuple[str, str], ...] = ()


async def collect_rows[T](read: Callable[[Query], Awaitable[Page[T]]], query: Query) -> list[T]:
    """Every row of the filtered list (same filters and sort), page by page."""
    rows: list[T] = []
    page = 1
    while True:
        batch = await read(query.model_copy(update={"page": page, "page_size": EXPORT_PAGE_SIZE}))
        if batch.total > MAX_EXPORT_ROWS:
            raise ExportTooLargeError(batch.total)
        rows.extend(batch.items)
        if not batch.items or len(rows) >= batch.total:
            return rows
        page += 1


def _cell_value(value: CellValue, zone: ZoneInfo) -> CellValue:
    if isinstance(value, datetime):
        # Excel has no timezones: write the region's local wall-clock time.
        aware = value if value.tzinfo else value.replace(tzinfo=UTC)
        return aware.astimezone(zone).replace(tzinfo=None)
    return value


def _masked(value: CellValue, pii: Pii | None, reveal: bool) -> CellValue:
    if pii is None or reveal or not isinstance(value, str):
        return value
    return mask_phone(value) if pii == "phone" else mask_email(value)


def _write_header(sheet: Any, columns: Sequence[Column[Any]], locale: str) -> None:
    bold = Font(bold=True)
    cells = []
    for column in columns:
        cell = WriteOnlyCell(sheet, value=text(locale, column.header, **dict(column.header_params)))
        cell.font = bold
        cells.append(cell)
    sheet.append(cells)


def build_workbook[T](
    columns: Sequence[Column[T]],
    rows: Sequence[T],
    *,
    locale: str,
    timezone: str,
    reveal_pii: bool = False,
    sheet_title: str = "Export",
) -> bytes:
    """The .xlsx file as bytes: a header row, then one row per item.

    `sheet_title` is a label key (labels.py, e.g. "sheet.stops"), so the sheet's name is in
    the export's language too (D-184); text that is not a key is used as it is.
    """
    zone = ZoneInfo(timezone)
    workbook = Workbook(write_only=True)
    title = text(locale, sheet_title)
    sheet = workbook.create_sheet(title=title[:31])  # Excel limits titles to 31 chars
    sheet.freeze_panes = "A2"  # keep the header visible while scrolling
    for index, column in enumerate(columns, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = column.width
    _write_header(sheet, columns, locale)

    for row in rows:
        cells = []
        for column in columns:
            value = _cell_value(_masked(column.value(row), column.pii, reveal_pii), zone)
            # The type stubs omit plain dates, which openpyxl writes fine.
            cell = WriteOnlyCell(sheet, value=value)  # type: ignore[arg-type]
            if isinstance(value, str):
                cell.data_type = "s"  # plain text, even when it starts with "=" (no formulas)
            elif isinstance(value, datetime):
                cell.number_format = DATETIME_FORMAT
            elif isinstance(value, date):
                cell.number_format = DATE_FORMAT
            cells.append(cell)
        sheet.append(cells)

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


async def export_locale(request: Request) -> str:
    """Dependency: the export language from Accept-Language (en or ko), else the default."""
    return pick_locale(request.headers.get("accept-language"), get_settings().default_locale)


def export_filename(page: str, region_code: str, timezone: str, now: datetime | None = None) -> str:
    """<page>_<region>_<YYYYMMDD-HHmm>.xlsx, stamped in the region's local time (FR-LIST-04)."""
    local = (now or datetime.now(UTC)).astimezone(ZoneInfo(timezone))
    return f"{page}_{region_code}_{local:%Y%m%d-%H%M}.xlsx"


def xlsx_response(content: bytes, filename: str) -> Response:
    """A download response; the browser saves it under `filename`."""
    disposition = f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quote(filename)}"
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": disposition, "Cache-Control": "no-store"},
    )
