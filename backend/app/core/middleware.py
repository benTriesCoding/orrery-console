"""Request middleware: request ID, one JSON log line per request, and the 500 safety net.

For every HTTP request it:
1. takes the caller's X-Request-ID (if it looks safe) or makes a new one,
2. returns it in the X-Request-ID response header,
3. logs method, path, status and latency (never the query string or body),
4. turns any unexpected exception into a 500 problem+json response.

For every WebSocket (the live stream) it does the same with what a WebSocket has:
the request ID goes into the handshake answer and the context of every log line,
one "websocket" line is logged when it ends (path, close code, duration), and an
unexpected exception closes the socket with 1011 (or refuses it, before accepting).
"""

import contextlib
import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.context import RequestContext, bind_request_context, reset_request_context
from app.core.errors import problem_response

REQUEST_ID_HEADER = "X-Request-ID"
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

logger = logging.getLogger("orrery.request")


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await self._websocket(scope, receive, send)
            return
        if scope["type"] != "http":  # lifespan
            await self.app(scope, receive, send)
            return

        request_id = _request_id(scope)
        token = bind_request_context(RequestContext(request_id=request_id))
        started = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                MutableHeaders(scope=message).append(REQUEST_ID_HEADER, request_id)
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            logger.exception("unhandled_error")
            if response_started:
                raise
            await problem_response(500)(scope, receive, send_with_request_id)
        finally:
            logger.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status_code,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            reset_request_context(token)

    async def _websocket(self, scope: Scope, receive: Receive, send: Send) -> None:
        request_id = _request_id(scope)
        token = bind_request_context(RequestContext(request_id=request_id))
        started = time.perf_counter()
        accepted = False
        close_code: int | None = None

        async def receive_noting_close() -> Message:
            nonlocal close_code
            message = await receive()
            if message["type"] == "websocket.disconnect" and close_code is None:
                close_code = message.get("code", 1000)
            return message

        async def send_with_request_id(message: Message) -> None:
            nonlocal accepted, close_code
            if message["type"] == "websocket.accept":
                accepted = True
                headers = list(message.get("headers") or [])
                headers.append((REQUEST_ID_HEADER.lower().encode(), request_id.encode()))
                message = {**message, "headers": headers}
            elif message["type"] == "websocket.close" and close_code is None:
                close_code = message.get("code", 1000)
            await send(message)

        try:
            await self.app(scope, receive_noting_close, send_with_request_id)
        except Exception:
            logger.exception("unhandled_error")
            if close_code is None:
                code = 1011 if accepted else 1000  # before accepting, a close is a refusal
                with contextlib.suppress(Exception):
                    await send_with_request_id({"type": "websocket.close", "code": code})
        finally:
            logger.info(
                "websocket",
                extra={
                    "path": scope["path"],
                    "close_code": close_code,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            reset_request_context(token)


def _request_id(scope: Scope) -> str:
    """The caller's X-Request-ID if it looks safe, else a new one."""
    incoming = Headers(scope=scope).get(REQUEST_ID_HEADER, "")
    return incoming if _SAFE_REQUEST_ID.match(incoming) else uuid.uuid4().hex
