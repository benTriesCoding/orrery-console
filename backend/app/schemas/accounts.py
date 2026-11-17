"""Admin accounts as the Accounts page manages them (requirements 8.10, FR-USER-01/02).

Console users are console data (requirements 4.1), stored in admin_users. Passwords are never
returned; request bodies that carry one are not trimmed (like LoginIn), so a password is
checked exactly as typed.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.core.security import PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH
from app.schemas.common import LocaleCode, UtcDatetime
from app.schemas.enums import Role

MAX_ACCOUNT_REGIONS = 50

Username = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z0-9][a-z0-9._-]{2,39}$"),
    Field(
        description="3-40 characters: lowercase letters, digits, '.', '_' and '-'; "
        "starts with a letter or digit. Cannot be changed later.",
        examples=["kim.minji"],
    ),
]
DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
NewPassword = Annotated[
    str,
    Field(
        min_length=PASSWORD_MIN_LENGTH,
        max_length=PASSWORD_MAX_LENGTH,
        description=f"At least {PASSWORD_MIN_LENGTH} characters (NFR-SEC-01)",
    ),
]


class AccountDetails(BaseModel):
    """The fields an administrator sets on an account (create and edit).

    - admin: region_ids empty (admins work in every region), no operator;
    - region and counselor: at least one region, no operator;
    - operator: exactly one region and an operator of that region.
    """

    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName
    role: Role
    affiliation_operator_id: str | None = Field(
        default=None, description="The operator of an operator account; null for other roles"
    )
    region_ids: list[str] = Field(
        default_factory=list,
        max_length=MAX_ACCOUNT_REGIONS,
        description="Regions the account may use; empty for admins (every region)",
    )
    locale: LocaleCode = Field(default="en", description="UI language, en or ko")

    @field_validator("region_ids")
    @classmethod
    def _once_each(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


class AccountIn(AccountDetails):
    """POST /accounts: a new account with a temporary password (changed at first login)."""

    username: Username
    password: NewPassword


class AccountUpdate(BaseModel):
    """PATCH /accounts/{id}: only the fields sent change; the result is checked as a whole."""

    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName | None = None
    role: Role | None = None
    affiliation_operator_id: str | None = None
    region_ids: list[str] | None = Field(default=None, max_length=MAX_ACCOUNT_REGIONS)
    locale: LocaleCode | None = None

    @field_validator("region_ids")
    @classmethod
    def _once_each(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else list(dict.fromkeys(value))


class AdminAccount(BaseModel):
    """One account as the Accounts page shows it (FR-USER-01). Never carries a password."""

    id: str
    username: str
    display_name: str
    role: Role
    affiliation_operator_id: str | None
    affiliation_operator_name: str | None = Field(
        description="The operator's name, or null when the operator cannot be found"
    )
    region_ids: list[str] = Field(description="Empty for admins (every region)")
    default_region_id: str | None
    locale: LocaleCode
    is_active: bool
    must_change_password: bool = Field(description="True until the user sets their own password")
    is_locked: bool = Field(description="Locked for now after failed logins (FR-AUTH-02)")
    custom_permissions: bool = Field(
        description="True when the account has its own permissions for at least one module"
    )
    last_login_at: UtcDatetime | None
    created_at: UtcDatetime = Field(description="Registered")
    updated_at: UtcDatetime


class PasswordResetIn(BaseModel):
    """POST /accounts/{id}/reset-password: a temporary password, changed at the next login."""

    model_config = ConfigDict(extra="forbid")

    password: NewPassword
