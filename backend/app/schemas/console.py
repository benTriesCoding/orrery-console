"""Console-owned data: admin users, permission grants, audit log (requirements 4.1, 5.2).

These live in the console store (app/store/), not behind the provider.
"""

from typing import Any, Self

from pydantic import Field, model_validator

from app.schemas.common import LocaleCode, Record, UtcDatetime
from app.schemas.enums import AuditAction, PermissionAction, PermissionModule, Role


class AdminUser(Record):
    """A console account. Global (not region-scoped): region_ids lists where it may work.

    The password hash exists only in the database; it is never part of any API schema.
    """

    username: str = Field(min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=60)
    role: Role
    affiliation_operator_id: str | None = None
    region_ids: list[str] = Field(default_factory=list)
    locale: LocaleCode = "en"
    is_active: bool = True
    last_login_at: UtcDatetime | None = None


class PermissionGrant(Record):
    """Allowed actions on one module, for a role (defaults) or one user (override)."""

    role: Role | None = None
    user_id: str | None = None
    module: PermissionModule
    actions: list[PermissionAction]

    @model_validator(mode="after")
    def _role_xor_user(self) -> Self:
        if (self.role is None) == (self.user_id is None):
            raise ValueError("set exactly one of role or user_id")
        return self


class AuditLog(Record):
    """Who changed what, with before/after copies of the changed fields."""

    region_id: str | None = None
    actor_user_id: str | None = None
    action: AuditAction
    entity: str = Field(max_length=40, examples=["vehicle"])
    entity_id: str | None = None
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    ts: UtcDatetime
