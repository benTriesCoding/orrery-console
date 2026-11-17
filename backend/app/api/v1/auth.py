"""POST /auth/login, POST /auth/logout, GET /auth/me, PATCH /auth/me/preferences,
POST /auth/me/password.

requirements 7.2; FR-AUTH-01..03; FR-SHELL-04 (the region and language a user picks are kept);
FR-USER-02 (a password set by an administrator is changed at the next login).

Login rules:
- One generic failure message for every reason (unknown username, wrong password,
  inactive or locked account), so a caller cannot learn which usernames exist.
  Unknown usernames also take as long as real ones (burn_password_check).
- 5 failed attempts within 15 minutes lock the account for 15 minutes
  (FR-AUTH-02). While locked, even the right password fails with the same message.
- On success: a new server-side session; its token goes into an HttpOnly cookie,
  and the response body carries the CSRF token for later writes (2.5).
- Successful logins and logouts are written to the audit log (2.9); failed
  attempts only to the application log.
- An account whose password was set by an administrator (new or reset) logs in
  normally, but until it sets its own password only these endpoints answer; the
  others give 403 password-change-required (app/api/deps.py).

Changing your own password needs the current one. A wrong current password counts
as a failed login (5 within 15 minutes lock the account and end its sessions). A new
password ends your other sessions; the one you are using stays open.

Logs carry user IDs only: never usernames, passwords or tokens (NFR-PRIV-03).
"""

import logging
from datetime import datetime, timedelta
from http import HTTPStatus

from fastapi import APIRouter, Depends, Response, Security, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    SESSION_COOKIE,
    Authenticated,
    get_authenticated_for_password_change,
    session_cookie,
)
from app.core.config import SUPPORTED_LOCALES, get_settings
from app.core.db import get_session, utcnow
from app.core.errors import AppError
from app.core.permissions import CurrentUser, listing_scope_for, load_permissions
from app.core.security import (
    burn_password_check,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.providers.base import DispatchProvider
from app.providers.factory import get_provider
from app.schemas.auth import AuthSession, LoginIn, Me, PasswordChangeIn, PreferencesIn
from app.schemas.enums import AuditAction
from app.schemas.problem import FieldError
from app.store.audit import write_audit
from app.store.models import AdminUserRow
from app.store.sessions import (
    create_session,
    end_session,
    end_user_sessions,
    purge_expired_sessions,
)

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("orrery.auth")

LOCKOUT_THRESHOLD = 5
LOCKOUT_WINDOW = timedelta(minutes=15)
LOCKOUT_DURATION = timedelta(minutes=15)
COOKIE_PATH = "/api"  # the cookie is only sent to the API, never to static files

LOGIN_FAILED_MESSAGE = "Invalid username or password, or the account is temporarily locked"


class LoginFailedError(AppError):
    status = HTTPStatus.UNAUTHORIZED
    slug = "login-failed"
    title = "Login failed"


class PreferenceValidationError(AppError):
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    slug = "validation"
    title = "Validation failed"

    @classmethod
    def for_field(cls, field: str, message: str, code: str) -> "PreferenceValidationError":
        return cls(errors=[FieldError(field=field, message=message, code=code)])


def _me(user: CurrentUser) -> Me:
    return Me(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        region_ids=list(user.region_ids),
        default_region_id=user.default_region_id,
        affiliation_operator_id=user.operator_id,
        locale=user.locale,
        permissions=sorted(user.permissions),
        must_change_password=user.must_change_password,
    )


def _record_failure(user: AdminUserRow, now: datetime) -> None:
    """Count a failed attempt; the 5th within 15 minutes locks the account."""
    window_open = (
        user.first_failed_login_at is not None and now - user.first_failed_login_at < LOCKOUT_WINDOW
    )
    if window_open:
        user.failed_login_count += 1
    else:
        user.first_failed_login_at = now
        user.failed_login_count = 1
    if user.failed_login_count >= LOCKOUT_THRESHOLD:
        user.locked_until = now + LOCKOUT_DURATION
        user.failed_login_count = 0
        user.first_failed_login_at = None
        logger.warning("login_locked", extra={"target_user_id": user.id})


def _clear_failures(user: AdminUserRow) -> None:
    user.failed_login_count = 0
    user.first_failed_login_at = None
    user.locked_until = None


@router.post(
    "/login",
    response_model=AuthSession,
    summary="Log in with username and password",
    responses={status.HTTP_401_UNAUTHORIZED: {"description": "Login failed (generic message)"}},
)
async def login(
    body: LoginIn, response: Response, db: AsyncSession = Depends(get_session)
) -> AuthSession:
    now = utcnow()
    user = await db.scalar(select(AdminUserRow).where(AdminUserRow.username == body.username))

    if user is None:
        burn_password_check(body.password)
        logger.info("login_failed", extra={"reason": "unknown_user"})
        raise LoginFailedError(LOGIN_FAILED_MESSAGE)

    if user.locked_until is not None and user.locked_until > now:
        burn_password_check(body.password)
        logger.info("login_failed", extra={"reason": "locked", "target_user_id": user.id})
        raise LoginFailedError(LOGIN_FAILED_MESSAGE)

    if not verify_password(user.password_hash, body.password):
        _record_failure(user, now)
        await db.commit()
        logger.info("login_failed", extra={"reason": "bad_password", "target_user_id": user.id})
        raise LoginFailedError(LOGIN_FAILED_MESSAGE)

    if not user.is_active:
        logger.info("login_failed", extra={"reason": "inactive", "target_user_id": user.id})
        raise LoginFailedError(LOGIN_FAILED_MESSAGE)

    _clear_failures(user)
    user.last_login_at = now
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    await purge_expired_sessions(db, now=now)
    new = await create_session(db, user.id, now=now)
    permissions = await load_permissions(db, user)
    await write_audit(
        db,
        action=AuditAction.LOGIN,
        entity="admin_user",
        entity_id=user.id,
        actor_user_id=user.id,
    )
    await db.commit()

    settings = get_settings()
    response.set_cookie(
        SESSION_COOKIE,
        new.token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path=COOKIE_PATH,
    )
    logger.info("login_ok", extra={"target_user_id": user.id})
    return AuthSession(user=_me(CurrentUser.from_row(user, permissions)), csrf_token=new.csrf_token)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Log out (ends the session on the server)",
)
async def logout(
    auth: Authenticated = Depends(get_authenticated_for_password_change),
    token: str | None = Security(session_cookie),
    db: AsyncSession = Depends(get_session),
) -> Response:
    await end_session(db, token)
    await write_audit(
        db,
        action=AuditAction.LOGOUT,
        entity="admin_user",
        entity_id=auth.user.id,
        actor_user_id=auth.user.id,
    )
    await db.commit()
    logger.info("logout", extra={"target_user_id": auth.user.id})
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(
        SESSION_COOKIE,
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
    )
    return response


@router.get("/me", response_model=AuthSession, summary="The logged-in user and CSRF token")
async def get_me(
    auth: Authenticated = Depends(get_authenticated_for_password_change),
) -> AuthSession:
    return AuthSession(user=_me(auth.user), csrf_token=auth.csrf_token)


@router.patch(
    "/me/preferences",
    response_model=AuthSession,
    summary="Change your default region and language",
)
async def update_my_preferences(
    body: PreferencesIn,
    auth: Authenticated = Depends(get_authenticated_for_password_change),
    db: AsyncSession = Depends(get_session),
    provider: DispatchProvider = Depends(get_provider),
) -> AuthSession:
    if body.locale is not None and body.locale not in SUPPORTED_LOCALES:
        raise PreferenceValidationError.for_field(
            "locale", "This language is not available", "unsupported_locale"
        )
    if body.default_region_id is not None:
        # The same answer for "does not exist" and "not yours" (D-024).
        allowed = await provider.list_regions(listing_scope_for(auth.user))
        if body.default_region_id not in {region.id for region in allowed}:
            raise PreferenceValidationError.for_field(
                "default_region_id", "Unknown region", "unknown_region"
            )

    user = await db.get(AdminUserRow, auth.user.id)
    assert user is not None  # the session's user was just loaded
    if body.default_region_id is not None:
        user.default_region_id = body.default_region_id
    if body.locale is not None:
        user.locale = body.locale
    await db.commit()
    return AuthSession(
        user=_me(CurrentUser.from_row(user, auth.user.permissions)), csrf_token=auth.csrf_token
    )


@router.post(
    "/me/password",
    response_model=AuthSession,
    summary="Change your own password",
)
async def change_my_password(
    body: PasswordChangeIn,
    auth: Authenticated = Depends(get_authenticated_for_password_change),
    db: AsyncSession = Depends(get_session),
) -> AuthSession:
    """Needs the current password; ends your other sessions (FR-USER-02)."""
    now = utcnow()
    user = await db.get(AdminUserRow, auth.user.id)
    assert user is not None  # the session's user was just loaded
    if not verify_password(user.password_hash, body.current_password):
        _record_failure(user, now)
        if user.locked_until is not None and user.locked_until > now:
            await end_user_sessions(db, user.id)
        await db.commit()
        logger.info("password_change_failed", extra={"target_user_id": user.id})
        raise PreferenceValidationError.for_field(
            "current_password", "The current password is not correct", "wrong_password"
        )
    if body.new_password == body.current_password:
        raise PreferenceValidationError.for_field(
            "new_password", "Choose a password different from the current one", "same_password"
        )

    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    _clear_failures(user)
    await end_user_sessions(db, user.id, keep_session_id=auth.session_id)
    await write_audit(
        db,
        action=AuditAction.PASSWORD_CHANGE,
        entity="admin_user",
        entity_id=user.id,
        actor_user_id=user.id,
    )
    await db.commit()
    logger.info("password_changed", extra={"target_user_id": user.id})
    return AuthSession(
        user=_me(CurrentUser.from_row(user, auth.user.permissions)), csrf_token=auth.csrf_token
    )
