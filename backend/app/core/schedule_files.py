"""Schedule files (FR-OPS-04, requirements 15 Q-7 default: our own .xlsx template).

The template is one sheet "Schedule" with a header row and one row per block:

    Vehicle | Weekday | Start | End | Kind
    DJ01    | Mon     | 06:00 | 12:00 | In service

- Vehicle: the vehicle's name (display name) in the operator's fleet;
- Weekday: Mon..Sun, Monday..Sunday, 월..일, 월요일..일요일 or 1..7 (1 = Monday);
- Start, End: the region's wall-clock time "HH:MM" from 00:00 to 29:59, so a block may run
  past midnight ("25:00" = 01:00 the next morning, NFR-I18N-09); real Excel times work too;
- Kind: a block kind (requirements 5.3) by its English or Korean name, or its code (in_service...).

A second sheet "Read me" explains this in the file's language; a hidden sheet "Lists" feeds
the drop-downs of the Weekday and Kind columns. The template is written in the user's
language and filled with the operator's schedule in effect, so editing it is the easy way
to make the next version.

read_rows() reads an uploaded file into raw rows (problems with the file itself are field
errors on "file": file_type, file_too_large {max_mb}, no_rows, schedule_too_long {max});
check_rows() turns them into blocks, with every problem as a field error named
rows.<Excel row number>.<column> (vehicle, weekday, start, end, kind): missing,
operator_vehicle, weekday, service_time, end_before_start, enum and overlap {row}.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from io import BytesIO
from itertools import pairwise
from typing import Any
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.worksheet.datavalidation import DataValidation

from app.schemas.enums import ScheduleBlockKind
from app.schemas.problem import FieldError

MAX_FILE_MB = 2
MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024
MAX_ROWS = 5000
SHEET = "Schedule"
COLUMNS = ("vehicle", "weekday", "start", "end", "kind")
_EXCEL_EPOCH = datetime(1899, 12, 30)

WEEKDAYS: dict[str, tuple[str, ...]] = {
    "en": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
    "ko": ("월", "화", "수", "목", "금", "토", "일"),
}
_WEEKDAY_LONG = {
    "en": ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"),
    "ko": ("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일"),
}
KIND_NAMES: dict[str, dict[ScheduleBlockKind, str]] = {
    "en": {
        ScheduleBlockKind.PREP_WRAPUP: "Preparation and wrap-up",
        ScheduleBlockKind.IN_SERVICE: "In service",
        ScheduleBlockKind.BREAK: "Break",
        ScheduleBlockKind.RESERVED_SERVICE: "Reserved service",
        ScheduleBlockKind.ROUTE_RESERVATION: "Route reservation",
        ScheduleBlockKind.FIXED_ROUTE: "Fixed route",
    },
    "ko": {
        ScheduleBlockKind.PREP_WRAPUP: "준비·마감",
        ScheduleBlockKind.IN_SERVICE: "운행",
        ScheduleBlockKind.BREAK: "휴식",
        ScheduleBlockKind.RESERVED_SERVICE: "예약 운행",
        ScheduleBlockKind.ROUTE_RESERVATION: "노선 예약",
        ScheduleBlockKind.FIXED_ROUTE: "고정 노선",
    },
}
HEADERS = {
    "en": ("Vehicle", "Weekday", "Start", "End", "Kind"),
    "ko": ("호차", "요일", "시작", "종료", "구분"),
}
README = {
    "en": (
        "How to fill in this schedule",
        "One row per block of a vehicle's week, on the sheet Schedule.",
        "Vehicle: the vehicle's name as in Fleet > Vehicles (e.g. DJ01).",
        "Weekday: Mon to Sun (or 1 to 7, 1 = Monday).",
        "Start and End: the region's local time HH:MM. A block may run past midnight: "
        "25:00 is 01:00 the next morning (at most 29:59).",
        "Kind: pick one from the list.",
        "Blocks of the same vehicle on the same weekday must not overlap.",
        "Upload the file on Operations > Schedule. It is checked and shown before you choose "
        "when it applies.",
    ),
    "ko": (
        "운행 스케줄 작성 방법",
        "Schedule 시트에 호차별 주간 운행 블록을 한 줄씩 적습니다.",
        "호차: 차량 관리에 등록된 호차 이름 (예: DJ01).",
        "요일: 월~일 (또는 1~7, 1 = 월요일).",
        "시작·종료: 지역 현지 시각 HH:MM. 자정을 넘길 수 있습니다: 25:00은 다음 날 01:00입니다 "
        "(최대 29:59).",
        "구분: 목록에서 고릅니다.",
        "같은 호차의 같은 요일 블록은 겹치면 안 됩니다.",
        "운영 관리 > 운행 스케줄에서 파일을 올리면 검사하고 미리 보여 준 뒤 적용 시각을 정합니다.",
    ),
}


class ScheduleFileError(Exception):
    """The upload cannot be read as a schedule; `error` says why (field "file")."""

    def __init__(self, code: str, message: str, **params: str | int | float | bool) -> None:
        super().__init__(message)
        self.error = FieldError(field="file", message=message, code=code, params=params or None)


@dataclass(frozen=True)
class TemplateRow:
    vehicle: str
    weekday: int  # 0 = Monday
    start: str
    end: str
    kind: ScheduleBlockKind


@dataclass(frozen=True)
class FileRow:
    """One filled-in row of an uploaded file, as written (row = its Excel row number)."""

    row: int
    values: tuple[Any, ...]


@dataclass(frozen=True)
class CheckedBlock:
    row: int
    vehicle: str
    weekday: int
    start: str
    end: str
    kind: ScheduleBlockKind


def _language(locale: str) -> str:
    return locale if locale in HEADERS else "en"


def build_template(locale: str, vehicles: list[str], rows: list[TemplateRow]) -> bytes:
    """The template in `locale`, filled with `rows`; `vehicles` feeds the Vehicle drop-down."""
    language = _language(locale)
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = SHEET
    sheet.append(list(HEADERS[language]))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    for letter, width in zip("ABCDE", (12, 12, 10, 10, 26), strict=True):
        sheet.column_dimensions[letter].width = width
    kinds = KIND_NAMES[language]
    for row in rows:
        sheet.append(
            [row.vehicle, WEEKDAYS[language][row.weekday], row.start, row.end, kinds[row.kind]]
        )
    for cell in sheet["C"][1:] + sheet["D"][1:]:
        cell.number_format = "@"  # keep "25:00" as text

    lists = workbook.create_sheet("Lists")
    lists.sheet_state = "hidden"
    for index, value in enumerate(WEEKDAYS[language], start=1):
        lists.cell(row=index, column=1, value=value)
    for index, value in enumerate(kinds.values(), start=1):
        lists.cell(row=index, column=2, value=value)
    for index, value in enumerate(vehicles, start=1):
        lists.cell(row=index, column=3, value=value)
    last = MAX_ROWS + 1
    validations = [
        ("B", f"Lists!$A$1:$A${len(WEEKDAYS[language])}"),
        ("E", f"Lists!$B$1:$B${len(kinds)}"),
    ]
    if vehicles:
        validations.append(("A", f"Lists!$C$1:$C${len(vehicles)}"))
    for column, source in validations:
        validation = DataValidation(type="list", formula1=f"={source}", allow_blank=True)
        validation.add(f"{column}2:{column}{last}")
        sheet.add_data_validation(validation)

    readme = workbook.create_sheet("Read me")
    readme.column_dimensions["A"].width = 110
    for index, line in enumerate(README[language], start=1):
        cell = readme.cell(row=index, column=1, value=line)
        if index == 1:
            cell.font = Font(bold=True, size=13)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def read_rows(content: bytes) -> list[FileRow]:
    """The filled-in rows of the sheet "Schedule" (or the first sheet), below its header."""
    if len(content) > MAX_FILE_BYTES:
        raise ScheduleFileError(
            "file_too_large", f"Files can be at most {MAX_FILE_MB} MB", max_mb=MAX_FILE_MB
        )
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except (BadZipFile, KeyError, OSError, ValueError) as exc:
        raise ScheduleFileError("file_type", "Upload the .xlsx schedule template") from exc
    try:
        sheet = workbook[SHEET] if SHEET in workbook.sheetnames else workbook.worksheets[0]
        rows: list[FileRow] = []
        for number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            cells = tuple(values[: len(COLUMNS)]) + (None,) * (len(COLUMNS) - len(values))
            if all(value is None or str(value).strip() == "" for value in cells):
                continue
            rows.append(FileRow(number, cells))
            if len(rows) > MAX_ROWS:
                raise ScheduleFileError(
                    "schedule_too_long", f"At most {MAX_ROWS} rows", max=MAX_ROWS
                )
    finally:
        workbook.close()
    if not rows:
        raise ScheduleFileError("no_rows", "The schedule has no rows")
    return rows


def _weekday(value: Any) -> int | None:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return int(value) - 1 if float(value).is_integer() and 1 <= value <= 7 else None
    text = str(value or "").strip().lower()
    if text.isdigit():
        return _weekday(int(text))
    for language in WEEKDAYS:
        for names in (WEEKDAYS[language], _WEEKDAY_LONG[language]):
            lowered = [name.lower() for name in names]
            if text in lowered:
                return lowered.index(text)
    return None


def _minutes(value: Any) -> int | None:
    """Minutes after midnight, 0..29*60+59, from "HH:MM" text or an Excel time."""
    if isinstance(value, time):
        return value.hour * 60 + value.minute
    if isinstance(value, timedelta):
        return round(value.total_seconds() / 60)
    if isinstance(value, datetime):  # an Excel time past 24:00 is a date in 1899/1900
        if value.year <= 1900:
            return round((value - _EXCEL_EPOCH).total_seconds() / 60)
        return value.hour * 60 + value.minute
    if isinstance(value, int | float) and not isinstance(value, bool):
        return round(float(value) * 24 * 60)  # a fraction of a day
    text = str(value or "").strip()
    hours, colon, rest = text.partition(":")
    if not colon or not hours.isdigit() or len(rest) < 2 or not rest[:2].isdigit():
        return None
    if rest[2:] not in ("", ":00"):
        return None
    return int(hours) * 60 + int(rest[:2]) if int(rest[:2]) < 60 else None


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _kind(value: Any) -> ScheduleBlockKind | None:
    text = str(value or "").strip()
    for kind in ScheduleBlockKind:
        if text.lower() == kind.value:
            return kind
    for names in KIND_NAMES.values():
        for kind, name in names.items():
            if text.lower() == name.lower():
                return kind
    return None


def check_rows(
    rows: list[FileRow], vehicles: set[str]
) -> tuple[list[CheckedBlock], list[FieldError]]:
    """The rows as blocks, and every problem (rows.<n>.<column>). Overlaps are checked per
    vehicle and weekday."""
    blocks: list[CheckedBlock] = []
    errors: list[FieldError] = []

    def error(at: int, column: str, code: str, message: str, **params: Any) -> None:
        errors.append(
            FieldError(
                field=f"rows.{at}.{column}", message=message, code=code, params=params or None
            )
        )

    for file_row in rows:
        vehicle_cell, weekday_cell, start_cell, end_cell, kind_cell = file_row.values
        row = file_row.row
        vehicle = str(vehicle_cell or "").strip()
        weekday = _weekday(weekday_cell)
        start = _minutes(start_cell)
        end = _minutes(end_cell)
        kind = _kind(kind_cell)
        problems = len(errors)
        if not vehicle:
            error(row, "vehicle", "missing", "Required")
        elif vehicle not in vehicles:
            error(row, "vehicle", "operator_vehicle", "Not a vehicle of this operator")
        if weekday is None:
            error(row, "weekday", "weekday", "Use Mon..Sun or 1..7")
        for column, minutes in (("start", start), ("end", end)):
            if minutes is None or not 0 <= minutes < 30 * 60:
                error(row, column, "service_time", "Use HH:MM from 00:00 to 29:59")
        if start is not None and end is not None and len(errors) == problems and end <= start:
            error(row, "end", "end_before_start", "Must be after the start")
        if kind is None:
            error(row, "kind", "enum", "Pick a kind from the list")
        if len(errors) == problems:
            assert weekday is not None and start is not None and end is not None and kind
            blocks.append(CheckedBlock(row, vehicle, weekday, _hhmm(start), _hhmm(end), kind))

    by_day: dict[tuple[str, int], list[CheckedBlock]] = {}
    for block in blocks:
        by_day.setdefault((block.vehicle, block.weekday), []).append(block)
    for day in by_day.values():
        day.sort(key=lambda block: block.start)
        for earlier, later in pairwise(day):
            if later.start < earlier.end:
                error(later.row, "start", "overlap", "Overlaps another block", row=earlier.row)
    errors.sort(key=lambda e: (int(e.field.split(".")[1]), COLUMNS.index(e.field.split(".")[2])))
    return blocks, errors
