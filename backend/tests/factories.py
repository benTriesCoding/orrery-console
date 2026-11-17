"""Helpers that create test accounts and log them in (directly or through the API).

Values are invented test data (C-2). Passwords here are test-only.
"""

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import new_id
from app.core.security import hash_password
from app.store.models import AdminUserRow
from app.store.sessions import create_session

TEST_PASSWORD = "test-only-password-1"


async def create_user(
    db: AsyncSession,
    *,
    username: str,
    role: str,
    region_ids: list[str] | None = None,
    operator_id: str | None = None,
    default_region_id: str | None = None,
    is_active: bool = True,
    password: str = TEST_PASSWORD,
) -> AdminUserRow:
    """Insert an account and commit, so the app (a separate database session) can see it."""
    user = AdminUserRow(
        id=new_id(),
        username=username,
        display_name=username.replace(".", " ").title(),
        role=role,
        region_ids=region_ids or [],
        affiliation_operator_id=operator_id,
        default_region_id=default_region_id,
        is_active=is_active,
        password_hash=hash_password(password),
    )
    db.add(user)
    await db.commit()
    return user


async def login_token(db: AsyncSession, user_id: str) -> str:
    """Create a session for the user and return the cookie token."""
    new = await create_session(db, user_id)
    await db.commit()
    return new.token


async def api_login(client: httpx.AsyncClient, username: str, password: str = TEST_PASSWORD) -> str:
    """Log in through POST /auth/login (the client keeps the cookie); returns the CSRF token."""
    response = await client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return str(response.json()["csrf_token"])
