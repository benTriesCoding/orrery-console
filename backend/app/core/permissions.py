"""Who may do what, and where (requirements 8.1, FR-AUTH-04, FR-AUTH-05).

Three ideas:
1. Permissions are "module.action" strings, e.g. "fleet.edit" or "pii.reveal".
2. Each role has default permissions (the requirements 8.1 matrix below). Rows in the
   permission_grants table can override a module: a role row replaces that
   role's default for the module; a user row replaces it for one user. User
   rows are edited on the Accounts page (FR-USER-03); role rows have no editor.
   MODULE_ACTIONS lists the actions each module can have (the editor's grid).
3. Scope: an admin may work in every region; other roles only in the regions
   listed on their account. Operator accounts also only see their own
   operator's fleet ("own" in the matrix), via RegionScope.operator_id.
   A region outside the user's scope gets the same 404 as a missing one (D-024).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ForbiddenError, RegionRequiredError
from app.providers.errors import NotFoundError
from app.schemas.enums import PermissionAction, PermissionModule, Role
from app.schemas.query import Actor, RegionScope
from app.store.models import AdminUserRow, PermissionGrantRow

Module = PermissionModule
Action = PermissionAction

# Letters as in the requirements 8.1 table: V = view, E = create/edit/delete, X = export.
# R = reveal, used only by the "pii" module (pii.reveal: see full phone and email).
_LETTERS: dict[str, tuple[Action, ...]] = {
    "V": (Action.VIEW,),
    "E": (Action.CREATE, Action.EDIT, Action.DELETE),
    "X": (Action.EXPORT,),
    "R": (Action.REVEAL,),
}

_ROLE_COLUMNS = (Role.ADMIN, Role.REGION, Role.OPERATOR, Role.COUNSELOR)

# fmt: off
_MATRIX: dict[Module, tuple[str, str, str, str]] = {
    #                           admin  region operator counselor
    Module.DASHBOARD:          ("V",   "V",   "V",     "V"),
    Module.OPERATIONS:         ("VEX", "VX",  "VX",    "V"),
    Module.FLEET:              ("VEX", "VX",  "VEX",   "V"),
    Module.APP_CONTENT:        ("VE",  "V",   "",      ""),
    Module.MAP:                ("VEX", "V",   "V",     "V"),
    Module.CUSTOMER_CENTER:    ("VEX", "V",   "",      "VE"),
    Module.ACCOUNTS:           ("VE",  "",    "",      ""),
    Module.PASSENGERS:         ("VEX", "V",   "",      "VE"),
    Module.STATISTICS:         ("VX",  "VX",  "V",     ""),
    Module.ADMINISTRATION:     ("VE",  "V",   "V",     ""),
    Module.PII:                ("R",   "",    "",      ""),
}
# fmt: on


def permission_key(module: Module, action: Action) -> str:
    return f"{module.value}.{action.value}"


def _actions(letters: str) -> frozenset[Action]:
    return frozenset(action for letter in letters for action in _LETTERS[letter])


ROLE_DEFAULTS: dict[Role, dict[Module, frozenset[Action]]] = {
    role: {module: _actions(cells[column]) for module, cells in _MATRIX.items()}
    for column, role in enumerate(_ROLE_COLUMNS)
}


# The actions a module can have: those any role has by default (e.g. statistics has no
# create, pii only reveal). Overrides may only use these.
MODULE_ACTIONS: dict[Module, frozenset[Action]] = {
    module: _actions("".join(cells)) for module, cells in _MATRIX.items()
}


class GrantLike(Protocol):
    """The fields of a permission_grants row that matter here."""

    role: str | None
    user_id: str | None
    module: str
    actions: list[str]


_MODULE_VALUES = frozenset(module.value for module in Module)
_ACTION_VALUES = frozenset(action.value for action in Action)


def module_actions(role: Role, grants: Iterable[GrantLike] = ()) -> dict[Module, frozenset[Action]]:
    """Role defaults, then role overrides, then user overrides (later wins per module)."""
    per_module: dict[Module, frozenset[Action]] = dict(ROLE_DEFAULTS[role])
    ordered = sorted(grants, key=lambda grant: grant.user_id is not None)  # role rows first
    for grant in ordered:
        if grant.module not in _MODULE_VALUES:
            continue  # unknown module (e.g. from a newer version): ignore it
        per_module[Module(grant.module)] = frozenset(
            Action(action) for action in grant.actions if action in _ACTION_VALUES
        )
    return per_module


def effective_permissions(role: Role, grants: Iterable[GrantLike] = ()) -> frozenset[str]:
    """The "module.action" strings of module_actions()."""
    per_module = module_actions(role, grants)
    return frozenset(
        permission_key(module, action)
        for module, actions in per_module.items()
        for action in actions
    )


async def load_permissions(db: AsyncSession, user: AdminUserRow) -> frozenset[str]:
    """Read the user's grant overrides (if any) and combine them with the role defaults."""
    grants = await db.scalars(
        select(PermissionGrantRow).where(
            or_(PermissionGrantRow.role == user.role, PermissionGrantRow.user_id == user.id)
        )
    )
    return effective_permissions(Role(user.role), grants.all())


@dataclass(frozen=True)
class CurrentUser:
    """The logged-in user as the API sees it (built once per request in 2.3)."""

    id: str
    username: str
    display_name: str
    role: Role
    region_ids: tuple[str, ...]
    operator_id: str | None
    default_region_id: str | None
    locale: str
    permissions: frozenset[str]
    must_change_password: bool = False

    @classmethod
    def from_row(cls, row: AdminUserRow, permissions: frozenset[str]) -> "CurrentUser":
        return cls(
            id=row.id,
            username=row.username,
            display_name=row.display_name,
            role=Role(row.role),
            region_ids=tuple(row.region_ids or ()),
            operator_id=row.affiliation_operator_id,
            default_region_id=row.default_region_id,
            locale=row.locale,
            permissions=permissions,
            must_change_password=row.must_change_password,
        )

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN

    @property
    def actor(self) -> Actor:
        return Actor(user_id=self.id, role=self.role)

    def can(self, module: Module, action: Action) -> bool:
        return permission_key(module, action) in self.permissions

    def may_use_region(self, region_id: str) -> bool:
        return self.is_admin or region_id in self.region_ids


def region_scope_for(user: CurrentUser, region_id: str | None) -> RegionScope:
    """The scope for one request, from its region_id query parameter (requirements 7.1).

    No region_id: the user's default region, else their first region.
    A region the user may not use: 404, the same as a region that does not exist.
    """
    target = region_id
    if target is None:
        candidates = [user.default_region_id, *user.region_ids]
        target = next((c for c in candidates if c and user.may_use_region(c)), None)
    if target is None:
        raise RegionRequiredError("Pass region_id; this account has no default region")
    if not user.may_use_region(target):
        raise NotFoundError("region", target)

    operator_id: str | None = None
    if user.role == Role.OPERATOR:
        if not user.operator_id:
            raise ForbiddenError("This operator account has no operator affiliation")
        operator_id = user.operator_id
    return RegionScope(region_ids=frozenset({target}), operator_id=operator_id)


def listing_scope_for(user: CurrentUser) -> RegionScope:
    """The scope for listing regions (GET /regions): admins see all, others their own."""
    if user.is_admin:
        return RegionScope(region_ids=frozenset(), all_regions=True)
    return RegionScope(region_ids=frozenset(user.region_ids), operator_id=user.operator_id)
