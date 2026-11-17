"""Live data (Phase 4.10, requirements 7.3, R-4): event bus, GET /live/snapshot, WebSocket /live/ws.

The simulation runs on a fake wall clock and is ticked by hand (as in test_mock_live),
so each test controls exactly when updates reach the open sockets.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from app.api.deps import SESSION_COOKIE
from app.core.config import API_V1_PREFIX, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.live import socket
from app.live.bus import EventBus, SubscriberOverflow
from app.main import create_app
from app.providers.factory import get_provider
from app.providers.mock.models import OperatorRow, VehicleRow
from app.providers.mock.refs import region_id_by_code
from app.providers.mock.runtime import SimulationRuntime
from app.seed import seed_accounts
from app.store.models import AdminUserRow
from app.store.sessions import end_session
from simulator.geo import LatLng, decode_polyline, distance_m
from tests.factories import login_token
from tests.ws_client import AsgiWebSocket, WsClosed

MONDAY_9AM = datetime(2026, 10, 5, 9, 0, tzinfo=ZoneInfo("Asia/Seoul")).astimezone(UTC)
WS_PATH = f"{API_V1_PREFIX}/live/ws"
ROLES = ("admin", "operator")

# ---------------------------------------------------------------- the bus


async def test_the_bus_delivers_to_every_subscriber_and_drops_slow_ones() -> None:
    bus: EventBus[int] = EventBus(queue_size=2)
    bus.publish(0)  # nobody listens yet: nothing is kept

    with bus.subscribe() as fast, bus.subscribe() as slow:
        bus.publish(1)
        assert await fast.get() == 1
        bus.publish(2)
        assert await fast.get() == 2
        bus.publish(3)  # slow now holds 1, 2 and cannot take 3: it is dropped
        assert bus.subscriber_count == 1
        assert await fast.get() == 3
        with pytest.raises(SubscriberOverflow):
            await slow.get()

    assert bus.subscriber_count == 0


def test_the_openapi_document_describes_the_websocket_messages() -> None:
    schemas = create_app().openapi()["components"]["schemas"]

    mapping = schemas["LiveMessage"]["discriminator"]["mapping"]
    assert set(mapping) == {"snapshot", "positions", "event", "call_update", "kpi_tick", "ping"}
    assert schemas["PositionsMessage"]["required"] == ["type", "ts", "data"]


# ---------------------------------------------------------------- app with a simulation


class FakeWall:
    def __init__(self) -> None:
        self.seconds = 0.0

    def __call__(self) -> float:
        return self.seconds


@dataclass
class Live:
    app: FastAPI
    http: httpx.AsyncClient
    dj: str
    tokens: dict[str, str]  # role -> session cookie
    runtime: SimulationRuntime
    wall: FakeWall
    foreign_vehicle: str  # DJ06, moved to a second operator

    def socket(self, role: str | None, **params: str) -> AsgiWebSocket:
        headers = {"origin": "http://test"}
        if role is not None:
            headers["cookie"] = f"{SESSION_COOKIE}={self.tokens[role]}"
        return AsgiWebSocket(
            self.app, WS_PATH, params={"region_id": self.dj, **params}, headers=headers
        )

    async def tick(self, minutes: int = 10) -> None:
        self.wall.seconds += minutes  # x60: `minutes` simulated minutes
        await self.runtime.tick()


@pytest.fixture
async def live(seeded_database: str) -> AsyncIterator[Live]:
    async with get_sessionmaker()() as session:
        assert await seed_accounts(session, get_settings()) is not None
        dj = await region_id_by_code(session, "DJ")
        assert dj is not None
        other = OperatorRow(
            region_id=dj,
            name="Test Operator Two",
            address="2 Test-ro (fictional)",
            phone="042-000-0002",
            business_reg_no="000-00-00002",
        )
        session.add(other)
        await session.flush()
        await session.execute(
            update(VehicleRow).where(VehicleRow.display_name == "DJ06").values(operator_id=other.id)
        )
        foreign = await session.scalar(
            select(VehicleRow.id).where(VehicleRow.display_name == "DJ06")
        )
        await session.commit()
        tokens = {}
        for role in ROLES:
            user = await session.scalar(
                select(AdminUserRow).where(AdminUserRow.username == f"demo.{role}")
            )
            assert user is not None
            tokens[role] = await login_token(session, user.id)
    assert foreign is not None

    app = create_app()
    async with app.router.lifespan_context(app):
        wall = FakeWall()
        runtime = SimulationRuntime(
            get_sessionmaker(), seed=42, speed=60, start=MONDAY_9AM, wall=wall
        )
        await runtime.load()
        get_provider()._inner.use_runtime(runtime)  # type: ignore[attr-defined]
        await runtime.tick()  # first positions, as at a real start
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield Live(app, http, dj, tokens, runtime, wall, foreign)
    await dispose_engine()


def vehicle_ids_in(message: dict[str, Any]) -> set[str]:
    data = message["data"]
    if message["type"] == "positions":
        return {state["vehicle_id"] for state in data}
    if message["type"] in ("event", "call_update"):
        return {data["vehicle_id"]} if data["vehicle_id"] else {"(none)"}
    return set()


# ---------------------------------------------------------------- GET /live/snapshot


async def test_snapshot_endpoint_is_scoped_to_the_operators_fleet(live: Live) -> None:
    url = f"{API_V1_PREFIX}/live/snapshot"
    params = {"region_id": live.dj}

    admin = await live.http.get(
        url, params=params, headers={"cookie": f"{SESSION_COOKIE}={live.tokens['admin']}"}
    )
    operator = await live.http.get(
        url, params=params, headers={"cookie": f"{SESSION_COOKIE}={live.tokens['operator']}"}
    )

    assert admin.status_code == operator.status_code == 200
    assert len(admin.json()["live_states"]) == 7
    states = operator.json()["live_states"]
    assert len(states) == 6 and live.foreign_vehicle not in {s["vehicle_id"] for s in states}


# ---------------------------------------------------------------- GET /live/routes


async def test_route_paths_follow_the_roads_from_the_vehicles_position(live: Live) -> None:
    await live.tick(minutes=30)
    cookie = {"cookie": f"{SESSION_COOKIE}={live.tokens['admin']}"}
    snapshot = await live.http.get(
        f"{API_V1_PREFIX}/live/snapshot", params={"region_id": live.dj}, headers=cookie
    )
    states = {s["vehicle_id"]: s for s in snapshot.json()["live_states"]}
    stops = {
        stop["id"]: LatLng(stop["lat"], stop["lng"])
        for stop in (
            await live.http.get(
                f"{API_V1_PREFIX}/stops",
                params={"region_id": live.dj, "page_size": 100},
                headers=cookie,
            )
        ).json()["items"]
    }
    asked = [*states, "no-such-vehicle"]
    response = await live.http.get(
        f"{API_V1_PREFIX}/live/routes",
        params={"region_id": live.dj, "vehicle_id": asked},
        headers=cookie,
    )

    assert response.status_code == 200
    routes = response.json()
    assert [route["vehicle_id"] for route in routes] == list(states)  # in the asked order
    driving = [route for route in routes if route["planned_stop_ids"]]
    assert driving  # at 09:30 vehicles are on their way
    for route in driving:
        state = states[route["vehicle_id"]]
        points = decode_polyline(route["path"])
        assert route["planned_stop_ids"] == state["planned_stop_ids"]
        assert distance_m(points[0], LatLng(state["lat"], state["lng"])) < 2
        assert distance_m(points[-1], stops[route["planned_stop_ids"][-1]]) < 2
        assert len(points) > len(route["planned_stop_ids"]) + 1  # streets, not straight lines


async def test_route_paths_are_scoped_to_the_operators_fleet(live: Live) -> None:
    url = f"{API_V1_PREFIX}/live/routes"
    params = {"region_id": live.dj, "vehicle_id": [live.foreign_vehicle]}
    admin = await live.http.get(
        url, params=params, headers={"cookie": f"{SESSION_COOKIE}={live.tokens['admin']}"}
    )
    operator = await live.http.get(
        url, params=params, headers={"cookie": f"{SESSION_COOKIE}={live.tokens['operator']}"}
    )
    nobody = await live.http.get(url, params=params)
    elsewhere = await live.http.get(
        url,
        params={"region_id": "no-such-region"},
        headers={"cookie": f"{SESSION_COOKIE}={live.tokens['admin']}"},
    )

    assert [route["vehicle_id"] for route in admin.json()] == [live.foreign_vehicle]
    assert operator.status_code == 200 and operator.json() == []
    assert nobody.status_code == 401
    assert elsewhere.status_code == 404


async def test_too_many_vehicles_are_refused(live: Live) -> None:
    response = await live.http.get(
        f"{API_V1_PREFIX}/live/routes",
        params={"region_id": live.dj, "vehicle_id": [f"v{n}" for n in range(301)]},
        headers={"cookie": f"{SESSION_COOKIE}={live.tokens['admin']}"},
    )
    assert response.status_code == 422


# ---------------------------------------------------------------- WebSocket


async def test_the_socket_refuses_with_4403(live: Live) -> None:
    async with get_sessionmaker()() as session:  # an account with a reset password
        await session.execute(
            update(AdminUserRow)
            .where(AdminUserRow.username == "demo.admin")
            .values(must_change_password=True)
        )
        await session.commit()
    attempts = {
        "unauthenticated": live.socket(None),
        "origin": AsgiWebSocket(
            live.app,
            WS_PATH,
            params={"region_id": live.dj},
            headers={
                "origin": "https://evil.example",
                "cookie": f"{SESSION_COOKIE}={live.tokens['admin']}",
            },
        ),
        "region": live.socket("operator", region_id="no-such-region"),
        "password_change": live.socket("admin"),
    }
    for reason, attempt in attempts.items():
        async with attempt as ws:
            with pytest.raises(WsClosed) as closed:
                await ws.receive_json()
        assert (closed.value.code, closed.value.reason) == (4403, reason)


async def test_the_socket_sends_a_snapshot_then_the_changes(live: Live) -> None:
    async with live.socket("admin") as admin, live.socket("operator") as operator:
        assert admin.accept_headers.get("x-request-id")
        first = await admin.receive_json()
        assert first["type"] == "snapshot"
        assert len(first["data"]["vehicles"]) == 7 and len(first["data"]["live_states"]) == 7
        own = await operator.receive_json()
        assert own["type"] == "snapshot" and len(own["data"]["live_states"]) == 6

        for _ in range(6):  # one simulated hour
            await live.tick()
        seen: dict[str, list[dict[str, Any]]] = {"admin": [], "operator": []}
        for role, ws in (("admin", admin), ("operator", operator)):
            with pytest.raises(TimeoutError):
                while True:
                    seen[role].append(await ws.receive_json(timeout=1))

    kinds = {message["type"] for message in seen["admin"]}
    assert kinds == {"positions", "event", "call_update"}
    positions = [m for m in seen["admin"] if m["type"] == "positions"]
    assert len(positions) <= 6  # at most one per tick (requirements 7.3: batched, at most 1/s)
    mine = set().union(*(vehicle_ids_in(m) for m in seen["operator"]))
    assert mine and live.foreign_vehicle not in mine and "(none)" not in mine


async def test_the_socket_pings_sends_kpis_and_closes_after_logout(
    live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(socket, "PING_INTERVAL_S", 0.05)
    monkeypatch.setattr(socket, "KPI_INTERVAL_S", 0.05)

    async with live.socket("operator") as ws:
        await ws.receive_until("snapshot")
        kpi = await ws.receive_until("kpi_tick")
        assert kpi["data"]["region_id"] == live.dj and "calls" in kpi["data"]
        await ws.receive_until("ping")
        await ws.send_json({"type": "pong"})
        await ws.receive_until("ping")  # still open after the pong

        async with get_sessionmaker()() as session:
            assert await end_session(session, live.tokens["operator"])
            await session.commit()
        with pytest.raises(WsClosed) as closed:
            await ws.receive_until("never")
    assert (closed.value.code, closed.value.reason) == (4403, "session_ended")
