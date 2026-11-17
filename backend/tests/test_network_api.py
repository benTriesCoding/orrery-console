"""GET /stops, /stops/export and /service-areas (Phase 4.11 and 6.6, requirements 7.1, 7.2,
FR-MAP-05..09) and the shared list parameters. Who may export is in test_access_matrix.py;
the service-area list, reads and edits (Phase 11.1) in test_service_areas_api.py.
"""

from collections.abc import AsyncIterator
from io import BytesIO

import httpx
import pytest
from openpyxl import load_workbook

from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.refs import region_id_by_code
from app.seed import seed_accounts
from tests.factories import api_login

STOPS = f"{API_V1_PREFIX}/stops"


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[tuple[httpx.AsyncClient, str]]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        await session.commit()
        dj = await region_id_by_code(session, "DJ")
    assert dj is not None
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            password = get_settings().demo_password_counselor.get_secret_value()
            await api_login(http, "demo.counselor", password)
            yield http, dj
    await dispose_engine()


def codes(response: httpx.Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [stop["code"] for stop in response.json()["items"]]


async def test_stops_page_filter_sort_and_search(api: tuple[httpx.AsyncClient, str]) -> None:
    http, dj = api

    async def get(**params: str) -> httpx.Response:
        return await http.get(STOPS, params={"region_id": dj, **params})

    first = await get()
    assert first.json()["total"] == 40
    assert (first.json()["page"], first.json()["page_size"]) == (1, 20)
    assert codes(first)[:11] == [f"DJ{i}" for i in range(1, 12)]
    assert codes(await get(page="2", page_size="10"))[0] == "DJ11"
    assert codes(await get(page_size="100", sort="code:desc"))[:2] == ["DJ40", "DJ39"]
    by_type = (await get(page_size="100", sort="call_type:asc,code:desc")).json()["items"]
    expected = ["both"] * 10 + ["on_demand"] * 24 + ["reservation"] * 6  # alphabetical
    assert [stop["call_type"] for stop in by_type] == expected
    numbers = [int(stop["code"].removeprefix("DJ")) for stop in by_type[:10]]
    assert numbers == sorted(numbers, reverse=True)
    assert len(codes(await get(call_type="reservation"))) == 6
    assert len(codes(await get(status="inactive"))) == 1
    assert len(codes(await get(category="new"))) == 4
    assert codes(await get(category="temporary")) == ["DJ14", "DJ38"]
    assert codes(await get(category="existing", status="inactive")) == ["DJ31"]
    assert codes(await get(q="dj1", q_field="code")) == ["DJ1", *[f"DJ{i}" for i in range(10, 20)]]
    assert codes(await get(q="science park north", q_field="name")) == ["DJ1"]
    assert codes(await get(q="과학단지 북문")) == ["DJ1"]  # the name in every language
    assert codes(await get(q="dj1", q_field="name")) == []


@pytest.mark.parametrize(
    ("params", "field", "code"),
    [
        ({"page_size": "15"}, "page_size", "enum"),
        ({"page": "0"}, "page", "greater_than_equal"),
        ({"sort": "name:asc"}, "sort", "invalid_sort"),
        ({"sort": "code:up"}, "sort", "invalid_sort"),
        ({"q_field": "phone"}, "q_field", "enum"),
        ({"call_type": "bus"}, "call_type", "enum"),
        ({"category": "old"}, "category", "enum"),
    ],
)
async def test_bad_list_parameters_are_422(
    api: tuple[httpx.AsyncClient, str], params: dict[str, str], field: str, code: str
) -> None:
    http, dj = api

    response = await http.get(STOPS, params={"region_id": dj, **params})

    assert response.status_code == 422
    error = response.json()["errors"][0]
    assert (error["field"], error["code"]) == (field, code)


def _rows(response: httpx.Response) -> list[tuple[object, ...]]:
    sheet = load_workbook(BytesIO(response.content)).active
    assert sheet is not None
    return list(sheet.iter_rows(values_only=True))


async def test_stops_export_follows_the_filters_with_every_name(
    api: tuple[httpx.AsyncClient, str],
) -> None:
    http, dj = api
    await api_login(http, "demo.admin", get_settings().demo_password_admin.get_secret_value())

    english = await http.get(
        f"{STOPS}/export",
        params={"region_id": dj, "call_type": "reservation"},
        headers={"Accept-Language": "en"},
    )
    korean = await http.get(
        f"{STOPS}/export", params={"region_id": dj}, headers={"Accept-Language": "ko"}
    )

    assert english.status_code == 200, english.text
    assert 'filename="stops_DJ_' in english.headers["content-disposition"]
    rows = _rows(english)
    assert rows[0] == (
        "No.",
        "Stop ID",
        "Call type",
        "Category",
        "Status",
        "Name (English)",
        "Name (Korean)",
        "Latitude",
        "Longitude",
    )
    assert len(rows) == 1 + 6
    assert {row[2] for row in rows[1:]} == {"Reservation"}
    in_korean = _rows(korean)
    assert in_korean[0][:3] == ("번호", "정류장 ID", "호출 유형")
    # The name in the export's own language comes first.
    assert in_korean[0][5:7] == ("정류장명(한국어)", "정류장명(영어)")
    assert len(in_korean) == 1 + 40
    first = in_korean[1]
    assert first[:2] == (1, "DJ1") and first[5:7] == ("과학단지 북문", "Science Park North")
    assert isinstance(first[7], float) and isinstance(first[8], float)
    inactive = next(row for row in in_korean if row[1] == "DJ31")
    assert inactive[4] == "운영 중지"


async def test_service_areas(api: tuple[httpx.AsyncClient, str]) -> None:
    http, dj = api

    response = await http.get(f"{API_V1_PREFIX}/service-areas", params={"region_id": dj})

    assert response.status_code == 200
    page = response.json()
    assert (page["total"], page["page"], page["page_size"]) == (2, 1, 20)
    assert [area["kind"] for area in page["items"]] == ["boundary", "green_zone"]
    assert all(area["geometry"]["type"] in ("Polygon", "MultiPolygon") for area in page["items"])
