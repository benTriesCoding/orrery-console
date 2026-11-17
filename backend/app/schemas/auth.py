"""Login, logout, "who am I" and personal settings.

Requirements 7.2, FR-AUTH-01..05, FR-SHELL-02/04.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.core.security import PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH
from app.schemas.common import InputModel, LocaleCode
from app.schemas.enums import Role


class LoginIn(BaseModel):
    """Login form. Not an InputModel: passwords must not have spaces trimmed."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=40, examples=["demo.admin"])
    # 128 = PASSWORD_MAX_LENGTH in app/core/security.py; caps hashing work per request.
    password: str = Field(min_length=1, max_length=128)


class Me(BaseModel):
    """The logged-in user: identity, where they may work, and what they may do."""

    id: str
    username: str
    display_name: str
    role: Role
    region_ids: list[str] = Field(description="Regions this account may use (admins: all)")
    default_region_id: str | None
    affiliation_operator_id: str | None = Field(description="Set for operator accounts")
    locale: LocaleCode
    permissions: list[str] = Field(
        description='Sorted "module.action" strings, e.g. "fleet.edit", "pii.reveal"',
        examples=[["dashboard.view", "fleet.view"]],
    )
    must_change_password: bool = Field(
        description="True after an administrator set the password (new account or reset): "
        "every other endpoint answers 403 password-change-required until POST /auth/me/password"
    )


class AuthSession(BaseModel):
    """Returned by login and by GET /auth/me."""

    user: Me
    csrf_token: str = Field(
        description="Send as the X-CSRF-Token header on every POST, PUT, PATCH and DELETE"
    )


class PasswordChangeIn(BaseModel):
    """POST /auth/me/password. Not an InputModel: passwords must not have spaces trimmed."""

    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=PASSWORD_MAX_LENGTH)
    new_password: str = Field(
        min_length=PASSWORD_MIN_LENGTH,
        max_length=PASSWORD_MAX_LENGTH,
        description=f"At least {PASSWORD_MIN_LENGTH} characters, not the current password",
    )


class PreferencesIn(InputModel):
    """Personal settings (FR-SHELL-04). Leave a field out to keep its current value."""

    default_region_id: str | None = Field(
        default=None, description="Region the console opens in; must be one you may use"
    )
    locale: LocaleCode | None = Field(default=None, description="UI language, e.g. en or ko")


MAX_FAVORITES = 50

PageKey = Annotated[str, StringConstraints(pattern=r"^[a-z][A-Za-z0-9]{0,49}$")]
"""A page of the console's navigation (requirements Appendix A), e.g. "vehicles"."""


class Favorites(BaseModel):
    """The pages a user starred in the sidebar, in the order they were starred (FR-SHELL-02)."""

    page_keys: list[str] = Field(examples=[["vehicles", "tripHistory"]])


class FavoritesIn(BaseModel):
    """PUT /auth/me/favorites: the whole new list (an empty list removes every star).

    Keys the console does not know are kept and ignored by the UI, so a page that
    is renamed or removed later does not break anyone's list; a key listed twice is kept once.
    """

    model_config = ConfigDict(extra="forbid")

    page_keys: list[PageKey] = Field(max_length=MAX_FAVORITES)

    @field_validator("page_keys")
    @classmethod
    def _once_each(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))
