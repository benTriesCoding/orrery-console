"""Service areas over HTTP (Phase 11.1 and 11.2, FR-MAP-01..03).

Permissions per role are in test_access_matrix.py; provider behaviour in tests/contract/;
polygon checks in test_geometry.py. Here: the list (filter, search, sort, paging), one
area, edits and new areas with their checks and audit entries, and GeoJSON export and
import (dry run, create, update, all or nothing).
"""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.mock.models import ServiceAreaRow
from app.providers.mock.refs import region_id_by_code
from app.seed import seed_accounts
from app.store.models import AuditLogRow
from tests.factories import api_login

AREAS = f"{API_V1_PREFIX}/service-areas"
SQUARE = [[127.35, 36.37], [127.36, 36.37], [127.36, 36.38], [127.35, 36.38], [127.35, 36.37]]
BOW_TIE = {
    "type": "Polygon",
    "coordinates": [
        [[127.35, 36.37], [127.36, 36.38], [127.36, 36.37], [127.35, 36.38], [127.35, 36.37]]
    ],
}
NEW_AREA = {
    "name": {"ko": "새 권역", "en": "New area"},
    "kind": "restricted",
    "description": "Drawn in a test",
    "geometry": {"type": "Polygon", "coordinates": [SQUARE]},
    "visible_on_map": True,
}


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    csrf: str = ""

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, f"demo.{role}", password)

    async def get_list(self, **params: str) -> httpx.Response:
        return await self.http.get(AREAS, params={"region_id": self.region, **params})

    async def kinds(self, **params: str) -> list[str]:
        response = await self.get_list(**params)
        assert response.status_code == 200, response.text
        return [area["kind"] for area in response.json()["items"]]

    async def area_id(self, kind: str) -> str:
        response = await self.get_list(kind=kind)
        return str(response.json()["items"][0]["id"])

    async def post(self, body: dict[str, Any]) -> httpx.Response:
        return await self.http.post(
            AREAS, params={"region_id": self.region}, headers={CSRF_HEADER: self.csrf}, json=body
        )

    async def upload(
        self, document: Any, *, dry_run: bool = False, name: str = "areas.geojson"
    ) -> httpx.Response:
        content = document if isinstance(document, bytes) else json.dumps(document).encode()
        return await self.http.post(
            f"{AREAS}/import",
            params={"region_id": self.region, "dry_run": str(dry_run).lower()},
            headers={CSRF_HEADER: self.csrf},
            files={"file": (name, content, "application/geo+json")},
        )

    async def patch(self, area_id: str, **body: Any) -> httpx.Response:
        return await self.http.patch(
            f"{AREAS}/{area_id}",
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            json=body,
        )


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        dj = await region_id_by_code(session, "DJ")
        await session.commit()
    assert dj is not None
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj)
    await dispose_engine()


async def _audit() -> list[AuditLogRow]:
    async with get_sessionmaker()() as session:
        statement = select(AuditLogRow).where(AuditLogRow.entity == "service_area")
        return list((await session.scalars(statement.order_by(AuditLogRow.ts))).all())


async def test_the_list_filters_searches_sorts_and_pages(api: Api) -> None:
    # The seed stores both areas within the same moment; on Windows the clock often gives
    # them the same time (D-187). Register the green zone a minute later, so "newest
    # first" has one right answer.
    async with get_sessionmaker()() as session:
        rows = {
            row.kind: row
            for row in await session.scalars(
                select(ServiceAreaRow).where(ServiceAreaRow.region_id == api.region)
            )
        }
        rows["green_zone"].created_at = rows["boundary"].created_at + timedelta(minutes=1)
        await session.commit()
    await api.login("counselor")

    assert await api.kinds() == ["boundary", "green_zone"]
    assert await api.kinds(kind="green_zone") == ["green_zone"]
    assert await api.kinds(kind="restricted") == []
    assert await api.kinds(sort="kind:desc") == ["green_zone", "boundary"]
    assert await api.kinds(sort="created_at:desc") == ["green_zone", "boundary"]
    assert await api.kinds(q="그린존") == ["green_zone"]  # the name in every language
    assert await api.kinds(q="GREEN", q_field="name") == ["green_zone"]
    assert await api.kinds(q="17.6 km2", q_field="description") == ["boundary"]
    assert await api.kinds(q="17.6 km2", q_field="name") == []
    second = (await api.get_list(page="2", page_size="10")).json()
    assert (second["total"], second["items"]) == (2, [])


@pytest.mark.parametrize(
    ("params", "field", "code"),
    [
        ({"kind": "zone"}, "kind", "enum"),
        ({"sort": "name:asc"}, "sort", "invalid_sort"),
        ({"q_field": "geometry"}, "q_field", "enum"),
    ],
)
async def test_bad_list_parameters_are_field_errors(
    api: Api, params: dict[str, str], field: str, code: str
) -> None:
    await api.login("counselor")

    response = await api.get_list(**params)

    assert response.status_code == 422
    assert [(e["field"], e["code"]) for e in response.json()["errors"]] == [(field, code)]


async def test_one_area_is_read_by_id(api: Api) -> None:
    await api.login("operator")
    area_id = await api.area_id("boundary")

    found = await api.http.get(f"{AREAS}/{area_id}", params={"region_id": api.region})
    missing = await api.http.get(f"{AREAS}/no-such-area", params={"region_id": api.region})

    assert found.status_code == 200
    assert found.json()["name"]["en"] == "Daejeon Demo service area"
    assert missing.status_code == 404
    assert missing.json()["type"] == "urn:orrery:problem:not-found"


async def test_show_on_map_is_saved_and_audited_as_a_status_change(api: Api) -> None:
    await api.login("admin")
    area_id = await api.area_id("green_zone")

    hidden = await api.patch(area_id, visible_on_map=False)
    again = await api.patch(area_id, visible_on_map=False)  # no change: no audit entry
    listed = (await api.get_list(kind="green_zone")).json()["items"][0]

    assert hidden.status_code == 200, hidden.text
    assert hidden.json()["visible_on_map"] is False
    assert hidden.json()["geometry"]["type"] == "Polygon"  # untouched
    assert again.status_code == 200
    assert listed["visible_on_map"] is False
    (entry,) = await _audit()
    assert (entry.action, entry.entity_id) == ("status_change", area_id)
    assert (entry.before, entry.after) == ({"visible_on_map": True}, {"visible_on_map": False})


async def test_name_kind_and_description_are_edited(api: Api) -> None:
    await api.login("admin")
    area_id = await api.area_id("green_zone")

    edited = await api.patch(
        area_id,
        name={"ko": "제한 구역", "en": "Closed street"},
        kind="restricted",
        description="  ",
    )

    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["name"] == {"ko": "제한 구역", "en": "Closed street"}
    assert (body["kind"], body["description"]) == ("restricted", None)  # blank = none
    (entry,) = await _audit()
    assert entry.action == "update"
    assert set(entry.after or {}) == {"name", "kind", "description"}


@pytest.mark.parametrize(
    ("body", "field", "code"),
    [
        ({"name": {"en": "Only English"}}, "name.ko", "missing"),  # the region's language
        ({"name": {"ko": "구역", "ja": "区域"}}, "name", "enum"),
        ({"name": {"ko": ""}}, "name.ko", "string_too_short"),
        ({"kind": "lake"}, "kind", "enum"),
        ({"description": "x" * 501}, "description", "string_too_long"),
        ({"geometry": {"type": "Point", "coordinates": [0, 0]}}, "geometry", "union_tag_invalid"),
        ({"geometry": BOW_TIE}, "geometry", "self_intersection"),
    ],
)
async def test_bad_edits_are_field_errors(
    api: Api, body: dict[str, Any], field: str, code: str
) -> None:
    await api.login("admin")
    area_id = await api.area_id("boundary")

    response = await api.patch(area_id, **body)

    assert response.status_code == 422, response.text
    assert [(e["field"], e["code"]) for e in response.json()["errors"]] == [(field, code)]
    assert await _audit() == []


async def test_region_accounts_may_not_edit(api: Api) -> None:
    await api.login("region")
    area_id = await api.area_id("boundary")

    response = await api.patch(area_id, visible_on_map=False)

    assert response.status_code == 403
    assert (await api.get_list(kind="boundary")).json()["items"][0]["visible_on_map"] is True


# ---------------------------------------------------------------- 11.2: draw, import, export


def feature(properties: dict[str, Any], ring: list[list[float]] = SQUARE) -> dict[str, Any]:
    return {
        "type": "Feature",
        "properties": properties,
        "geometry": {"type": "Polygon", "coordinates": [ring]},
    }


async def test_a_drawn_area_is_registered_and_audited(api: Api) -> None:
    await api.login("admin")

    created = await api.post(NEW_AREA)

    assert created.status_code == 201, created.text
    body = created.json()
    assert body["name"] == NEW_AREA["name"] and body["geometry"] == NEW_AREA["geometry"]
    assert await api.kinds() == ["boundary", "green_zone", "restricted"]
    (entry,) = await _audit()
    assert (entry.action, entry.entity_id) == ("create", body["id"])


@pytest.mark.parametrize(
    ("changes", "field", "code"),
    [
        ({"geometry": BOW_TIE}, "geometry", "self_intersection"),
        (
            {"geometry": {"type": "Polygon", "coordinates": [SQUARE[:-1]]}},
            "geometry",
            "ring_not_closed",
        ),
        ({"name": {"en": "No Korean"}}, "name.ko", "missing"),
        ({"geometry": None}, "geometry", "missing"),
    ],
)
async def test_bad_new_areas_are_field_errors(
    api: Api, changes: dict[str, Any], field: str, code: str
) -> None:
    await api.login("admin")
    body = {key: value for key, value in {**NEW_AREA, **changes}.items() if value is not None}

    response = await api.post(body)

    assert response.status_code == 422, response.text
    assert [(e["field"], e["code"]) for e in response.json()["errors"]] == [(field, code)]
    assert await _audit() == []


async def test_a_polygon_is_redrawn(api: Api) -> None:
    await api.login("admin")
    area_id = await api.area_id("green_zone")
    redrawn = {"type": "Polygon", "coordinates": [SQUARE]}

    edited = await api.patch(area_id, geometry=redrawn)

    assert edited.status_code == 200, edited.text
    assert edited.json()["geometry"] == redrawn
    (entry,) = await _audit()
    assert entry.action == "update" and set(entry.after or {}) == {"geometry"}


async def test_the_list_is_exported_as_geojson_and_imports_again_as_updates(api: Api) -> None:
    await api.login("admin")

    exported = await api.http.get(
        f"{AREAS}/export", params={"region_id": api.region, "kind": "green_zone"}
    )

    assert exported.status_code == 200
    assert exported.headers["content-type"] == "application/geo+json"
    disposition = exported.headers["content-disposition"]
    assert 'filename="service_areas_DJ_' in disposition and ".geojson" in disposition
    document = exported.json()
    assert document["type"] == "FeatureCollection"
    (green,) = document["features"]
    assert green["properties"]["kind"] == "green_zone"
    assert green["properties"]["name"]["ko"] == "그린존"
    green["properties"]["description"] = "Edited in a file"

    imported = await api.upload(document)

    assert imported.status_code == 200, imported.text
    result = imported.json()
    assert (result["created"], result["updated"]) == (0, 1)
    assert result["items"][0]["area_id"] == green["properties"]["id"]
    listed = (await api.get_list(kind="green_zone")).json()["items"][0]
    assert listed["description"] == "Edited in a file"
    (entry,) = await _audit()
    assert entry.action == "update" and set(entry.after or {}) == {"description"}


async def test_a_dry_run_only_answers_the_plan(api: Api) -> None:
    await api.login("admin")
    document = {
        "type": "FeatureCollection",
        "features": [
            feature({"name": "평생학습 구역"}),  # plain text: the region's language
            feature({"id": "from-another-system", "kind": "green_zone"}),  # unknown id: new
        ],
    }

    planned = await api.upload(document, dry_run=True, name="district plan.geojson")

    assert planned.status_code == 200, planned.text
    result = planned.json()
    assert (result["file_name"], result["created"], result["updated"]) == (
        "district plan.geojson",
        2,
        0,
    )
    first, second = result["items"]
    assert first["area"]["name"] == {"ko": "평생학습 구역"}
    assert (first["area"]["kind"], first["area"]["visible_on_map"]) == ("other", True)
    assert second["area"]["name"] == {"ko": "district plan 2"}  # the default name
    assert (second["action"], second["area_id"]) == ("create", None)
    assert await api.kinds() == ["boundary", "green_zone"]  # nothing stored
    assert await _audit() == []


async def test_an_import_creates_areas(api: Api) -> None:
    await api.login("admin")
    bare_polygon = {"type": "Polygon", "coordinates": [SQUARE]}

    imported = await api.upload(bare_polygon, name="zone.json")

    assert imported.status_code == 200, imported.text
    assert (imported.json()["created"], imported.json()["updated"]) == (1, 0)
    assert await api.kinds() == ["boundary", "green_zone", "other"]
    assert [entry.action for entry in await _audit()] == ["create"]


@pytest.mark.parametrize(
    ("content", "field", "code"),
    [
        (b"not json", "file", "geojson_invalid"),
        ({"type": "Point", "coordinates": [0, 0]}, "file", "geojson_invalid"),
        ({"type": "FeatureCollection", "features": []}, "file", "no_areas"),
        (
            {"type": "FeatureCollection", "features": [feature({})] * 101},
            "file",
            "too_many_features",
        ),
        (
            {"type": "FeatureCollection", "features": [feature({}), feature({}, SQUARE[:-1])]},
            "features.1.geometry",
            "ring_not_closed",
        ),
        (feature({"kind": "lake"}), "features.0.kind", "enum"),
        (feature({"name": {"en": "No Korean"}}), "features.0.name.ko", "missing"),
    ],
)
async def test_a_bad_file_changes_nothing(api: Api, content: Any, field: str, code: str) -> None:
    await api.login("admin")

    response = await api.upload(content)

    assert response.status_code == 422, response.text
    assert [(e["field"], e["code"]) for e in response.json()["errors"]] == [(field, code)]
    assert await api.kinds() == ["boundary", "green_zone"]
    assert await _audit() == []
