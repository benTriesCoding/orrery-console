"""Administration > Scheduled changes over HTTP (Phase 11.5, FR-ADM-01).

The list with its tabs, filter, search and sort; one change with what it holds; service-area
files as changes, applied at their time; deleting while scheduled (one, or the checked ones);
and what operator accounts and region officials see. Schedules as changes are in
test_schedule_upload_api.py; permissions per role in test_access_matrix.py.
"""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update

from app.admin.apply import apply_due_changes
from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.core.schedule_files import TemplateRow, build_template
from app.main import create_app
from app.providers.factory import get_provider
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.schemas.enums import ScheduleBlockKind
from app.seed import seed_accounts
from app.store.models import AuditLogRow, ScheduledChangeRow
from tests.factories import api_login

CHANGES = f"{API_V1_PREFIX}/scheduled-changes"
SQUARE = [[127.35, 36.37], [127.36, 36.37], [127.36, 36.38], [127.35, 36.38], [127.35, 36.37]]
AREA_FILE = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"name": {"ko": "학교 앞", "en": "School gate"}, "kind": "restricted"},
            "geometry": {"type": "Polygon", "coordinates": [SQUARE]},
        }
    ],
}
SCHEDULE_FILE = build_template(
    "en", ["DJ01"], [TemplateRow("DJ01", 0, "07:00", "19:00", ScheduleBlockKind.IN_SERVICE)]
)


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    hanbit: str
    csrf: str = ""

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, f"demo.{role}", password)

    async def register(
        self, change_type: str, *, hours: float = 2, reason: str = "Planned", **form: str
    ) -> dict[str, Any]:
        if change_type == "schedule":
            files = {"file": ("week.xlsx", SCHEDULE_FILE)}
            form = {"operator_id": self.hanbit, **form}
        else:
            files = {"file": ("zones.geojson", json.dumps(AREA_FILE).encode())}
        response = await self.http.post(
            CHANGES,
            params={"region_id": self.region},
            headers={CSRF_HEADER: self.csrf},
            data={
                "change_type": change_type,
                "apply_at": (datetime.now(UTC) + timedelta(hours=hours)).isoformat(),
                "reason": reason,
                **form,
            },
            files=files,
        )
        assert response.status_code == 201, response.text
        return dict(response.json())

    async def get_list(self, **params: str) -> httpx.Response:
        return await self.http.get(CHANGES, params={"region_id": self.region, **params})

    async def ids(self, **params: str) -> list[str]:
        response = await self.get_list(**params)
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()["items"]]


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        hanbit = await operator_id_by_seed_key(session, dj, "hanbit-transit")
        assert hanbit is not None
        await session.commit()
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj, hanbit)
    await dispose_engine()


async def _make_due(change_id: str) -> None:
    async with get_sessionmaker()() as session:
        await session.execute(
            update(ScheduledChangeRow)
            .where(ScheduledChangeRow.id == change_id)
            .values(apply_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await session.commit()


async def test_the_list_has_tabs_a_type_filter_search_and_order(api: Api) -> None:
    await api.login("admin")
    later = await api.register("schedule", hours=48, reason="Winter timetable")
    sooner = await api.register("service_areas", hours=3, reason="School zone")
    done = await api.register("service_areas", hours=5, reason="Old zone")
    await _make_due(done["id"])
    await apply_due_changes(get_sessionmaker(), get_provider(), datetime.now(UTC))

    assert await api.ids(stage="scheduled") == [sooner["id"], later["id"]]  # next first
    assert await api.ids(stage="applied") == [done["id"]]
    assert await api.ids(change_type="schedule") == [later["id"]]
    assert await api.ids(q="school") == [sooner["id"]]
    assert await api.ids(q="week", q_field="file_name") == [later["id"]]
    assert (
        await api.ids(stage="scheduled", sort="created_at:desc")
        == [sooner["id"], later["id"]]  # newest registration first
    )
    bad = await api.get_list(stage="later")
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "stage"


async def test_one_change_comes_with_what_it_holds(api: Api) -> None:
    await api.login("admin")
    schedule = await api.register("schedule")
    areas = await api.register("service_areas")

    one = await api.http.get(f"{CHANGES}/{schedule['id']}", params={"region_id": api.region})
    other = await api.http.get(f"{CHANGES}/{areas['id']}", params={"region_id": api.region})

    assert one.status_code == 200
    assert one.json()["schedule"]["blocks"][0]["vehicle_name"] == "DJ01"
    assert one.json()["areas"] is None
    assert other.json()["areas"][0]["action"] == "create"
    assert other.json()["summary"]["areas_created"] == 1


async def test_a_service_area_file_applies_at_its_time(api: Api) -> None:
    await api.login("admin")
    change = await api.register("service_areas")
    await _make_due(change["id"])

    await apply_due_changes(get_sessionmaker(), get_provider(), datetime.now(UTC))

    areas = await api.http.get(
        f"{API_V1_PREFIX}/service-areas", params={"region_id": api.region, "kind": "restricted"}
    )
    assert [area["name"]["en"] for area in areas.json()["items"]] == ["School gate"]
    applied = (await api.get_list(stage="applied")).json()["items"][0]
    assert (applied["status"], applied["applied_at"] is not None) == ("applied", True)


async def test_scheduled_changes_are_deleted_and_history_stays(api: Api) -> None:
    await api.login("admin")
    first = await api.register("service_areas")
    second = await api.register("service_areas")
    third = await api.register("service_areas")
    done = await api.register("service_areas")
    await _make_due(done["id"])
    await apply_due_changes(get_sessionmaker(), get_provider(), datetime.now(UTC))
    params = {"region_id": api.region}
    headers = {CSRF_HEADER: api.csrf}

    deleted = await api.http.delete(f"{CHANGES}/{first['id']}", params=params, headers=headers)
    kept = await api.http.delete(f"{CHANGES}/{done['id']}", params=params, headers=headers)
    mixed = await api.http.post(
        f"{CHANGES}/bulk",
        params=params,
        headers=headers,
        json={"action": "delete", "ids": [second["id"], done["id"]]},
    )
    both = await api.http.post(
        f"{CHANGES}/bulk",
        params=params,
        headers=headers,
        json={"action": "delete", "ids": [second["id"], third["id"], second["id"]]},
    )

    assert deleted.status_code == 204
    assert kept.status_code == 409
    assert kept.json()["type"] == "urn:orrery:problem:change-applied"
    assert mixed.status_code == 409  # all or nothing: the second one is still there
    assert both.status_code == 200 and both.json() == {"deleted": 2}
    assert await api.ids() == [done["id"]]
    async with get_sessionmaker()() as session:
        actions = (
            await session.scalars(
                select(AuditLogRow.action).where(AuditLogRow.entity == "scheduled_change")
            )
        ).all()
    assert actions.count("delete") == 3


async def test_operator_accounts_see_their_schedules_and_network_changes(api: Api) -> None:
    await api.login("admin")
    own_schedule = await api.register("schedule")
    areas = await api.register("service_areas")
    async with get_sessionmaker()() as session:
        foreign = ScheduledChangeRow(
            region_id=api.region,
            operator_id="another-operator",
            change_type="schedule",
            file_name="other.xlsx",
            apply_at=datetime.now(UTC) + timedelta(hours=1),
            reason="Not yours",
            payload={},
        )
        session.add(foreign)
        await session.commit()
        foreign_id = foreign.id

    await api.login("operator")

    assert set(await api.ids()) == {own_schedule["id"], areas["id"]}
    hidden = await api.http.get(f"{CHANGES}/{foreign_id}", params={"region_id": api.region})
    assert hidden.status_code == 404
