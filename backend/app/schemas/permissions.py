"""One account's permissions as the permission editor shows them (FR-USER-03).

A grid of modules × actions: for each module, the actions it can have, the account's role
defaults and what the account has now. A module the account has its own setting for is
"custom"; the others follow the role.
"""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.enums import PermissionAction, PermissionModule, Role


def _once_each(actions: list[PermissionAction]) -> list[PermissionAction]:
    """Each action once, in the order of PermissionAction (view, create, edit, ...)."""
    return [action for action in PermissionAction if action in actions]


class ModulePermissions(BaseModel):
    """One row of the grid."""

    module: PermissionModule
    available: list[PermissionAction] = Field(description="The actions this module can have")
    defaults: list[PermissionAction] = Field(description="The role's actions on this module")
    actions: list[PermissionAction] = Field(description="The account's actions now")
    custom: bool = Field(description="True when the account's own setting replaces the role's")


class AccountPermissions(BaseModel):
    """GET and PUT /accounts/{id}/permissions: every module, in the sidebar's order."""

    account_id: str
    role: Role
    modules: list[ModulePermissions]


class ModuleGrantIn(BaseModel):
    """The actions one account gets on one module."""

    model_config = ConfigDict(extra="forbid")

    module: PermissionModule
    actions: list[PermissionAction] = Field(max_length=len(PermissionAction))

    @field_validator("actions")
    @classmethod
    def _ordered(cls, value: list[PermissionAction]) -> list[PermissionAction]:
        return _once_each(value)


class PermissionsIn(BaseModel):
    """PUT /accounts/{id}/permissions: the account's own settings, replacing all earlier ones.

    A module left out, or sent with exactly the role's defaults, follows the role again.
    """

    model_config = ConfigDict(extra="forbid")

    modules: list[ModuleGrantIn] = Field(max_length=len(PermissionModule))
