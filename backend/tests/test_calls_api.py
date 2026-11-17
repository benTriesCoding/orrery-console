"""Calls over HTTP (Phase 8.3, FR-CS-01..03) with the simulation running.

Permissions per role are in test_access_matrix.py; provider behaviour in tests/contract/.
Here: a counselor estimates and registers a call that the simulation then dispatches, the
tabs and search, cancelling with a reason, the checks of a staff call, registering a rider
who calls in, and the export.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.api.deps import CSRF_HEADER
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.main import create_app
from app.providers.factory import get_provider
from app.providers.mock.models import PassengerRow, StopRow
from app.providers.mock.refs import region_id_by_code
from app.providers.mock.runtime import SimulationRuntime
from app.seed import seed_accounts
from app.store.models import AuditLogRow
from tests.factories import api_login

CALLS = f"{API_V1_PREFIX}/calls"
MONDAY_9AM = datetime(2026, 10, 5, 9, 0, tzinfo=ZoneInfo("Asia/Seoul")).astimezone(UTC)


@dataclass
class Api:
    http: httpx.AsyncClient
    region: str
    runtime: SimulationRuntime
    wall: list[float]
    rider: PassengerRow  # an active rider
    stops: list[str]  # stops that take on-demand calls, in code order
    both: str  # a stop that takes on-demand calls and reservations
    reservation_only: str  # a stop that takes reservations only
    csrf: str = ""
    user_ids: dict[str, str] = field(default_factory=dict)

    async def login(self, role: str) -> None:
        password = getattr(get_settings(), f"demo_password_{role}").get_secret_value()
        self.csrf = await api_login(self.http, f"demo.{role}", password)

    async def get(self, path: str, **params: Any) -> httpx.Response:
        return await self.http.get(path, params={"region_id": self.region, **params})

    async def post(self, path: str, body: dict[str, Any]) -> httpx.Response:
        return await self.http.post(
            path, params={"region_id": self.region}, headers={CSRF_HEADER: self.csrf}, json=body
        )

    def call(self, **changes: Any) -> dict[str, Any]:
        return {
            "passenger_id": self.rider.id,
            "booking_type": "on_demand",
            "pickup_stop_id": self.stops[0],
            "dropoff_stop_id": self.stops[5],
            "party_size": 1,
            **changes,
        }

    async def minutes(self, count: int) -> None:
        """Let `count` simulated minutes pass (60x speed: one wall second per minute)."""
        for _ in range(count):
            self.wall[0] += 1
            await self.runtime.tick()


@pytest.fixture
async def api(seeded_database: str) -> AsyncIterator[Api]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        await session.commit()
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        rider = await session.scalar(
            select(PassengerRow)
            .where(PassengerRow.status == "active")
            .order_by(PassengerRow.public_id)
            .limit(1)
        )
        assert rider is not None
        rows = (await session.scalars(select(StopRow).where(StopRow.status != "inactive"))).all()
        stops = sorted(rows, key=lambda stop: (len(stop.code), stop.code))
        on_demand = [stop.id for stop in stops if stop.call_type in ("on_demand", "both")]
        reservation_only = next(stop.id for stop in stops if stop.call_type == "reservation")
        both = next(stop.id for stop in stops if stop.call_type == "both")
    app = create_app()
    async with app.router.lifespan_context(app):
        wall = [0.0]
        runtime = SimulationRuntime(
            get_sessionmaker(), seed=42, speed=60, start=MONDAY_9AM, wall=lambda: wall[0]
        )
        await runtime.load()
        get_provider()._inner.use_runtime(runtime)  # type: ignore[attr-defined]
        await runtime.tick()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Api(http, dj, runtime, wall, rider, on_demand, both, reservation_only)
    await dispose_engine()


async def _audit(entity_id: str) -> list[AuditLogRow]:
    async with get_sessionmaker()() as session:
        statement = select(AuditLogRow).where(AuditLogRow.entity_id == entity_id)
        return list((await session.scalars(statement.order_by(AuditLogRow.ts))).all())


async def test_a_registered_call_is_estimated_then_dispatched(api: Api) -> None:
    await api.login("counselor")

    estimate = await api.post(f"{CALLS}/estimate", api.call())
    created = await api.post(CALLS, api.call())
    call = created.json()
    await api.minutes(2)
    listed = await api.get(CALLS, stage="in_progress", q=api.rider.public_id, q_field="passenger")
    entries = await _audit(call["id"])

    assert estimate.status_code == 200, estimate.text
    assert estimate.json()["available"] is True and estimate.json()["est_wait_s"] >= 0
    assert estimate.json()["vehicle_name"].startswith("DJ0")
    # The window the rider would be offered holds the expected pickup (D-194).
    pickup = MONDAY_9AM + timedelta(seconds=estimate.json()["est_wait_s"])
    window_from = datetime.fromisoformat(estimate.json()["pickup_window_from"])
    window_until = datetime.fromisoformat(estimate.json()["pickup_window_until"])
    assert window_from <= pickup <= window_until == window_from + timedelta(minutes=10)
    assert created.status_code == 201, created.text
    assert (call["status"], call["channel"], call["passenger_public_id"]) == (
        "requested",
        "phone",
        api.rider.public_id,
    )
    assert call["created_by_user_id"] and call["requested_at"] == "2026-10-05T00:00:00Z"
    (dispatched,) = [item for item in listed.json()["items"] if item["id"] == call["id"]]
    assert dispatched["status"] in ("assigned", "waiting_pickup", "on_board")
    assert dispatched["vehicle_name"] and dispatched["created_by_user_id"]
    assert [entry.action for entry in entries] == ["create"]


async def test_cancelling_needs_a_reason_and_an_open_call(api: Api) -> None:
    await api.login("counselor")
    call = (await api.post(CALLS, api.call())).json()
    path = f"{CALLS}/{call['id']}/cancel"

    no_note = await api.post(path, {"reason": "other"})
    cancelled = await api.post(path, {"reason": "other", "note": "Rider found a taxi"})
    again = await api.post(path, {"reason": "rider_request"})
    await api.minutes(1)
    stored = await api.get(CALLS, stage="completed", q=api.rider.public_id)
    entries = await _audit(call["id"])

    assert no_note.status_code == 422
    assert no_note.json()["errors"][0]["field"] == "note"
    assert cancelled.status_code == 200, cancelled.text
    assert (cancelled.json()["status"], cancelled.json()["cancel_reason"]) == (
        "cancelled_rider",
        "other: Rider found a taxi",
    )
    assert again.status_code == 422
    assert again.json()["errors"][0]["code"] == "not_cancellable"
    (row,) = [item for item in stored.json()["items"] if item["id"] == call["id"]]
    assert row["status"] == "cancelled_rider"  # the simulation agrees after its next tick
    assert [entry.action for entry in entries] == ["create", "status_change"]


@pytest.mark.parametrize(
    ("changes", "field", "code"),
    [
        ({"dropoff_stop_id": "<pickup>"}, "dropoff_stop_id", "same_stop"),
        ({"passenger_id": "nobody"}, "passenger_id", "unknown_passenger"),
        ({"pickup_stop_id": "<reservation-only>"}, "pickup_stop_id", "stop_call_type"),
        ({"booking_type": "reservation"}, "reserved_for", "missing"),
        (
            {"booking_type": "reservation", "reserved_for": "+10"},
            "reserved_for",
            "reservation_too_soon",
        ),
        (
            {"booking_type": "reservation", "reserved_for": "+12000"},
            "reserved_for",
            "reservation_too_late",
        ),
        ({"reserved_for": "+60"}, "reserved_for", "reservation_only"),
        # 21:30: the vehicles stop at 21:00, so there is no room (D-194).
        (
            {
                "booking_type": "reservation",
                "reserved_for": "+750",
                "pickup_stop_id": "<both>",
                "dropoff_stop_id": "<on-demand>",
            },
            "reserved_for",
            "reservation_full",
        ),
        ({"party_size": 5}, "party_size", "less_than_equal"),
        ({"channel": "app"}, "channel", "literal_error"),
    ],
    ids=[
        "same",
        "rider",
        "stop-type",
        "no-time",
        "soon",
        "late",
        "on-demand",
        "full",
        "party",
        "channel",
    ],
)
async def test_staff_calls_are_checked(
    api: Api, changes: dict[str, Any], field: str, code: str
) -> None:
    await api.login("admin")
    replace = {
        "<pickup>": api.stops[0],
        "<reservation-only>": api.reservation_only,
        "<both>": api.both,
        "<on-demand>": next(stop for stop in api.stops if stop != api.both),
    }
    body = api.call(**{key: replace.get(value, value) for key, value in changes.items()})
    if isinstance(body.get("reserved_for"), str) and body["reserved_for"].startswith("+"):
        minutes = int(body["reserved_for"][1:])
        body["reserved_for"] = (MONDAY_9AM + timedelta(minutes=minutes)).isoformat()

    response = await api.post(CALLS, body)
    estimate = await api.post(f"{CALLS}/estimate", body)

    assert response.status_code == 422, response.text
    errors = {(error["field"], error["code"]) for error in response.json()["errors"]}
    assert (field, code) in errors
    assert estimate.status_code == 422  # the estimate checks the same


async def test_a_reservation_waits_in_its_tab(api: Api) -> None:
    await api.login("counselor")
    later = (MONDAY_9AM + timedelta(hours=2)).isoformat()
    dropoff = next(stop for stop in api.stops if stop != api.both)
    body = api.call(
        booking_type="reservation",
        reserved_for=later,
        channel="staff",
        pickup_stop_id=api.both,
        dropoff_stop_id=dropoff,
    )

    estimate = await api.post(f"{CALLS}/estimate", body)
    created = await api.post(CALLS, body)
    await api.minutes(2)
    reserved = await api.get(CALLS, stage="reserved")
    in_progress = await api.get(CALLS, stage="in_progress")

    # The rider is offered ten minutes from the reserved time (D-194).
    window_end = (MONDAY_9AM + timedelta(hours=2, minutes=10)).isoformat()
    assert estimate.json() == {
        "available": True,
        "est_wait_s": None,
        "vehicle_id": None,
        "vehicle_name": None,
        "pickup_window_from": later.replace("+00:00", "Z"),
        "pickup_window_until": window_end.replace("+00:00", "Z"),
    }
    assert created.status_code == 201, created.text
    call_id = created.json()["id"]
    assert call_id in {item["id"] for item in reserved.json()["items"]}
    assert call_id not in {item["id"] for item in in_progress.json()["items"]}
    (stored,) = [item for item in reserved.json()["items"] if item["id"] == call_id]
    assert stored["pickup_window_from"] == estimate.json()["pickup_window_from"]
    assert stored["pickup_window_until"] == estimate.json()["pickup_window_until"]


async def test_a_new_rider_can_be_registered_once_per_phone(api: Api) -> None:
    await api.login("counselor")
    body = {"nickname": "Phone caller", "phone": "010-0000-9001", "is_minor": False}

    created = await api.post(f"{API_V1_PREFIX}/passengers", body)
    again = await api.post(f"{API_V1_PREFIX}/passengers", {**body, "phone": "01000009001"})
    call = await api.post(CALLS, api.call(passenger_id=created.json()["id"]))

    assert created.status_code == 201, created.text
    rider = created.json()
    assert (rider["public_id"], rider["signup_type"], rider["phone"]) == (
        "DJ000301",
        "staff_registered",
        "010-****-9001",
    )
    assert again.status_code == 422 and again.json()["errors"][0]["code"] == "phone_taken"
    assert call.status_code == 201 and call.json()["passenger_public_id"] == "DJ000301"
    (entry,) = await _audit(rider["id"])
    assert entry.after is not None and entry.after["phone"] == "[redacted]"


async def test_export_has_localized_headers(api: Api) -> None:
    await api.login("admin")
    await api.post(CALLS, api.call())

    english = await api.http.get(
        f"{CALLS}/export", params={"region_id": api.region}, headers={"Accept-Language": "en"}
    )
    korean = await api.http.get(
        f"{CALLS}/export", params={"region_id": api.region}, headers={"Accept-Language": "ko"}
    )

    assert english.status_code == 200, english.text
    assert 'filename="calls_DJ_' in english.headers["content-disposition"]
    sheet = load_workbook(BytesIO(english.content)).active
    assert sheet is not None
    header, *rows = list(sheet.iter_rows(values_only=True))
    assert header[:7] == (
        "No.",
        "Requested",
        "Type",
        "Reserved for",
        "Nickname",
        "Passenger ID",
        "Phone (last 4)",
    )
    assert header[-1] == "Channel" and rows
    korean_sheet = load_workbook(BytesIO(korean.content)).active
    assert korean_sheet is not None
    assert next(korean_sheet.iter_rows(values_only=True))[:3] == ("번호", "요청 시각", "유형")
    assert (sheet.title, korean_sheet.title) == ("Calls", "배차")  # the sheet name too (D-184)
