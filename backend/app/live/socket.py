"""The live WebSocket: /api/v1/live/ws?region_id=... (requirements 7.3, FR-DASH-03/05/09).

Connecting:
- the browser sends the session cookie; there is no CSRF header on a WebSocket, so
  the Origin header must match the Host the browser connected to (D-035). Clients
  that send no Origin (not a browser, so not cross-site) are allowed;
- the user needs dashboard.view and the region must be in their scope (operators only
  see their own fleet); an account that must change its password is refused;
- any of these failing closes the socket with code 4403 right after accepting it, so
  the browser sees the code (a refusal before accepting would only show 1006).

While open, the server sends JSON messages {"type", "ts", "data"}:
- from the provider's stream: snapshot first, then call_update, event, positions;
- kpi_tick: today's KPI set, every KPI_INTERVAL_S;
- ping every PING_INTERVAL_S; the client answers {"type": "pong"}. Each ping also
  re-checks the session: after a logout or expiry the socket closes with 4403.

Everything sent goes through one bounded outbox written by one task. A client that
cannot keep up is disconnected (1013) and reconnects with a fresh snapshot, so the
server's memory stays flat (NFR-PERF-03).
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

from app.api.deps import SESSION_COOKIE
from app.core.context import set_current_user_id
from app.core.db import get_sessionmaker
from app.core.errors import AppError
from app.core.periods import PeriodName, named_period
from app.core.permissions import Action, CurrentUser, Module, load_permissions, region_scope_for
from app.live.bus import SubscriberOverflow
from app.providers.base import DispatchProvider
from app.providers.errors import NotFoundError
from app.schemas.live import KpiTickMessage, PingMessage
from app.schemas.query import RegionScope
from app.schemas.region import Region
from app.store.models import AdminUserRow
from app.store.sessions import get_active_session, session_is_active

logger = logging.getLogger("orrery.live")

PING_INTERVAL_S = 20.0
KPI_INTERVAL_S = 30.0
OUTBOX_SIZE = 256  # messages waiting to be written to one client

CLOSE_FORBIDDEN = 4403  # requirements 7.3: not logged in, no permission, or region out of scope
CLOSE_INTERNAL_ERROR = 1011
CLOSE_TRY_AGAIN_LATER = 1013  # the client fell behind


class _Close(Exception):
    def __init__(self, code: int, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


@dataclass(frozen=True)
class _Client:
    user: CurrentUser
    session_id: str
    scope: RegionScope
    region: Region


async def serve_live(websocket: WebSocket, provider: DispatchProvider) -> None:
    """Accept the socket, check who is calling, then stream until either side stops."""
    await websocket.accept()
    try:
        client = await _admit(websocket, provider)
    except _Close as refusal:
        logger.info("live_refused", extra={"reason": refusal.reason})
        await websocket.close(code=refusal.code, reason=refusal.reason)
        return
    logger.info("live_connected", extra={"region_id": client.region.id})
    await _stream(websocket, provider, client)


async def _admit(websocket: WebSocket, provider: DispatchProvider) -> _Client:
    origin = websocket.headers.get("origin")
    host = websocket.headers.get("host", "")
    if origin is not None and urlsplit(origin).netloc.lower() != host.lower():
        raise _Close(CLOSE_FORBIDDEN, "origin")

    async with get_sessionmaker()() as db:
        session = await get_active_session(db, websocket.cookies.get(SESSION_COOKIE))
        row = await db.get(AdminUserRow, session.user_id) if session is not None else None
        if session is None or row is None or not row.is_active:
            await db.commit()
            raise _Close(CLOSE_FORBIDDEN, "unauthenticated")
        user = CurrentUser.from_row(row, await load_permissions(db, row))
        session_id = session.id
        await db.commit()
    set_current_user_id(user.id)

    if user.must_change_password:
        raise _Close(CLOSE_FORBIDDEN, "password_change")

    if not user.can(Module.DASHBOARD, Action.VIEW):
        raise _Close(CLOSE_FORBIDDEN, "forbidden")
    try:
        scope = region_scope_for(user, websocket.query_params.get("region_id"))
        regions = await provider.list_regions(scope)
    except (AppError, NotFoundError) as exc:
        raise _Close(CLOSE_FORBIDDEN, "region") from exc
    if not regions:
        raise _Close(CLOSE_FORBIDDEN, "region")
    return _Client(user, session_id, scope, regions[0])


async def _stream(websocket: WebSocket, provider: DispatchProvider, client: _Client) -> None:
    outbox: asyncio.Queue[str] = asyncio.Queue(maxsize=OUTBOX_SIZE)

    def send(message: BaseModel) -> None:
        try:
            outbox.put_nowait(message.model_dump_json())
        except asyncio.QueueFull as exc:
            raise _Close(CLOSE_TRY_AGAIN_LATER, "slow_client") from exc

    async def write() -> None:
        while True:
            await websocket.send_text(await outbox.get())

    async def read() -> None:
        """Wait until the client goes away; pongs and anything else are ignored."""
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return

    async def relay() -> None:
        try:
            async for message in provider.stream_events(client.scope):
                send(message)
        except SubscriberOverflow as exc:
            raise _Close(CLOSE_TRY_AGAIN_LATER, "slow_client") from exc
        except _Close:
            raise
        except Exception as exc:
            logger.exception("live_stream_failed")
            raise _Close(CLOSE_INTERNAL_ERROR, "stream_failed") from exc
        raise _Close(CLOSE_INTERNAL_ERROR, "stream_ended")

    async def kpis() -> None:
        while True:
            await asyncio.sleep(KPI_INTERVAL_S)
            now = datetime.now(UTC)
            start, end = named_period(
                PeriodName.TODAY, now, client.region.timezone, client.region.first_day_of_week
            )
            try:
                data = await provider.get_kpis(client.scope, start, end)
            except Exception:  # a failed tick is skipped; the next one tries again
                logger.exception("live_kpi_failed")
                continue
            send(KpiTickMessage(ts=now, data=data))

    async def ping() -> None:
        while True:
            await asyncio.sleep(PING_INTERVAL_S)
            async with get_sessionmaker()() as db:
                active = await session_is_active(db, client.session_id)
            if not active:
                raise _Close(CLOSE_FORBIDDEN, "session_ended")
            send(PingMessage(ts=datetime.now(UTC)))

    workers: list[Callable[[], Coroutine[Any, Any, None]]] = [write, read, relay, kpis, ping]
    tasks: list[asyncio.Task[None]] = [
        asyncio.create_task(worker(), name=f"live_{worker.__name__}") for worker in workers
    ]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    finished = next(iter(done))
    error = None if finished.cancelled() else finished.exception()
    if isinstance(error, _Close):
        logger.info("live_closed", extra={"reason": error.reason})
        if websocket.client_state == WebSocketState.CONNECTED:
            with contextlib.suppress(RuntimeError, WebSocketDisconnect):
                await websocket.close(code=error.code, reason=error.reason)
    elif error is not None and not isinstance(error, WebSocketDisconnect | OSError):
        logger.error("live_failed", exc_info=error)
