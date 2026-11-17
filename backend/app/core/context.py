"""Per-request context (request ID, user ID) that logs and error bodies can read.

The middleware creates one RequestContext per HTTP request. The login code
(Phase 2) calls set_current_user_id() once it knows who is calling.
"""

from contextvars import ContextVar, Token
from dataclasses import dataclass


@dataclass
class RequestContext:
    request_id: str
    user_id: str | None = None


_current: ContextVar[RequestContext | None] = ContextVar("request_context", default=None)


def bind_request_context(context: RequestContext) -> Token[RequestContext | None]:
    return _current.set(context)


def reset_request_context(token: Token[RequestContext | None]) -> None:
    _current.reset(token)


def get_request_context() -> RequestContext | None:
    return _current.get()


def get_request_id() -> str | None:
    context = _current.get()
    return context.request_id if context else None


def set_current_user_id(user_id: str) -> None:
    context = _current.get()
    if context is not None:
        context.user_id = user_id
