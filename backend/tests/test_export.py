"""Excel export helper (app/export/, Phase 5.2): headers, masking, cap, file names, language."""

from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.export.labels import pick_locale, text, value_text
from app.export.xlsx import (
    MAX_EXPORT_ROWS,
    XLSX_MEDIA_TYPE,
    Column,
    ExportTooLargeError,
    build_workbook,
    collect_rows,
    export_filename,
    xlsx_response,
)
from app.schemas.query import Page, Query


@dataclass
class Row:
    name: str
    phone: str
    seats: int
    seen_at: datetime


COLUMNS: list[Column[Row]] = [
    Column("col.vehicle_name", lambda row: row.name),
    Column("col.capacity", lambda row: row.seats),
    Column("col.driver", lambda row: row.phone, pii="phone"),
    Column("col.registered_at", lambda row: row.seen_at),
    Column("col.distance", lambda row: 1.5, header_params=(("unit", "km"),)),
]
ROWS = [
    Row("DJ01", "010-0000-1234", 15, datetime(2026, 10, 9, 15, 30, tzinfo=UTC)),
    Row("=SUM(A1:A2)", "010-0000-5678", 9, datetime(2026, 10, 9, 0, 0, tzinfo=UTC)),
]


def _sheet(content: bytes) -> list[tuple[object, ...]]:
    sheet = load_workbook(BytesIO(content)).active
    assert sheet is not None
    return list(sheet.iter_rows(values_only=True))


def test_workbook_has_localized_headers_local_times_and_masked_contacts() -> None:
    english = _sheet(build_workbook(COLUMNS, ROWS, locale="en", timezone="Asia/Seoul"))
    korean = _sheet(build_workbook(COLUMNS, ROWS, locale="ko", timezone="Asia/Seoul"))

    assert english[0] == ("Name", "Capacity (seats)", "Driver", "Registered", "Distance (km)")
    assert korean[0] == ("호차", "정원(석)", "기사", "등록일시", "거리(km)")
    # 15:30 UTC is 00:30 the next day in Seoul; numbers stay numbers.
    assert english[1] == ("DJ01", 15, "010-****-1234", datetime(2026, 10, 10, 0, 30), 1.5)
    assert len(english) == 3


def test_sheet_name_is_in_the_export_language() -> None:
    def title(locale: str, key: str) -> str:
        sheet = load_workbook(
            BytesIO(build_workbook(COLUMNS, ROWS, locale=locale, timezone="UTC", sheet_title=key))
        ).active
        assert sheet is not None
        return str(sheet.title)

    assert (title("en", "sheet.vehicles"), title("ko", "sheet.vehicles")) == ("Vehicles", "차량")
    assert title("ko", "Plain text") == "Plain text"  # not a key: used as it is


def test_contacts_are_shown_in_full_only_with_reveal() -> None:
    rows = _sheet(build_workbook(COLUMNS, ROWS, locale="en", timezone="UTC", reveal_pii=True))

    assert rows[1][2] == "010-0000-1234"


def test_text_never_becomes_a_formula() -> None:
    content = build_workbook(COLUMNS, ROWS, locale="en", timezone="UTC")
    sheet = load_workbook(BytesIO(content)).active
    assert sheet is not None

    cell = sheet["A3"]
    assert cell.value == "=SUM(A1:A2)" and cell.data_type == "s"


async def test_collect_rows_reads_every_page_with_the_same_filters() -> None:
    seen: list[Query] = []

    async def read(query: Query) -> Page[int]:
        seen.append(query)
        start = (query.page - 1) * query.page_size
        items = list(range(start, min(start + query.page_size, 2500)))
        return Page[int](items=items, total=2500, page=query.page, page_size=query.page_size)

    rows = await collect_rows(read, Query(q="dj", filters={"status": "active"}, page=3))

    assert rows == list(range(2500))
    assert [query.page for query in seen] == [1, 2, 3]
    assert all(query.q == "dj" and query.filters == {"status": "active"} for query in seen)


async def test_more_than_the_cap_is_refused() -> None:
    async def read(query: Query) -> Page[int]:
        return Page[int](items=[1], total=MAX_EXPORT_ROWS + 1, page=1, page_size=query.page_size)

    with pytest.raises(ExportTooLargeError) as caught:
        await collect_rows(read, Query())

    assert caught.value.errors is not None
    error = caught.value.errors[0]
    assert (error.code, error.params) == ("too_many_rows", {"max": 50000, "total": 50001})


def test_file_name_uses_the_regions_local_time() -> None:
    late_utc = datetime(2026, 10, 9, 16, 5, tzinfo=UTC)  # 01:05 on 10 Oct in Seoul

    assert export_filename("vehicles", "DJ", "Asia/Seoul", late_utc) == (
        "vehicles_DJ_20261010-0105.xlsx"
    )


def test_download_response_headers() -> None:
    response = xlsx_response(b"data", "trips_DJ_20261010-0105.xlsx")

    assert response.media_type == XLSX_MEDIA_TYPE
    assert response.headers["content-disposition"].startswith(
        'attachment; filename="trips_DJ_20261010-0105.xlsx"'
    )
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("ko-KR,ko;q=0.9,en;q=0.8", "ko"),
        ("en-US", "en"),
        ("fr-FR, ko;q=0.5", "ko"),
        ("ko;q=0.2, en;q=0.9", "en"),
        ("de", "en"),
        (None, "en"),
    ],
)
def test_export_language_comes_from_accept_language(header: str | None, expected: str) -> None:
    assert pick_locale(header) == expected


def test_texts_fall_back_to_english_then_the_key() -> None:
    assert value_text("ko", "fuel_type", "electric") == "전기"
    assert value_text("ko", "vehicle_status", "maintenance") == "정비 중"
    assert text("xx", "col.no") == "No."
    assert text("ko", "col.unknown") == "col.unknown"
    assert value_text("en", "fuel_type", None) == ""
