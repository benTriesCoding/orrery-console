"""A minimal in-process WebSocket client for the app (tests only).

httpx cannot open WebSockets, and Starlette's TestClient runs the app in another
thread with its own event loop, which the async database engine does not survive.
This client talks ASGI to the app directly, in the test's own event loop.
"""

import asyncio
import json
from types import TracebackType
from typing import Any

from starlette.types import ASGIApp, Message


class WsClosed(Exception):
    def __init__(self, code: int, reason: str = "") -> None:
        super().__init__(f"closed with {code} {reason}".strip())
        self.code = code
        self.reason = reason


class AsgiWebSocket:
    def __init__(
        self,
        app: ASGIApp,
        path: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        query = "&".join(f"{key}={value}" for key, value in (params or {}).items())
        all_headers = {"host": "test", **(headers or {})}
        self._app = app
        self._scope: dict[str, Any] = {
            "type": "websocket",
            "asgi": {"version": "3.0"},
            "scheme": "ws",
            "http_version": "1.1",
            "path": path,
            "raw_path": path.encode(),
            "root_path": "",
            "query_string": query.encode(),
            "headers": [(k.lower().encode(), v.encode()) for k, v in all_headers.items()],
            "client": ("127.0.0.1", 50000),
            "server": ("test", 80),
            "subprotocols": [],
            "state": {},
        }
        self._to_app: asyncio.Queue[Message] = asyncio.Queue()
        self._from_app: asyncio.Queue[Message] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self.accept_headers: dict[str, str] = {}

    async def __aenter__(self) -> "AsgiWebSocket":
        self._task = asyncio.create_task(
            self._app(self._scope, self._to_app.get, self._from_app.put)  # type: ignore[arg-type]
        )
        await self._to_app.put({"type": "websocket.connect"})
        first = await self._next(5)
        if first["type"] == "websocket.close":
            raise WsClosed(first.get("code", 1000), first.get("reason", ""))
        assert first["type"] == "websocket.accept", first
        self.accept_headers = {k.decode(): v.decode() for k, v in first.get("headers", [])}
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        assert self._task is not None
        await self._to_app.put({"type": "websocket.disconnect", "code": 1000})
        try:
            await asyncio.wait_for(self._task, 5)
        except TimeoutError:
            self._task.cancel()

    async def _next(self, timeout: float) -> Message:
        assert self._task is not None
        getter = asyncio.create_task(self._from_app.get())
        done, _ = await asyncio.wait(
            {getter, self._task}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
        )
        if getter in done:
            return getter.result()
        getter.cancel()
        if self._task in done:
            self._task.result()  # re-raises an exception from the app
            raise WsClosed(1006, "app finished without closing")
        raise TimeoutError("no message from the server")

    async def receive_json(self, timeout: float = 5) -> dict[str, Any]:
        message = await self._next(timeout)
        if message["type"] == "websocket.close":
            raise WsClosed(message.get("code", 1000), message.get("reason", ""))
        result: dict[str, Any] = json.loads(message["text"])
        return result

    async def receive_until(self, kind: str, timeout: float = 5) -> dict[str, Any]:
        """The next message of type `kind`, skipping others."""
        while True:
            message = await self.receive_json(timeout)
            if message["type"] == kind:
                return message

    async def send_json(self, data: dict[str, Any]) -> None:
        await self._to_app.put({"type": "websocket.receive", "text": json.dumps(data)})
