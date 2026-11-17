"""The permission editor (requirements 8.10, FR-USER-03): one account's module × action grid.

    GET /accounts/{id}/permissions   accounts.view   every module: the actions it can have,
                                                     the role's defaults, the account's
                                                     actions now, and whether they are its own
    PUT /accounts/{id}/permissions   accounts.edit   the account's own settings, replacing all
                                                     earlier ones; answers the new grid

An account's own setting for a module replaces its role's actions on that module (see
app/core/permissions.py); a module sent with exactly the role's defaults follows the role
again, so no row is stored for it. Every module except pii needs view before any other
action; pii has only reveal. Nobody changes their own permissions (409), so whoever edits
permissions always keeps accounts.edit and the console always keeps someone who can manage
accounts. The change applies from the account's next request (a live map stream already
open keeps running until it reconnects). Changing an account's role clears its own
settings (PATCH /accounts/{id}).
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.api.v1.accounts import AUDIT_ENTITY, AccountConflictError, AccountValidationError
from app.core.db import get_session
from app.core.permissions import MODULE_ACTIONS, Action, CurrentUser, Module, module_actions
from app.schemas.enums import AuditAction, Role
from app.schemas.permissions import AccountPermissions, ModulePermissions, PermissionsIn
from app.schemas.problem import FieldError
from app.store.admin_accounts import get_account
from app.store.audit import write_audit
from app.store.models import AdminUserRow
from app.store.permission_grants import (
    overrides_of,
    replace_user_grants,
    role_grants,
    user_grants,
)

router = APIRouter(tags=["accounts"])


def _ordered(actions: frozenset[Action]) -> list[Action]:
    return [action for action in Action if action in actions]


async def _grid(db: AsyncSession, row: AdminUserRow) -> AccountPermissions:
    role = Role(row.role)
    by_role = await role_grants(db, role)
    own = await user_grants(db, row.id)
    defaults = module_actions(role, by_role)
    actions = module_actions(role, [*by_role, *own])
    custom = {grant.module for grant in own}
    return AccountPermissions(
        account_id=row.id,
        role=role,
        modules=[
            ModulePermissions(
                module=module,
                available=_ordered(available),
                defaults=_ordered(defaults[module]),
                actions=_ordered(actions[module]),
                custom=module.value in custom,
            )
            for module, available in MODULE_ACTIONS.items()
        ],
    )


def _check(body: PermissionsIn) -> None:
    """Each module once, only actions it can have, and view before anything else (422)."""
    errors: list[FieldError] = []
    seen: set[Module] = set()
    for index, grant in enumerate(body.modules):
        field = f"modules.{index}"
        actions = set(grant.actions)
        if grant.module in seen:
            errors.append(
                FieldError(
                    field=f"{field}.module",
                    message="This module is listed twice",
                    code="module_twice",
                    params={"module": grant.module.value},
                )
            )
        seen.add(grant.module)
        extra = actions - MODULE_ACTIONS[grant.module]
        if extra:
            errors.append(
                FieldError(
                    field=f"{field}.actions",
                    message="This module cannot have these actions: "
                    + ", ".join(action.value for action in _ordered(frozenset(extra))),
                    code="action_not_available",
                    params={"module": grant.module.value},
                )
            )
        elif actions and Action.VIEW in MODULE_ACTIONS[grant.module] and Action.VIEW not in actions:
            errors.append(
                FieldError(
                    field=f"{field}.actions",
                    message="Every other action needs view",
                    code="needs_view",
                    params={"module": grant.module.value},
                )
            )
    if errors:
        raise AccountValidationError(errors=errors)


@router.get(
    "/accounts/{account_id}/permissions",
    response_model=AccountPermissions,
    summary="An account's permissions",
)
async def get_account_permissions(
    account_id: str,
    user: CurrentUser = Depends(require_permission(Module.ACCOUNTS, Action.VIEW)),
    db: AsyncSession = Depends(get_session),
) -> AccountPermissions:
    return await _grid(db, await get_account(db, account_id))


@router.put(
    "/accounts/{account_id}/permissions",
    response_model=AccountPermissions,
    summary="Set an account's permissions",
)
async def set_account_permissions(
    account_id: str,
    body: PermissionsIn,
    user: CurrentUser = Depends(require_permission(Module.ACCOUNTS, Action.EDIT)),
    db: AsyncSession = Depends(get_session),
) -> AccountPermissions:
    """Audited as an update of the account with its own settings before and after."""
    row = await get_account(db, account_id)
    if row.id == user.id:
        raise AccountConflictError("You cannot change your own permissions")
    _check(body)

    role = Role(row.role)
    defaults = module_actions(role, await role_grants(db, role))
    overrides = {
        grant.module: frozenset(grant.actions)
        for grant in body.modules
        if frozenset(grant.actions) != defaults[grant.module]
    }
    before = overrides_of(await user_grants(db, row.id))
    await replace_user_grants(db, row.id, overrides)
    after = overrides_of(await user_grants(db, row.id))
    if after != before:
        await write_audit(
            db,
            action=AuditAction.UPDATE,
            entity=AUDIT_ENTITY,
            entity_id=row.id,
            actor_user_id=user.id,
            before={"permissions": before},
            after={"permissions": after},
        )
    await db.commit()
    return await _grid(db, row)
