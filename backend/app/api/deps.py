"""Request dependencies shared by every router.

FR-AUTH-03, FR-AUTH-05, NFR-SEC-02, requirements 7.1.

FastAPI runs these before an endpoint, and runs each one at most once per request
even when several endpoints' dependencies ask for it. Typical use:

    @router.get("/vehicles")
    async def list_vehicles(
        user: CurrentUser = Depends(require_permission(Module.FLEET, Action.VIEW)),
        scope: RegionScope = Depends(get_region_scope),
    ) -> ...

- get_authenticated: reads the session cookie, checks the session and the
  account, loads permissions. No valid session -> 401. On a state-changing
  request (POST, PUT, PATCH, DELETE) it also requires the session's CSRF token
  in the X-CSRF-Token header -> 403 if missing or wrong. Every endpoint that
  needs a login therefore gets CSRF protection without opting in.
  An account that must change its password (new or reset, FR-USER-02) gets
  403 password-change-required everywhere except the few endpoints that use
  get_authenticated_for_password_change: who am I, log out, language, and
  changing the password itself.
- get_current_user: the CurrentUser from get_authenticated.
- require_permission(module, action): 403 unless the user has that permission.
- get_region_scope: RegionScope for the ?region_id= query parameter, checked
  against the user's regions (404 if outside them) and limited to the user's
  operator for operator accounts.
"""

import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from http import HTTPStatus

from fastapi import Depends, Query, Request, Security
from fastapi.security import APIKeyCookie, APIKeyHeader
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.context import set_current_user_id
from app.core.db import get_session
from app.core.errors import AppError, ForbiddenError, UnauthenticatedError
from app.core.permissions import (
    Action,
    CurrentUser,
    Module,
    listing_scope_for,
    load_permissions,
    region_scope_for,
)
from app.schemas.query import RegionScope
from app.store.models import AdminUserRow
from app.store.sessions import end_session, get_active_session

SESSION_COOKIE = "orrery_session"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})  # these never change data

# Both are "security schemes" in the OpenAPI document, so /docs shows a lock on
# protected endpoints and the Authorize dialog offers a field for the CSRF token.
session_cookie = APIKeyCookie(
    name=SESSION_COOKIE,
    auto_error=False,  # we raise our own 401 problem+json instead
    scheme_name="SessionCookie",
    description=(
        "Set by POST /api/v1/auth/login. HttpOnly; the browser sends it automatically. "
        "Leave this field empty in /docs."
    ),
)
csrf_header = APIKeyHeader(
    name=CSRF_HEADER,
    auto_error=False,
    scheme_name="CsrfToken",
    description=(
        "The csrf_token from POST /auth/login or GET /auth/me. "
        "Required on POST, PUT, PATCH and DELETE."
    ),
)


class CsrfError(AppError):
    status = HTTPStatus.FORBIDDEN
    slug = "csrf-failed"
    title = "CSRF token missing or invalid"


class PasswordChangeRequiredError(AppError):
    status = HTTPStatus.FORBIDDEN
    slug = "password-change-required"
    title = "Change your password to continue"


@dataclass(frozen=True)
class Authenticated:
    """The logged-in user plus the session they are using."""

    user: CurrentUser
    session_id: str
    csrf_token: str


async def get_authenticated_for_password_change(
    request: Request,
    token: str | None = Security(session_cookie),
    csrf: str | None = Security(csrf_header),
    db: AsyncSession = Depends(get_session),
) -> Authenticated:
    """The session's user, also while they still have to change their password."""
    session = await get_active_session(db, token)
    if session is None:
        await db.commit()  # keeps the deletion of an expired session
        raise UnauthenticatedError("Log in to continue")

    if request.method not in SAFE_METHODS and not (
        csrf and secrets.compare_digest(csrf, session.csrf_token)
    ):
        await db.commit()
        raise CsrfError(f"Send the session's CSRF token in the {CSRF_HEADER} header")

    user = await db.get(AdminUserRow, session.user_id)
    if user is None or not user.is_active:
        await end_session(db, token)
        await db.commit()
        raise UnauthenticatedError("Log in to continue")

    permissions = await load_permissions(db, user)
    await db.commit()  # keeps the updated last_seen_at
    set_current_user_id(user.id)  # from here on, log lines carry user_id
    return Authenticated(
        user=CurrentUser.from_row(user, permissions),
        session_id=session.id,
        csrf_token=session.csrf_token,
    )


async def get_authenticated(
    auth: Authenticated = Depends(get_authenticated_for_password_change),
) -> Authenticated:
    """The session's user; 403 until a new or reset password has been changed."""
    if auth.user.must_change_password:
        raise PasswordChangeRequiredError("Set your own password first (POST /auth/me/password)")
    return auth


async def get_current_user(auth: Authenticated = Depends(get_authenticated)) -> CurrentUser:
    return auth.user


def require_permission(
    module: Module, action: Action
) -> Callable[[CurrentUser], Awaitable[CurrentUser]]:
    """A dependency that lets the request through only with module.action (else 403)."""

    async def check(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not user.can(module, action):
            raise ForbiddenError(f"Requires the {module.value}.{action.value} permission")
        return user

    return check


async def get_region_scope(
    region_id: str | None = Query(
        default=None,
        description="Region to work in. Defaults to your default region.",
    ),
    user: CurrentUser = Depends(get_current_user),
) -> RegionScope:
    return region_scope_for(user, region_id)


async def get_listing_scope(user: CurrentUser = Depends(get_current_user)) -> RegionScope:
    """Scope for GET /regions: every region for admins, the user's own otherwise."""
    return listing_scope_for(user)
