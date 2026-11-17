"""Demo accounts: one per role, passwords from settings, idempotent (FR-AUTH-06)."""

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import verify_password
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.seed import run, seed_accounts
from app.store.models import AdminUserRow

DEMO_LOGINS = {
    "demo.admin": "admin",
    "demo.region": "region",
    "demo.operator": "operator",
    "demo.counselor": "counselor",
}


def _password(role: str) -> str:
    return str(getattr(get_settings(), f"demo_password_{role}").get_secret_value())


async def test_one_account_per_role_with_the_right_scope(
    seeded_database: str, db: AsyncSession
) -> None:
    report = await seed_accounts(db, get_settings())
    await db.commit()

    assert report is not None
    assert (report.created, report.existing) == (4, 0)
    region_id = await region_id_by_code(db, "DJ")
    assert region_id is not None
    operator_id = await operator_id_by_seed_key(db, region_id, "hanbit-transit")
    users = {u.username: u for u in (await db.scalars(select(AdminUserRow))).all()}

    assert {name: u.role for name, u in users.items()} == DEMO_LOGINS
    assert users["demo.admin"].region_ids == []  # admins may use every region
    for name in ("demo.region", "demo.operator", "demo.counselor"):
        assert users[name].region_ids == [region_id]
    assert all(u.default_region_id == region_id for u in users.values())
    assert users["demo.operator"].affiliation_operator_id == operator_id
    assert all(u.affiliation_operator_id is None for n, u in users.items() if n != "demo.operator")
    for name, role in DEMO_LOGINS.items():
        assert users[name].password_hash.startswith("$argon2id$")
        assert verify_password(users[name].password_hash, _password(role))


async def test_seeding_again_changes_nothing(seeded_database: str, db: AsyncSession) -> None:
    await seed_accounts(db, get_settings())
    await db.commit()
    admin = await db.scalar(select(AdminUserRow).where(AdminUserRow.username == "demo.admin"))
    assert admin is not None
    admin.display_name = "Edited In Console"
    await db.commit()

    report = await seed_accounts(db, get_settings())
    await db.commit()

    assert report is not None
    assert (report.created, report.existing) == (0, 4)
    await db.refresh(admin)
    assert admin.display_name == "Edited In Console"


async def test_no_accounts_without_the_demo_region(db: AsyncSession) -> None:
    assert await seed_accounts(db, get_settings()) is None


@pytest.mark.parametrize(("username", "role"), DEMO_LOGINS.items())
async def test_every_demo_account_can_log_in(
    seeded_database: str, db: AsyncSession, client: httpx.AsyncClient, username: str, role: str
) -> None:
    await seed_accounts(db, get_settings())
    await db.commit()

    response = await client.post(
        "/api/v1/auth/login", json={"username": username, "password": _password(role)}
    )

    assert response.status_code == 200
    assert response.json()["user"]["role"] == role


async def test_seed_command_creates_accounts_and_never_prints_passwords(
    database_url: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert await run() == 0
    first = capsys.readouterr().out
    assert await run() == 0
    second = capsys.readouterr().out

    assert "  admin_users              4         0" in first
    assert "  admin_users              0         4" in second
    assert "usernames: demo.admin, demo.region, demo.operator, demo.counselor" in first
    for role in DEMO_LOGINS.values():
        assert _password(role) not in first + second
