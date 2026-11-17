"""Server-side login sessions (FR-AUTH-03, NFR-SEC-02).

One row in admin_sessions per logged-in browser. The cookie carries a random
token; the row stores only its hash (app/core/security.py). A session ends when:
- the user logs out: the row is deleted, so the cookie stops working at once;
- it has not been used for SESSION_IDLE_HOURS (8 by default): it is deleted the
  next time it is presented, and expired rows are swept at every login;
- the account is deactivated or its password is reset or changed: all its sessions are
  deleted (a password change keeps the session it was made in).

These functions never commit; the caller commits once per request.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import new_id, utcnow
from app.core.security import hash_token, new_token
from app.store.models import AdminSessionRow, AdminUserRow

# Saving last_seen_at on every request would cost one database write per request.
# Once a minute is precise enough for an idle limit measured in hours.
TOUCH_INTERVAL = timedelta(minutes=1)


@dataclass(frozen=True)
class NewSession:
    token: str  # goes into the cookie; never stored or logged
    csrf_token: str  # returned to the client for the X-CSRF-Token header
    row: AdminSessionRow


def idle_timeout() -> timedelta:
    return timedelta(hours=get_settings().session_idle_hours)


async def create_session(
    db: AsyncSession, user_id: str, *, now: datetime | None = None
) -> NewSession:
    now = now or utcnow()
    token = new_token()
    row = AdminSessionRow(
        id=new_id(),
        token_hash=hash_token(token),
        user_id=user_id,
        csrf_token=new_token(),
        created_at=now,
        last_seen_at=now,
    )
    db.add(row)
    await db.flush()
    return NewSession(token=token, csrf_token=row.csrf_token, row=row)


async def get_active_session(
    db: AsyncSession, token: str | None, *, now: datetime | None = None
) -> AdminSessionRow | None:
    """The live session for a cookie token, or None (unknown, logged out or expired)."""
    if not token:
        return None
    now = now or utcnow()
    row = await db.scalar(
        select(AdminSessionRow).where(AdminSessionRow.token_hash == hash_token(token))
    )
    if row is None:
        return None
    if now - row.last_seen_at >= idle_timeout():
        await db.delete(row)
        await db.flush()
        return None
    if now - row.last_seen_at >= TOUCH_INTERVAL:
        row.last_seen_at = now
        await db.flush()
    return row


async def session_is_active(
    db: AsyncSession, session_id: str, *, now: datetime | None = None
) -> bool:
    """Read-only check that a session still exists, is not idle-expired and its user is active.

    Used by the live WebSocket every ping: a logout or deactivation ends the stream,
    but an open dashboard does not count as activity (it never touches last_seen_at).
    """
    now = now or utcnow()
    row = await db.scalar(
        select(AdminSessionRow)
        .join(AdminUserRow, AdminUserRow.id == AdminSessionRow.user_id)
        .where(AdminSessionRow.id == session_id, AdminUserRow.is_active.is_(True))
    )
    return row is not None and now - row.last_seen_at < idle_timeout()


async def end_session(db: AsyncSession, token: str | None) -> bool:
    """Delete the session for a cookie token (logout). True if one existed."""
    if not token:
        return False
    row = await db.scalar(
        select(AdminSessionRow).where(AdminSessionRow.token_hash == hash_token(token))
    )
    if row is None:
        return False
    await db.delete(row)
    await db.flush()
    return True


async def end_user_sessions(
    db: AsyncSession, user_id: str, *, keep_session_id: str | None = None
) -> None:
    """End every session of a user (deactivation, password reset or change), except one."""
    statement = delete(AdminSessionRow).where(AdminSessionRow.user_id == user_id)
    if keep_session_id is not None:
        statement = statement.where(AdminSessionRow.id != keep_session_id)
    await db.execute(statement)


async def purge_expired_sessions(db: AsyncSession, *, now: datetime | None = None) -> None:
    """Delete every session idle for longer than the limit (called at each login)."""
    cutoff = (now or utcnow()) - idle_timeout()
    await db.execute(delete(AdminSessionRow).where(AdminSessionRow.last_seen_at <= cutoff))
