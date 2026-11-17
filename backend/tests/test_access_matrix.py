"""Every endpoint x role x scope returns the expected allow / 401 / 403 / 404 (requirements 13.1).

Uses the real demo accounts (one per role) on the seeded demo region, plus test-only
data created here, never in seed/: a second region "T2" and a second operator in
the demo region.

Covered: /auth/* incl. /auth/me/favorites and /auth/me/password, /regions, /meta/config,
/health, /stats/kpis (+ /export from Phase 6, /stats/charts from 9.3), /live/snapshot,
/stops (+ /export from Phase 6), /service-areas, /operators (list from Phase 5, the rest
from Phase 6), /vehicles, /drivers, /trips (+ /replay from Phase 6), /schedules (+ /current,
Phase 6), /operating-rules (Phase 8.1), /passengers (Phase 8.2, with the pii.reveal
endpoint), /calls (Phase 8.3), /inquiries (Phase 8.4), /accounts (Phase 9.1, which
replaced the guard probe that pinned its permission since Phase 2, D-041, with the
permission editor from 9.2), /content/notices (Phase 10.1), /content/banners and
/content/spot-bubbles (Phase 10.2), /content/popups and /content/faq (Phase 10.3),
/app-versions (Phase 10.4), the content bulk actions (Phase 10.5), /service-areas/{id}
(Phase 11.1) with its import and export (11.2), /stops/{id} (11.3), and the
schedule template, check and /scheduled-changes (11.4, 11.5), and /suspensions with
/suspensions/in-effect (11.6); the live WebSocket is
covered in test_live.py.

The checkpoint "an operator account cannot read or change another operator's vehicles"
(requirements 13.2) is test_operator_cannot_read_or_change_another_operators_vehicles; the same
holds for the operators themselves (test_operator_cannot_read_or_change_another_operator).
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CSRF_HEADER
from app.core.config import get_settings
from app.core.db import dispose_engine, new_id
from app.main import create_app
from app.providers.mock.models import DriverRow, OperatorRow, PassengerRow, RegionRow, VehicleRow
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.seed import seed_accounts
from tests.factories import api_login

ROLES = ("admin", "region", "operator", "counselor")

# ---------------------------------------------------------------- fixtures


@dataclass(frozen=True)
class World:
    client: httpx.AsyncClient
    dj: str  # the demo region
    lv: str  # the second demo region (Lumen Valley), only the admin's
    t2: str  # a second region nobody but the admin may use
    own_operator: str  # Hanbit Transit, the demo operator account's company
    other_operator: str  # a second operator in the demo region
    own_vehicle: str  # DJ01, Hanbit's
    other_vehicle: str  # DJ06, moved to the second operator
    own_driver: str  # DJ01's driver (Hanbit's)
    other_driver: str  # a driver of the second operator
    passenger: str  # the rider DJ000001


async def _add_region_t2(db: AsyncSession) -> str:
    now = datetime.now(UTC)
    region = RegionRow(
        id=new_id(),
        code="T2",
        name={"en": "Test Region Two"},
        country_code="KR",
        timezone="Asia/Seoul",
        default_locale="en",
        currency="KRW",
        distance_unit="km",
        phone_country_code="+82",
        minor_age_threshold=19,
        map_center={"lat": 36.0, "lng": 127.0},
        map_zoom=12,
        created_at=now,
        updated_at=now,
    )
    db.add(region)
    await db.flush()
    return region.id


async def _add_second_operator(db: AsyncSession, region_id: str) -> str:
    operator = OperatorRow(
        id=new_id(),
        region_id=region_id,
        name="Test Operator Two",
        address="2 Test-ro (fictional)",
        phone="042-000-0002",
        business_reg_no="000-00-00002",
        external_ref="test:operator-two",
    )
    db.add(operator)
    await db.flush()
    return operator.id


@pytest.fixture
async def world(seeded_database: str, db: AsyncSession) -> AsyncIterator[World]:
    assert await seed_accounts(db, get_settings()) is not None
    dj = await region_id_by_code(db, "DJ")
    lv = await region_id_by_code(db, "LV")
    assert dj is not None and lv is not None
    own = await operator_id_by_seed_key(db, dj, "hanbit-transit")
    assert own is not None
    t2 = await _add_region_t2(db)
    other = await _add_second_operator(db, dj)
    await db.execute(
        update(VehicleRow).where(VehicleRow.display_name == "DJ06").values(operator_id=other)
    )
    own_vehicle = await db.scalar(select(VehicleRow.id).where(VehicleRow.display_name == "DJ01"))
    other_vehicle = await db.scalar(select(VehicleRow.id).where(VehicleRow.display_name == "DJ06"))
    assert own_vehicle is not None and other_vehicle is not None
    own_driver = await db.scalar(
        select(DriverRow.id).where(DriverRow.default_vehicle_id == own_vehicle)
    )
    other_driver = DriverRow(
        id=new_id(),
        region_id=dj,
        operator_id=other,
        name="Test Driver Two",
        phone="010-0000-0902",
        default_vehicle_id=other_vehicle,
    )
    db.add(other_driver)
    assert own_driver is not None
    passenger = await db.scalar(select(PassengerRow.id).where(PassengerRow.public_id == "DJ000001"))
    assert passenger is not None
    await db.commit()

    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield World(
                client=http,
                dj=dj,
                lv=lv,
                t2=t2,
                own_operator=own,
                other_operator=other,
                own_vehicle=own_vehicle,
                other_vehicle=other_vehicle,
                own_driver=own_driver,
                other_driver=other_driver.id,
                passenger=passenger,
            )
    await dispose_engine()


async def _login_as(world: World, role: str) -> str:
    password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
    return await api_login(world.client, f"demo.{role}", password)


# ---------------------------------------------------------------- the matrix

# (method, path, {role: expected status}); {region} is the demo region, {vehicle} DJ01,
# {operator} Hanbit Transit (the operator account's own operator), {driver} DJ01's driver,
# {passenger} the rider DJ000001.
# Writes send an empty JSON body: allowed roles get past the guard to 422 (or 200 for a
# PATCH that changes nothing), the others stop at 403.
# Passengers and Customer center have the same roles (requirements 8.1): admin and counselor write.
PASSENGER_VIEW = {"admin": 200, "region": 200, "operator": 403, "counselor": 200}
STAFF_WRITE = {"admin": 422, "region": 403, "operator": 403, "counselor": 422}
ADMIN_ONLY = {"admin": 200, "region": 403, "operator": 403, "counselor": 403}
ADMIN_ONLY_404 = {"admin": 404, "region": 403, "operator": 403, "counselor": 403}
ADMIN_ONLY_422 = {"admin": 422, "region": 403, "operator": 403, "counselor": 403}
# App content (requirements 8.1): admin V E, region V, operator and counselor no access.
CONTENT_VIEW = {"admin": 200, "region": 200, "operator": 403, "counselor": 403}
CONTENT_VIEW_404 = {"admin": 404, "region": 404, "operator": 403, "counselor": 403}
# Administration (requirements 8.1): admin V E, region V, operator V, counselor no access.
ADMIN_VIEW = {"admin": 200, "region": 200, "operator": 200, "counselor": 403}
ADMIN_VIEW_404 = {"admin": 404, "region": 404, "operator": 404, "counselor": 403}
MATRIX: list[tuple[str, str, dict[str, int]]] = [
    # real endpoints: any logged-in role
    ("GET", "/api/v1/auth/me", dict.fromkeys(ROLES, 200)),
    ("GET", "/api/v1/regions", dict.fromkeys(ROLES, 200)),
    ("PATCH", "/api/v1/auth/me/preferences", dict.fromkeys(ROLES, 200)),
    # sidebar favorites (Phase 6.5): every role; PUT without a body is a validation error
    ("GET", "/api/v1/auth/me/favorites", dict.fromkeys(ROLES, 200)),
    ("PUT", "/api/v1/auth/me/favorites", dict.fromkeys(ROLES, 422)),
    ("GET", "/api/v1/stats/kpis?region_id={region}", dict.fromkeys(ROLES, 200)),  # D-042
    (
        "GET",
        "/api/v1/stats/charts?region_id={region}",
        {"admin": 200, "region": 200, "operator": 200, "counselor": 403},
    ),
    (
        "GET",
        "/api/v1/stats/kpis/export?region_id={region}",
        {"admin": 200, "region": 200, "operator": 403, "counselor": 403},
    ),
    ("GET", "/api/v1/live/snapshot?region_id={region}", dict.fromkeys(ROLES, 200)),
    ("GET", "/api/v1/stops?region_id={region}", dict.fromkeys(ROLES, 200)),
    # stops export (Phase 6.6): administrators only (map.export, requirements 8.1)
    (
        "GET",
        "/api/v1/stops/export?region_id={region}",
        {"admin": 200, "region": 403, "operator": 403, "counselor": 403},
    ),
    # schedule upload (Phase 11.4): the template for everyone who sees schedules, checking a
    # file and registering a scheduled change for administrators
    (
        "GET",
        "/api/v1/schedules/template?region_id={region}&operator_id={operator}",
        dict.fromkeys(ROLES, 200),
    ),
    (
        "POST",
        "/api/v1/schedules/check?region_id={region}&operator_id={operator}",
        ADMIN_ONLY_422,
    ),
    ("POST", "/api/v1/scheduled-changes?region_id={region}", ADMIN_ONLY_422),
    # scheduled changes (Phase 11.5): Administration V for admin, region and operator
    # (requirements 8.1)
    ("GET", "/api/v1/scheduled-changes?region_id={region}", ADMIN_VIEW),
    ("GET", "/api/v1/scheduled-changes/some-id?region_id={region}", ADMIN_VIEW_404),
    ("DELETE", "/api/v1/scheduled-changes/some-id?region_id={region}", ADMIN_ONLY_404),
    ("POST", "/api/v1/scheduled-changes/bulk?region_id={region}", ADMIN_ONLY_422),
    # service suspensions (Phase 11.6): Administration as above; what is in effect now for
    # everyone who sees the dashboard (FR-ADM-03)
    ("GET", "/api/v1/suspensions?region_id={region}", ADMIN_VIEW),
    ("GET", "/api/v1/suspensions/some-id?region_id={region}", ADMIN_VIEW_404),
    ("POST", "/api/v1/suspensions?region_id={region}", ADMIN_ONLY_422),
    ("PATCH", "/api/v1/suspensions/some-id?region_id={region}", ADMIN_ONLY_404),
    ("GET", "/api/v1/suspensions/in-effect?region_id={region}", dict.fromkeys(ROLES, 200)),
    # stops (Phase 11.3): everyone reads, administrators place, move and edit them
    ("GET", "/api/v1/stops/some-id?region_id={region}", dict.fromkeys(ROLES, 404)),
    ("POST", "/api/v1/stops?region_id={region}", ADMIN_ONLY_422),
    ("PATCH", "/api/v1/stops/some-id?region_id={region}", ADMIN_ONLY_404),
    ("GET", "/api/v1/service-areas?region_id={region}", dict.fromkeys(ROLES, 200)),
    # service areas (Phase 11.1, 11.2): everyone reads, administrators change, import and
    # export (map, requirements 8.1)
    ("GET", "/api/v1/service-areas/some-id?region_id={region}", dict.fromkeys(ROLES, 404)),
    ("PATCH", "/api/v1/service-areas/some-id?region_id={region}", ADMIN_ONLY_404),
    ("POST", "/api/v1/service-areas?region_id={region}", ADMIN_ONLY_422),
    ("POST", "/api/v1/service-areas/import?region_id={region}", ADMIN_ONLY_422),
    ("GET", "/api/v1/service-areas/export?region_id={region}", ADMIN_ONLY),
    # operators (Phase 6.1)
    ("GET", "/api/v1/operators?region_id={region}", dict.fromkeys(ROLES, 200)),
    (
        "GET",
        "/api/v1/operators/export?region_id={region}",
        {"admin": 200, "region": 200, "operator": 200, "counselor": 403},
    ),
    ("GET", "/api/v1/operators/{operator}?region_id={region}", dict.fromkeys(ROLES, 200)),
    (
        "POST",
        "/api/v1/operators?region_id={region}",
        {"admin": 422, "region": 403, "operator": 403, "counselor": 403},
    ),
    (
        "PATCH",
        "/api/v1/operators/{operator}?region_id={region}",
        {"admin": 200, "region": 403, "operator": 200, "counselor": 403},
    ),
    (
        "PUT",
        "/api/v1/operators/{operator}/license?region_id={region}",
        {"admin": 422, "region": 403, "operator": 422, "counselor": 403},
    ),
    # no licence file uploaded yet: everyone who may look gets 404
    ("GET", "/api/v1/operators/{operator}/license?region_id={region}", dict.fromkeys(ROLES, 404)),
    # drivers (Phase 6.2)
    ("GET", "/api/v1/drivers?region_id={region}", dict.fromkeys(ROLES, 200)),
    (
        "GET",
        "/api/v1/drivers/export?region_id={region}",
        {"admin": 200, "region": 200, "operator": 200, "counselor": 403},
    ),
    ("GET", "/api/v1/drivers/{driver}?region_id={region}", dict.fromkeys(ROLES, 200)),
    (
        "POST",
        "/api/v1/drivers?region_id={region}",
        {"admin": 422, "region": 403, "operator": 422, "counselor": 403},
    ),
    (
        "PATCH",
        "/api/v1/drivers/{driver}?region_id={region}",
        {"admin": 200, "region": 403, "operator": 200, "counselor": 403},
    ),
    # vehicles (Phase 5.3)
    ("GET", "/api/v1/vehicles?region_id={region}", dict.fromkeys(ROLES, 200)),
    ("GET", "/api/v1/vehicles/{vehicle}?region_id={region}", dict.fromkeys(ROLES, 200)),
    (
        "POST",
        "/api/v1/vehicles?region_id={region}",
        {"admin": 422, "region": 403, "operator": 422, "counselor": 403},
    ),
    (
        "PATCH",
        "/api/v1/vehicles/{vehicle}?region_id={region}",
        {"admin": 200, "region": 403, "operator": 200, "counselor": 403},
    ),
    (
        "POST",
        "/api/v1/vehicles/{vehicle}/status?region_id={region}",
        {"admin": 422, "region": 403, "operator": 422, "counselor": 403},
    ),
    (
        "GET",
        "/api/v1/vehicles/export?region_id={region}",
        {"admin": 200, "region": 200, "operator": 200, "counselor": 403},
    ),
    # trip history (Phase 5.4)
    ("GET", "/api/v1/trips?region_id={region}", dict.fromkeys(ROLES, 200)),
    (
        "GET",
        "/api/v1/trips/export?region_id={region}",
        {"admin": 200, "region": 200, "operator": 200, "counselor": 403},
    ),
    # trip replay (Phase 6.4)
    (
        "GET",
        "/api/v1/trips/replay?region_id={region}&vehicle_id={vehicle}&date=2026-10-05"
        "&start_time=09:00",
        dict.fromkeys(ROLES, 200),
    ),
    # schedules (Phase 6.6): every role may look (operations.view)
    (
        "GET",
        "/api/v1/schedules?region_id={region}&operator_id={operator}",
        dict.fromkeys(ROLES, 200),
    ),
    (
        "GET",
        "/api/v1/schedules/current?region_id={region}&operator_id={operator}",
        dict.fromkeys(ROLES, 200),
    ),
    # operating rules (Phase 8.1): every role may look; only administrators change them
    # (operations.edit, Q-5 default). PUT without a body is a validation error.
    ("GET", "/api/v1/operating-rules?region_id={region}", dict.fromkeys(ROLES, 200)),
    (
        "PUT",
        "/api/v1/operating-rules/{operator}?region_id={region}",
        {"admin": 422, "region": 403, "operator": 403, "counselor": 403},
    ),
    # passengers (Phase 8.2): no access for operator accounts; export for administrators;
    # the full contact only with pii.reveal (administrators by default, D-032)
    ("GET", "/api/v1/passengers?region_id={region}", PASSENGER_VIEW),
    (
        "GET",
        "/api/v1/passengers/export?region_id={region}",
        {"admin": 200, "region": 403, "operator": 403, "counselor": 403},
    ),
    ("GET", "/api/v1/passengers/{passenger}?region_id={region}", PASSENGER_VIEW),
    ("GET", "/api/v1/passengers/{passenger}/calls?region_id={region}", PASSENGER_VIEW),
    (
        "POST",
        "/api/v1/passengers/{passenger}/reveal?region_id={region}",
        {"admin": 200, "region": 403, "operator": 403, "counselor": 403},
    ),
    # registering a rider who calls in (Phase 8.3): passengers.create; empty body: 422
    ("POST", "/api/v1/passengers?region_id={region}", STAFF_WRITE),
    # calls (Phase 8.3): customer_center (requirements 8.1: admin V E X, region V, counselor V E)
    ("GET", "/api/v1/calls?region_id={region}", PASSENGER_VIEW),
    (
        "GET",
        "/api/v1/calls/export?region_id={region}",
        {"admin": 200, "region": 403, "operator": 403, "counselor": 403},
    ),
    ("POST", "/api/v1/calls/estimate?region_id={region}", STAFF_WRITE),
    ("POST", "/api/v1/calls?region_id={region}", STAFF_WRITE),
    ("POST", "/api/v1/calls/some-call/cancel?region_id={region}", STAFF_WRITE),
    # inquiries (Phase 8.4): customer_center; an unknown inquiry is 404 for those who may look
    ("GET", "/api/v1/inquiries?region_id={region}", PASSENGER_VIEW),
    (
        "GET",
        "/api/v1/inquiries/export?region_id={region}",
        {"admin": 200, "region": 403, "operator": 403, "counselor": 403},
    ),
    (
        "GET",
        "/api/v1/inquiries/some-inquiry?region_id={region}",
        {"admin": 404, "region": 404, "operator": 403, "counselor": 404},
    ),
    ("PUT", "/api/v1/inquiries/some-inquiry/answer?region_id={region}", STAFF_WRITE),
    ("GET", "/api/v1/passengers/{passenger}/inquiries?region_id={region}", PASSENGER_VIEW),
    # accounts (Phase 9.1): administrators only (requirements 8.1 "Accounts V E")
    ("GET", "/api/v1/accounts", ADMIN_ONLY),
    ("GET", "/api/v1/accounts/some-account", ADMIN_ONLY_404),
    ("POST", "/api/v1/accounts", ADMIN_ONLY_422),
    ("PATCH", "/api/v1/accounts/some-account", ADMIN_ONLY_404),
    ("POST", "/api/v1/accounts/some-account/deactivate", ADMIN_ONLY_404),
    ("POST", "/api/v1/accounts/some-account/activate", ADMIN_ONLY_404),
    ("POST", "/api/v1/accounts/some-account/reset-password", ADMIN_ONLY_422),
    # permission editor (Phase 9.2): accounts.view / accounts.edit
    ("GET", "/api/v1/accounts/some-account/permissions", ADMIN_ONLY_404),
    ("PUT", "/api/v1/accounts/some-account/permissions", ADMIN_ONLY_422),
    # changing your own password: every role (an empty body is a validation error)
    ("POST", "/api/v1/auth/me/password", dict.fromkeys(ROLES, 422)),
    # notices (Phase 10.1): app_content; an unknown notice is 404 for those who may look
    ("GET", "/api/v1/content/notices?region_id={region}", CONTENT_VIEW),
    ("GET", "/api/v1/content/notices/some-notice?region_id={region}", CONTENT_VIEW_404),
    ("POST", "/api/v1/content/notices?region_id={region}", ADMIN_ONLY_422),
    ("PATCH", "/api/v1/content/notices/some-notice?region_id={region}", ADMIN_ONLY_404),
    ("DELETE", "/api/v1/content/notices/some-notice?region_id={region}", ADMIN_ONLY_404),
    # home content (Phase 10.2): the same, plus images, order and Publish (app_content.edit;
    # publishing nothing is allowed, so administrators get 200)
    ("GET", "/api/v1/content/banners?region_id={region}", CONTENT_VIEW),
    ("GET", "/api/v1/content/spot-bubbles?region_id={region}", CONTENT_VIEW),
    ("GET", "/api/v1/content/banners/publication?region_id={region}", CONTENT_VIEW),
    ("POST", "/api/v1/content/spot-bubbles/publish?region_id={region}", ADMIN_ONLY),
    ("GET", "/api/v1/content/banners/some-id?region_id={region}", CONTENT_VIEW_404),
    ("GET", "/api/v1/content/banners/some-id/image?region_id={region}", CONTENT_VIEW_404),
    ("POST", "/api/v1/content/banners?region_id={region}", ADMIN_ONLY_422),
    ("POST", "/api/v1/content/spot-bubbles?region_id={region}", ADMIN_ONLY_422),
    ("PATCH", "/api/v1/content/banners/some-id?region_id={region}", ADMIN_ONLY_404),
    ("PUT", "/api/v1/content/banners/some-id/image?region_id={region}", ADMIN_ONLY_422),
    ("DELETE", "/api/v1/content/banners/some-id/image?region_id={region}", ADMIN_ONLY_404),
    ("POST", "/api/v1/content/banners/some-id/move?region_id={region}", ADMIN_ONLY_422),
    ("DELETE", "/api/v1/content/spot-bubbles/some-id?region_id={region}", ADMIN_ONLY_404),
    # popups and FAQ (Phase 10.3)
    ("GET", "/api/v1/content/popups?region_id={region}", CONTENT_VIEW),
    ("GET", "/api/v1/content/popups/publication?region_id={region}", CONTENT_VIEW),
    ("POST", "/api/v1/content/popups?region_id={region}", ADMIN_ONLY_422),
    ("PATCH", "/api/v1/content/popups/some-id?region_id={region}", ADMIN_ONLY_404),
    ("PUT", "/api/v1/content/popups/some-id/image?region_id={region}", ADMIN_ONLY_422),
    ("POST", "/api/v1/content/popups/publish?region_id={region}", ADMIN_ONLY),
    ("GET", "/api/v1/content/faq?region_id={region}", CONTENT_VIEW),
    ("GET", "/api/v1/content/faq/categories?region_id={region}", CONTENT_VIEW),
    ("GET", "/api/v1/content/faq/some-id?region_id={region}", CONTENT_VIEW_404),
    ("POST", "/api/v1/content/faq?region_id={region}", ADMIN_ONLY_422),
    ("PATCH", "/api/v1/content/faq/some-id?region_id={region}", ADMIN_ONLY_404),
    ("DELETE", "/api/v1/content/faq/some-id?region_id={region}", ADMIN_ONLY_404),
    # bulk actions (Phase 10.5): app_content.edit (ON/OFF) or .delete; checked items only
    ("POST", "/api/v1/content/notices/bulk?region_id={region}", ADMIN_ONLY_422),
    ("POST", "/api/v1/content/banners/bulk?region_id={region}", ADMIN_ONLY_422),
    ("POST", "/api/v1/content/spot-bubbles/bulk?region_id={region}", ADMIN_ONLY_422),
    ("POST", "/api/v1/content/popups/bulk?region_id={region}", ADMIN_ONLY_422),
    # app versions (Phase 10.4): app_content; registered, never edited
    ("GET", "/api/v1/app-versions?region_id={region}", CONTENT_VIEW),
    ("GET", "/api/v1/app-versions/current?region_id={region}", CONTENT_VIEW),
    ("GET", "/api/v1/app-versions/some-id?region_id={region}", CONTENT_VIEW_404),
    ("POST", "/api/v1/app-versions?region_id={region}", ADMIN_ONLY_422),
]


@pytest.mark.parametrize("role", ROLES)
async def test_every_endpoint_allows_or_forbids_each_role(world: World, role: str) -> None:
    csrf = await _login_as(world, role)

    results = {}
    for method, path, expected in MATRIX:
        response = await world.client.request(
            method,
            path.format(
                region=world.dj,
                vehicle=world.own_vehicle,
                operator=world.own_operator,
                driver=world.own_driver,
                passenger=world.passenger,
            ),
            headers={CSRF_HEADER: csrf},
            json={} if method in ("POST", "PATCH") else None,
        )
        results[f"{method} {path}"] = (response.status_code, expected[role])
        if response.status_code == 403:
            assert response.json()["type"] == "urn:orrery:problem:forbidden", path

    wrong = {name: got for name, got in results.items() if got[0] != got[1]}
    assert not wrong, f"{role}: (got, expected) {wrong}"


SCOPED_READS = [
    "/api/v1/vehicles",
    "/api/v1/trips",
    "/api/v1/trips/export",
    "/api/v1/vehicles/export",
    "/api/v1/operators",
    "/api/v1/operators/export",
    "/api/v1/drivers",
    "/api/v1/drivers/export",
    "/api/v1/stats/kpis",
    "/api/v1/stats/kpis/export",
    "/api/v1/stats/charts",
    "/api/v1/live/snapshot",
    "/api/v1/stops",
    "/api/v1/stops/export",
    "/api/v1/service-areas",
    "/api/v1/service-areas/export",
    "/api/v1/operating-rules",
    "/api/v1/passengers",
    "/api/v1/passengers/export",
    "/api/v1/calls",
    "/api/v1/calls/export",
    "/api/v1/inquiries",
    "/api/v1/inquiries/export",
    "/api/v1/content/notices",
    "/api/v1/content/banners",
    "/api/v1/content/spot-bubbles",
    "/api/v1/content/banners/publication",
    "/api/v1/content/popups",
    "/api/v1/content/faq",
    "/api/v1/content/faq/categories",
    "/api/v1/app-versions",
    "/api/v1/app-versions/current",
    "/api/v1/scheduled-changes",
    "/api/v1/suspensions",
    "/api/v1/suspensions/in-effect",
]


@pytest.mark.parametrize("role", ROLES)
async def test_a_region_outside_your_scope_looks_missing(world: World, role: str) -> None:
    await _login_as(world, role)

    for path in SCOPED_READS:
        response = await world.client.get(path, params={"region_id": world.t2})
        if response.status_code == 403:
            continue  # this role lacks the permission anyway (e.g. an export)
        expected = 200 if role == "admin" else 404
        assert response.status_code == expected, (role, path)
    # A region that does not exist at all gives everyone, admins too, the very same 404.
    unknown = await world.client.get(SCOPED_READS[0], params={"region_id": "no-such-region"})
    assert unknown.status_code == 404


@pytest.mark.parametrize("role", ROLES)
async def test_regions_list_is_scoped(world: World, role: str) -> None:
    await _login_as(world, role)

    region_ids = {r["id"] for r in (await world.client.get("/api/v1/regions")).json()}

    assert region_ids == ({world.dj, world.lv, world.t2} if role == "admin" else {world.dj})


# ---------------------------------------------------------------- operator isolation


async def test_operator_cannot_read_or_change_another_operators_vehicles(world: World) -> None:
    csrf = await _login_as(world, "operator")
    params = {"region_id": world.dj}
    headers = {CSRF_HEADER: csrf}
    other = f"/api/v1/vehicles/{world.other_vehicle}"

    listed = await world.client.get("/api/v1/vehicles", params=params)
    read_own = await world.client.get(f"/api/v1/vehicles/{world.own_vehicle}", params=params)
    read_missing = await world.client.get("/api/v1/vehicles/no-such-id", params=params)
    attempts = [
        await world.client.get(other, params=params),
        await world.client.patch(other, params=params, headers=headers, json={"capacity": 5}),
        await world.client.post(
            f"{other}/status", params=params, headers=headers, json={"status": "inactive"}
        ),
        await world.client.get(
            "/api/v1/trips/replay",
            params={
                **params,
                "vehicle_id": world.other_vehicle,
                "date": "2026-10-05",
                "start_time": "09:00",
            },
        ),
    ]
    operators = await world.client.get("/api/v1/operators", params=params)

    assert listed.status_code == 200
    assert world.other_vehicle not in {item["id"] for item in listed.json()["items"]}
    assert read_own.status_code == 200 and read_own.json()["display_name"] == "DJ01"
    assert [item["id"] for item in operators.json()["items"]] == [world.own_operator]
    missing = read_missing.json()
    missing.pop("request_id")
    for response in attempts:
        assert response.status_code == 404
        # Indistinguishable from a vehicle that does not exist (D-024).
        body = response.json()
        body.pop("request_id")
        assert body == missing
    unchanged = await world.client.get(other, params=params)
    assert unchanged.status_code == 404  # still hidden, and (below) unchanged
    await _login_as(world, "admin")
    seen_by_admin = await world.client.get(other, params=params)
    assert (seen_by_admin.json()["capacity"], seen_by_admin.json()["status"]) == (9, "active")


async def test_operator_cannot_read_or_change_another_operator(world: World) -> None:
    csrf = await _login_as(world, "operator")
    params = {"region_id": world.dj}
    headers = {CSRF_HEADER: csrf}
    other = f"/api/v1/operators/{world.other_operator}"
    pdf = {"file": ("licence.pdf", b"%PDF-1.4 test", "application/pdf")}

    own = await world.client.get(f"/api/v1/operators/{world.own_operator}", params=params)
    missing = await world.client.get("/api/v1/operators/no-such-id", params=params)
    attempts = [
        await world.client.get(other, params=params),
        await world.client.patch(other, params=params, headers=headers, json={"name": "Taken"}),
        await world.client.put(f"{other}/license", params=params, headers=headers, files=pdf),
        await world.client.get(f"{other}/license", params=params),
        # nor its schedules
        await world.client.get(
            "/api/v1/schedules", params={**params, "operator_id": world.other_operator}
        ),
        await world.client.get(
            "/api/v1/schedules/current", params={**params, "operator_id": world.other_operator}
        ),
    ]

    assert own.status_code == 200
    expected = missing.json()
    expected.pop("request_id")
    for response in attempts:
        assert response.status_code == 404
        body = response.json()
        body.pop("request_id")
        assert body == expected  # indistinguishable from an operator that does not exist
    await _login_as(world, "admin")
    seen_by_admin = await world.client.get(other, params=params)
    assert seen_by_admin.json()["name"] == "Test Operator Two"
    assert seen_by_admin.json()["license_file_url"] is None


async def test_operator_cannot_read_or_change_another_operators_drivers(world: World) -> None:
    csrf = await _login_as(world, "operator")
    params = {"region_id": world.dj}
    headers = {CSRF_HEADER: csrf}
    other = f"/api/v1/drivers/{world.other_driver}"

    listed = await world.client.get("/api/v1/drivers", params=params)
    missing = await world.client.get("/api/v1/drivers/no-such-id", params=params)
    attempts = [
        await world.client.get(other, params=params),
        await world.client.patch(other, params=params, headers=headers, json={"is_active": False}),
    ]
    # Nor can it register a driver for the other operator, or give one of its own drivers
    # the other operator's vehicle.
    foreign_driver = await world.client.post(
        "/api/v1/drivers",
        params=params,
        headers=headers,
        json={"operator_id": world.other_operator, "name": "X", "phone": "010-0000-0903"},
    )
    foreign_vehicle = await world.client.patch(
        f"/api/v1/drivers/{world.own_driver}",
        params=params,
        headers=headers,
        json={"default_vehicle_id": world.other_vehicle},
    )

    assert world.other_driver not in {item["id"] for item in listed.json()["items"]}
    assert listed.json()["total"] == 7  # the seeded Hanbit drivers
    expected = missing.json()
    expected.pop("request_id")
    for response in attempts:
        assert response.status_code == 404
        body = response.json()
        body.pop("request_id")
        assert body == expected
    assert foreign_driver.status_code == 422
    assert foreign_driver.json()["errors"][0]["code"] == "unknown_operator"
    assert foreign_vehicle.status_code == 422
    assert foreign_vehicle.json()["errors"][0]["code"] == "unknown_vehicle"
    await _login_as(world, "admin")
    seen_by_admin = await world.client.get(other, params=params)
    assert seen_by_admin.json()["is_active"] is True


@pytest.mark.parametrize("role", ["admin", "region", "counselor"])
async def test_other_roles_see_every_operators_vehicles(world: World, role: str) -> None:
    await _login_as(world, role)

    for vehicle_id in (world.own_vehicle, world.other_vehicle):
        response = await world.client.get(
            f"/api/v1/vehicles/{vehicle_id}", params={"region_id": world.dj}
        )
        assert response.status_code == 200, (role, vehicle_id)


async def test_vehicles_in_another_region_are_hidden_even_from_its_staff(
    world: World, db: AsyncSession
) -> None:
    """Moving DJ06 to T2: the region officer of DJ can no longer see it."""
    row = await db.scalar(select(VehicleRow).where(VehicleRow.id == world.other_vehicle))
    assert row is not None
    row.region_id = world.t2
    await db.commit()
    await _login_as(world, "region")

    response = await world.client.get(
        f"/api/v1/vehicles/{world.other_vehicle}", params={"region_id": world.dj}
    )

    assert response.status_code == 404


# ---------------------------------------------------------------- not logged in

PUBLIC = ["/api/v1/health", "/api/v1/meta/config"]
PROTECTED = [
    ("GET", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/logout"),
    ("PATCH", "/api/v1/auth/me/preferences"),
    ("GET", "/api/v1/auth/me/favorites"),
    ("PUT", "/api/v1/auth/me/favorites"),
    ("GET", "/api/v1/regions"),
    ("GET", "/api/v1/vehicles"),
    ("POST", "/api/v1/vehicles"),
    ("GET", "/api/v1/operators"),
    ("POST", "/api/v1/operators"),
    ("PATCH", "/api/v1/operators/some-id"),
    ("PUT", "/api/v1/operators/some-id/license"),
    ("GET", "/api/v1/drivers"),
    ("POST", "/api/v1/drivers"),
    ("PATCH", "/api/v1/drivers/some-id"),
    ("GET", "/api/v1/trips"),
    ("GET", "/api/v1/trips/replay"),
    ("GET", "/api/v1/schedules"),
    ("GET", "/api/v1/schedules/current"),
    ("GET", "/api/v1/operating-rules"),
    ("PUT", "/api/v1/operating-rules/some-id"),
    ("GET", "/api/v1/passengers"),
    ("POST", "/api/v1/passengers/some-id/reveal"),
    ("POST", "/api/v1/passengers"),
    ("GET", "/api/v1/calls"),
    ("POST", "/api/v1/calls"),
    ("POST", "/api/v1/calls/some-id/cancel"),
    ("GET", "/api/v1/inquiries"),
    ("PUT", "/api/v1/inquiries/some-id/answer"),
    ("GET", "/api/v1/accounts"),
    ("GET", "/api/v1/accounts/some-id"),
    ("POST", "/api/v1/accounts"),
    ("PATCH", "/api/v1/accounts/some-id"),
    ("POST", "/api/v1/accounts/some-id/deactivate"),
    ("POST", "/api/v1/accounts/some-id/activate"),
    ("POST", "/api/v1/accounts/some-id/reset-password"),
    ("GET", "/api/v1/accounts/some-id/permissions"),
    ("PUT", "/api/v1/accounts/some-id/permissions"),
    ("POST", "/api/v1/auth/me/password"),
    ("GET", "/api/v1/content/notices"),
    ("POST", "/api/v1/content/notices"),
    ("PATCH", "/api/v1/content/notices/some-id"),
    ("DELETE", "/api/v1/content/notices/some-id"),
    ("GET", "/api/v1/content/banners"),
    ("POST", "/api/v1/content/banners/publish"),
    ("PUT", "/api/v1/content/banners/some-id/image"),
    ("POST", "/api/v1/content/spot-bubbles/some-id/move"),
    ("GET", "/api/v1/content/popups"),
    ("POST", "/api/v1/content/popups"),
    ("GET", "/api/v1/content/faq/categories"),
    ("PATCH", "/api/v1/content/faq/some-id"),
    ("GET", "/api/v1/app-versions"),
    ("POST", "/api/v1/app-versions"),
    ("GET", "/api/v1/stats/kpis"),
    ("GET", "/api/v1/stats/kpis/export"),
    ("GET", "/api/v1/stats/charts"),
    ("GET", "/api/v1/live/snapshot"),
    ("GET", "/api/v1/stops"),
    ("GET", "/api/v1/stops/export"),
    ("GET", "/api/v1/service-areas"),
    ("GET", "/api/v1/schedules/template"),
    ("POST", "/api/v1/schedules/check"),
    ("POST", "/api/v1/scheduled-changes"),
    ("GET", "/api/v1/scheduled-changes"),
    ("DELETE", "/api/v1/scheduled-changes/some-id"),
    ("GET", "/api/v1/suspensions"),
    ("GET", "/api/v1/suspensions/in-effect"),
    ("POST", "/api/v1/suspensions"),
    ("PATCH", "/api/v1/suspensions/some-id"),
    ("GET", "/api/v1/stops/some-id"),
    ("POST", "/api/v1/stops"),
    ("PATCH", "/api/v1/stops/some-id"),
    ("GET", "/api/v1/service-areas/some-id"),
    ("PATCH", "/api/v1/service-areas/some-id"),
    ("POST", "/api/v1/service-areas"),
    ("POST", "/api/v1/service-areas/import"),
    ("GET", "/api/v1/service-areas/export"),
]


async def test_anonymous_callers_get_401_except_on_public_endpoints(world: World) -> None:
    for path in PUBLIC:
        assert (await world.client.get(path)).status_code == 200, path
    for method, path in PROTECTED:
        response = await world.client.request(method, path, json={} if method != "GET" else None)
        assert response.status_code == 401, (method, path)
        assert response.json()["type"] == "urn:orrery:problem:unauthenticated"
