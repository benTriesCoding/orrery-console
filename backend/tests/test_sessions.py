"""Server-side sessions: create, look up, idle expiry, logout (FR-AUTH-03)."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import new_id, utcnow
from app.core.security import hash_password, hash_token
from app.store.models import AdminSessionRow, AdminUserRow
from app.store.sessions import (
    create_session,
    end_session,
    get_active_session,
    idle_timeout,
    purge_expired_sessions,
)


async def _add_user(db: AsyncSession) -> str:
    user = AdminUserRow(
        id=new_id(),
        username="session.tester",
        display_name="Session Tester",
        role="admin",
        password_hash=hash_password("session-test-pw"),
    )
    db.add(user)
    await db.flush()
    return user.id


async def _session_count(db: AsyncSession) -> int:
    return int(await db.scalar(select(func.count()).select_from(AdminSessionRow)) or 0)


async def test_only_the_token_hash_is_stored(db: AsyncSession) -> None:
    new = await create_session(db, await _add_user(db))
    await db.commit()

    row = await db.scalar(select(AdminSessionRow))
    assert row is not None
    assert row.token_hash == hash_token(new.token)
    assert new.token not in (row.token_hash, row.csrf_token)
    assert row.csrf_token == new.csrf_token


async def test_lookup_finds_live_session_and_rejects_unknown(db: AsyncSession) -> None:
    new = await create_session(db, await _add_user(db))

    assert (await get_active_session(db, new.token)) is not None
    assert (await get_active_session(db, "wrong-token")) is None
    assert (await get_active_session(db, None)) is None


async def test_session_expires_after_idle_limit(db: AsyncSession) -> None:
    started = utcnow()
    new = await create_session(db, await _add_user(db), now=started)

    just_before = started + idle_timeout() - timedelta(seconds=1)
    assert (await get_active_session(db, new.token, now=just_before)) is not None

    # The lookup above counted as activity, so the idle clock restarted there.
    expired_at = just_before + idle_timeout()
    assert (await get_active_session(db, new.token, now=expired_at)) is None
    assert await _session_count(db) == 0  # the expired row was deleted


async def test_activity_is_saved_at_most_once_a_minute(db: AsyncSession) -> None:
    started = utcnow()
    new = await create_session(db, await _add_user(db), now=started)

    row = await get_active_session(db, new.token, now=started + timedelta(seconds=30))
    assert row is not None
    assert row.last_seen_at == started

    later = started + timedelta(minutes=2)
    row = await get_active_session(db, new.token, now=later)
    assert row is not None
    assert row.last_seen_at == later


async def test_logout_invalidates_the_session(db: AsyncSession) -> None:
    new = await create_session(db, await _add_user(db))

    assert await end_session(db, new.token)
    assert (await get_active_session(db, new.token)) is None
    assert not await end_session(db, new.token)


async def test_purge_removes_only_expired_sessions(db: AsyncSession) -> None:
    now = utcnow()
    user_id = await _add_user(db)
    await create_session(db, user_id, now=now - idle_timeout() - timedelta(minutes=1))
    fresh = await create_session(db, user_id, now=now)

    await purge_expired_sessions(db, now=now)

    assert await _session_count(db) == 1
    assert (await get_active_session(db, fresh.token, now=now)) is not None
