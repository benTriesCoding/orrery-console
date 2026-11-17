"""The schedule template and reading uploaded schedules (Phase 11.4, FR-OPS-04, Q-7)."""

from datetime import time, timedelta
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from app.core.schedule_files import (
    FileRow,
    ScheduleFileError,
    TemplateRow,
    build_template,
    check_rows,
    read_rows,
)
from app.schemas.enums import ScheduleBlockKind


def workbook(*rows: tuple[object, ...]) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Schedule"
    sheet.append(["Vehicle", "Weekday", "Start", "End", "Kind"])
    for row in rows:
        sheet.append(list(row))
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def test_the_template_is_filled_in_the_users_language_and_reads_back() -> None:
    rows = [
        TemplateRow("DJ01", 0, "06:00", "12:00", ScheduleBlockKind.IN_SERVICE),
        TemplateRow("DJ01", 0, "12:00", "12:30", ScheduleBlockKind.BREAK),
        TemplateRow("DJ02", 6, "22:00", "25:30", ScheduleBlockKind.FIXED_ROUTE),
    ]

    content = build_template("ko", ["DJ01", "DJ02"], rows)

    book = load_workbook(BytesIO(content))
    assert book.sheetnames == ["Schedule", "Lists", "Read me"]
    assert [cell.value for cell in book["Schedule"][1]] == ["호차", "요일", "시작", "종료", "구분"]
    assert [cell.value for cell in book["Schedule"][4]] == [
        "DJ02",
        "일",
        "22:00",
        "25:30",
        "고정 노선",
    ]
    assert book["Lists"].sheet_state == "hidden"
    blocks, errors = check_rows(read_rows(content), {"DJ01", "DJ02"})
    assert errors == []
    assert [(b.row, b.vehicle, b.weekday, b.start, b.end, b.kind) for b in blocks] == [
        (2, "DJ01", 0, "06:00", "12:00", ScheduleBlockKind.IN_SERVICE),
        (3, "DJ01", 0, "12:00", "12:30", ScheduleBlockKind.BREAK),
        (4, "DJ02", 6, "22:00", "25:30", ScheduleBlockKind.FIXED_ROUTE),
    ]


def test_other_ways_of_writing_days_times_and_kinds_are_read() -> None:
    content = workbook(
        ("DJ01", 2, time(6, 30), time(9, 0), "in_service"),
        ("DJ01", "Tuesday", "09:00", 0.5, "Preparation and wrap-up"),
        ("DJ01", "수요일", timedelta(hours=23), timedelta(hours=26), "예약 운행"),
        (None, None, None, None, None),  # empty rows are skipped
    )

    blocks, errors = check_rows(read_rows(content), {"DJ01"})

    assert errors == []
    assert [(b.weekday, b.start, b.end, b.kind.value) for b in blocks] == [
        (1, "06:30", "09:00", "in_service"),
        (1, "09:00", "12:00", "prep_wrapup"),
        (2, "23:00", "26:00", "reserved_service"),
    ]


def test_every_problem_is_named_by_row_and_column() -> None:
    rows = [
        FileRow(2, ("DJ99", "Mon", "06:00", "07:00", "In service")),
        FileRow(3, ("DJ01", "Someday", "6am", "30:00", "Lunch")),
        FileRow(4, ("DJ01", "Mon", "09:00", "08:00", "Break")),
        FileRow(5, ("", "Mon", "06:00", "07:00", "Break")),
        FileRow(6, ("DJ01", "Mon", "06:00", "08:00", "Break")),
        FileRow(7, ("DJ01", "Mon", "07:30", "09:00", "In service")),
    ]

    blocks, errors = check_rows(rows, {"DJ01"})

    assert [(e.field, e.code) for e in errors] == [
        ("rows.2.vehicle", "operator_vehicle"),
        ("rows.3.weekday", "weekday"),
        ("rows.3.start", "service_time"),
        ("rows.3.end", "service_time"),
        ("rows.3.kind", "enum"),
        ("rows.4.end", "end_before_start"),
        ("rows.5.vehicle", "missing"),
        ("rows.7.start", "overlap"),
    ]
    assert errors[-1].params == {"row": 6}
    assert [block.row for block in blocks] == [6, 7]


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"not a spreadsheet", "file_type"),
        (workbook(), "no_rows"),
        (b"x" * (2 * 1024 * 1024 + 1), "file_too_large"),
    ],
    ids=["not_xlsx", "empty", "too_large"],  # the workbook's bytes hold a timestamp
)
def test_unreadable_files_are_refused(content: bytes, code: str) -> None:
    with pytest.raises(ScheduleFileError) as caught:
        read_rows(content)

    assert (caught.value.error.field, caught.value.error.code) == ("file", code)
