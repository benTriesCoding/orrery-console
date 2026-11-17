"""Audit log helper and the login/logout entries (requirements 7.1, NFR-PRIV-02)."""

from datetime import UTC, datetime

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CSRF_HEADER
from app.schemas.enums import AuditAction, VehicleStatus
from app.store.audit import REDACTED, audit_changes, write_audit
from app.store.models import AuditLogRow
from tests.factories import TEST_PASSWORD, api_login, create_user

BEFORE = {
    "plate_number": "00가0001",
    "capacity": 15,
    "status": VehicleStatus.ACTIVE,
    "updated_at": datetime(2026, 10, 1, tzinfo=UTC),
}
AFTER = {
    "plate_number": "00가0001",
    "capacity": 12,
    "status": VehicleStatus.MAINTENANCE,
    "updated_at": datetime(2026, 10, 8, tzinfo=UTC),
}


async def _entries(db: AsyncSession) -> list[AuditLogRow]:
    return list((await db.scalars(select(AuditLogRow).order_by(AuditLogRow.ts))).all())


# ---------------------------------------------------------------- what gets stored


def test_update_stores_only_changed_fields_as_json() -> None:
    before, after = audit_changes(BEFORE, AFTER)

    assert before == {"capacity": 15, "status": "active"}
    assert after == {"capacity": 12, "status": "maintenance"}


def test_create_and_delete_store_one_side() -> None:
    assert audit_changes(None, AFTER) == (
        None,
        {"plate_number": "00가0001", "capacity": 12, "status": "maintenance"},
    )
    before, after = audit_changes(BEFORE, None)
    assert after is None
    assert before is not None and "updated_at" not in before


def test_secrets_and_contact_data_are_never_stored() -> None:
    before, after = audit_changes(
        {"name": "Kim", "phone": "010-0000-0001", "email": "a@example.com", "password_hash": "x"},
        {"name": "Lee", "phone": "010-0000-0002", "email": "b@example.com", "password_hash": "y"},
        redact={"name"},
    )

    assert before == dict.fromkeys(("name", "phone", "email", "password_hash"), REDACTED)
    assert after == before  # the change is visible, the values are not


def test_unchanged_redacted_fields_are_left_out() -> None:
    before, after = audit_changes({"phone": "010", "capacity": 1}, {"phone": "010", "capacity": 2})

    assert before == {"capacity": 1}
    assert after == {"capacity": 2}


# ---------------------------------------------------------------- write_audit


async def test_write_audit_adds_a_row_in_the_callers_transaction(db: AsyncSession) -> None:
    await write_audit(
        db,
        action=AuditAction.STATUS_CHANGE,
        entity="vehicle",
        entity_id="v1",
        actor_user_id="u1",
        region_id="r1",
        before=BEFORE,
        after=AFTER,
    )
    await db.commit()

    (row,) = await _entries(db)
    assert (row.action, row.entity, row.entity_id) == ("status_change", "vehicle", "v1")
    assert (row.actor_user_id, row.region_id) == ("u1", "r1")
    assert row.after == {"capacity": 12, "status": "maintenance"}
    assert row.ts.tzinfo is not None


async def test_a_rolled_back_change_leaves_no_audit_entry(db: AsyncSession) -> None:
    await write_audit(
        db, action=AuditAction.CREATE, entity="vehicle", entity_id="v1", actor_user_id="u1"
    )
    await db.rollback()

    assert await db.scalar(select(func.count()).select_from(AuditLogRow)) == 0


async def test_pii_reveal_records_field_names_only(db: AsyncSession) -> None:
    await write_audit(
        db,
        action=AuditAction.PII_REVEAL,
        entity="passenger",
        entity_id="p1",
        actor_user_id="u1",
        region_id="r1",
        after={"fields": ["phone", "email"]},
    )
    await db.commit()

    (row,) = await _entries(db)
    assert row.action == "pii_reveal"
    assert row.after == {"fields": ["phone", "email"]}


# ---------------------------------------------------------------- login and logout


async def test_login_and_logout_are_audited(db: AsyncSession, client: httpx.AsyncClient) -> None:
    user = await create_user(db, username="audit.user", role="region")

    csrf = await api_login(client, "audit.user")
    await client.post("/api/v1/auth/logout", headers={CSRF_HEADER: csrf})

    entries = await _entries(db)
    assert [(e.action, e.entity, e.entity_id, e.actor_user_id) for e in entries] == [
        ("login", "admin_user", user.id, user.id),
        ("logout", "admin_user", user.id, user.id),
    ]
    assert all(e.before is None and e.after is None for e in entries)


async def test_failed_login_is_not_audited(db: AsyncSession, client: httpx.AsyncClient) -> None:
    await create_user(db, username="audit.user", role="region")

    response = await client.post(
        "/api/v1/auth/login", json={"username": "audit.user", "password": TEST_PASSWORD + "x"}
    )

    assert response.status_code == 401
    assert await _entries(db) == []
