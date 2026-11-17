"""Demo accounts: one per role (FR-AUTH-06).

Usernames are invented; passwords come only from .env (DEMO_PASSWORD_*), never
from code. Insert-only and idempotent like the rest of the seed (D-025): an
existing account is never changed, so edits made in the console survive. To
apply new .env passwords, delete the database and seed again.

| username        | role      | regions          | operator        |
| demo.admin      | admin     | all (default DJ) | -               |
| demo.region     | region    | DJ               | -               |
| demo.operator   | operator  | DJ               | Hanbit Transit  |
| demo.counselor  | counselor | DJ               | -               |
"""

from dataclasses import dataclass

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import new_id
from app.core.security import hash_password
from app.schemas.enums import Role
from app.store.models import AdminUserRow

DEMO_REGION_CODE = "DJ"
DEMO_OPERATOR_KEY = "hanbit-transit"


@dataclass(frozen=True)
class DemoAccount:
    username: str
    display_name: str
    role: Role


DEMO_ACCOUNTS = (
    DemoAccount("demo.admin", "Demo Admin", Role.ADMIN),
    DemoAccount("demo.region", "Demo Region Officer", Role.REGION),
    DemoAccount("demo.operator", "Demo Operator Staff", Role.OPERATOR),
    DemoAccount("demo.counselor", "Demo Counselor", Role.COUNSELOR),
)


@dataclass
class AccountsReport:
    created: int = 0
    existing: int = 0


def _demo_password(settings: Settings, role: Role) -> SecretStr:
    return {
        Role.ADMIN: settings.demo_password_admin,
        Role.REGION: settings.demo_password_region,
        Role.OPERATOR: settings.demo_password_operator,
        Role.COUNSELOR: settings.demo_password_counselor,
    }[role]


async def seed_demo_accounts(
    db: AsyncSession, settings: Settings, *, region_id: str, operator_id: str
) -> AccountsReport:
    """Create any missing demo account. The caller commits."""
    report = AccountsReport()
    for account in DEMO_ACCOUNTS:
        exists = await db.scalar(
            select(AdminUserRow.id).where(AdminUserRow.username == account.username)
        )
        if exists is not None:
            report.existing += 1
            continue
        db.add(
            AdminUserRow(
                id=new_id(),
                username=account.username,
                display_name=account.display_name,
                role=account.role.value,
                # Admins may use every region; region_ids lists only where others may work.
                region_ids=[] if account.role == Role.ADMIN else [region_id],
                default_region_id=region_id,
                affiliation_operator_id=operator_id if account.role == Role.OPERATOR else None,
                locale="en",
                password_hash=hash_password(
                    _demo_password(settings, account.role).get_secret_value()
                ),
            )
        )
        report.created += 1
    await db.flush()
    return report
