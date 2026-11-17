"""Accounts (requirements 8.10, FR-USER-01/02; requirements 8.1: administrators only, V E).

    GET   /accounts        accounts.view    role, is_active, region (accounts that may work
                                            there; admins work everywhere), q + q_field
                                            (username | display_name), sort username |
                                            display_name | role | created_at | last_login_at
    GET   /accounts/{id}   accounts.view
    POST  /accounts        accounts.create  201; a temporary password the user must change at
                                            first login
    PATCH /accounts/{id}   accounts.edit    only the fields sent change
    POST  /accounts/{id}/deactivate      accounts.edit  ends the account's sessions at once
    POST  /accounts/{id}/activate        accounts.edit
    POST  /accounts/{id}/reset-password  accounts.edit  a temporary password; ends the
                                                        account's sessions and any lock

The permission editor (GET/PUT /accounts/{id}/permissions) is in account_permissions.py;
changing an account's role here clears its own permission settings.

Accounts are console data (requirements 4.1), the same whichever provider runs; regions and
operators are checked with the provider. Accounts are not region-scoped: there is no
region_id parameter. Rules for role, regions and operator: see AccountDetails. Nobody
changes their own role or deactivates or resets their own account (your own password is
changed with POST /auth/me/password), and the last active administrator stays an active
admin (409), so the console always has someone who can manage accounts. Accounts are
deactivated, never deleted, so the audit log keeps pointing at them.

Passwords never appear in a response, the audit log or the application log. The audit
log keeps changed fields with the username and display name redacted (NFR-PRIV-02).
"""

from collections.abc import Iterable
from http import HTTPStatus

from fastapi import APIRouter, Depends
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.api.listing import list_params, with_filters
from app.core.config import SUPPORTED_LOCALES
from app.core.db import get_session, utcnow
from app.core.errors import AppError
from app.core.permissions import Action, CurrentUser, Module
from app.core.security import hash_password
from app.providers.base import DispatchProvider
from app.providers.errors import NotFoundError
from app.providers.factory import get_provider
from app.schemas.accounts import (
    AccountDetails,
    AccountIn,
    AccountUpdate,
    AdminAccount,
    PasswordResetIn,
)
from app.schemas.enums import AuditAction, Role
from app.schemas.problem import FieldError
from app.schemas.query import Page, Query, RegionScope
from app.store.admin_accounts import (
    ACCOUNT_SEARCH_FIELDS,
    ACCOUNT_SORT_FIELDS,
    account_values,
    count_active_admins,
    create_account,
    get_account,
    is_locked,
    list_accounts,
    username_taken,
)
from app.store.audit import write_audit
from app.store.models import AdminUserRow
from app.store.permission_grants import clear_user_grants, users_with_grants
from app.store.sessions import end_user_sessions

router = APIRouter(tags=["accounts"])

AUDIT_ENTITY = "admin_user"
AUDIT_REDACT = ("username", "display_name")
DETAIL_FIELDS = set(AccountDetails.model_fields)


class AccountValidationError(AppError):
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    slug = "validation"
    title = "Validation failed"


class AccountConflictError(AppError):
    """The change would lock administrators out (own role, last active admin)."""

    status = HTTPStatus.CONFLICT
    slug = "account-conflict"
    title = "This change is not allowed for this account"


def _error(field: str, message: str, code: str, **params: str | int | float | bool) -> FieldError:
    return FieldError(field=field, message=message, code=code, params=params or None)


async def _check_details(provider: DispatchProvider, details: AccountDetails) -> None:
    """Role, regions, operator and language fit together and exist (422 with field errors)."""
    errors: list[FieldError] = []
    if details.locale not in SUPPORTED_LOCALES:
        allowed = ", ".join(SUPPORTED_LOCALES)
        errors.append(_error("locale", f"Use one of: {allowed}", "enum", allowed=allowed))

    regions = details.region_ids
    if details.role == Role.ADMIN:
        if regions:
            errors.append(_error("region_ids", "Admins work in every region", "admin_regions"))
    elif not regions:
        errors.append(_error("region_ids", "Choose at least one region", "missing"))
    elif details.role == Role.OPERATOR and len(regions) != 1:
        errors.append(_error("region_ids", "Choose the operator's region only", "one_region"))
    else:
        known = {
            region.id
            for region in await provider.list_regions(
                RegionScope(region_ids=frozenset(), all_regions=True)
            )
        }
        if any(region_id not in known for region_id in regions):
            errors.append(_error("region_ids", "Unknown region", "unknown_region"))

    operator_id = details.affiliation_operator_id
    if details.role != Role.OPERATOR:
        if operator_id is not None:
            errors.append(
                _error("affiliation_operator_id", "Only operator accounts", "operator_not_allowed")
            )
    elif operator_id is None:
        errors.append(_error("affiliation_operator_id", "Choose the operator", "missing"))
    elif not errors and await _operator_name(provider, operator_id, regions) is None:
        errors.append(_error("affiliation_operator_id", "Unknown operator", "unknown_operator"))

    if errors:
        raise AccountValidationError(errors=errors)


async def _operator_name(
    provider: DispatchProvider, operator_id: str, region_ids: Iterable[str]
) -> str | None:
    """The operator's name in the account's region, or None if it is not there."""
    for region_id in region_ids:
        try:
            operator = await provider.get_operator(
                RegionScope(region_ids=frozenset({region_id})), operator_id
            )
        except NotFoundError:
            continue
        return operator.name
    return None


async def _shown(
    db: AsyncSession, provider: DispatchProvider, rows: list[AdminUserRow]
) -> list[AdminAccount]:
    """Rows as the API answers them, with operator names (each operator looked up once)."""
    names: dict[str, str | None] = {}
    custom = await users_with_grants(db, (row.id for row in rows))
    now = utcnow()
    accounts = []
    for row in rows:
        operator_id = row.affiliation_operator_id
        if operator_id is not None and operator_id not in names:
            names[operator_id] = await _operator_name(provider, operator_id, row.region_ids or [])
        accounts.append(
            AdminAccount(
                id=row.id,
                username=row.username,
                display_name=row.display_name,
                role=Role(row.role),
                affiliation_operator_id=operator_id,
                affiliation_operator_name=names.get(operator_id) if operator_id else None,
                region_ids=list(row.region_ids or []),
                default_region_id=row.default_region_id,
                locale=row.locale,
                is_active=row.is_active,
                must_change_password=row.must_change_password,
                is_locked=is_locked(row, now),
                custom_permissions=row.id in custom,
                last_login_at=row.last_login_at,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
        )
    return accounts


async def guard_admin_role(db: AsyncSession, user: CurrentUser, row: AdminUserRow) -> None:
    """409 when the change would take the admin role from yourself or the last active admin."""
    if row.id == user.id:
        raise AccountConflictError("You cannot change your own role or deactivate yourself")
    if row.role == Role.ADMIN and row.is_active and await count_active_admins(db) <= 1:
        raise AccountConflictError("The last active administrator must stay an active admin")


# ---------------------------------------------------------------- reads


@router.get("/accounts", response_model=Page[AdminAccount], summary="Admin accounts")
async def list_admin_accounts(
    role: Role | None = None,
    is_active: bool | None = None,
    region: str | None = None,
    user: CurrentUser = Depends(require_permission(Module.ACCOUNTS, Action.VIEW)),
    query: Query = Depends(
        list_params(sort_fields=ACCOUNT_SORT_FIELDS, q_fields=ACCOUNT_SEARCH_FIELDS)
    ),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> Page[AdminAccount]:
    """Newest registration first; with the total count (FR-USER-01)."""
    filtered = with_filters(query, role=role, is_active=is_active, region=region)
    rows, total = await list_accounts(db, filtered)
    return Page(
        items=await _shown(db, provider, rows),
        total=total,
        page=query.page,
        page_size=query.page_size,
    )


@router.get("/accounts/{account_id}", response_model=AdminAccount, summary="One account")
async def get_admin_account(
    account_id: str,
    user: CurrentUser = Depends(require_permission(Module.ACCOUNTS, Action.VIEW)),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> AdminAccount:
    return (await _shown(db, provider, [await get_account(db, account_id)]))[0]


# ---------------------------------------------------------------- writes


@router.post(
    "/accounts",
    response_model=AdminAccount,
    status_code=HTTPStatus.CREATED,
    summary="Register an account",
)
async def create_admin_account(
    body: AccountIn,
    user: CurrentUser = Depends(require_permission(Module.ACCOUNTS, Action.CREATE)),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> AdminAccount:
    """Active, and must change the temporary password at first login."""
    await _check_details(provider, body)
    if await username_taken(db, body.username):
        raise AccountValidationError(
            errors=[_error("username", "This username is taken", "username_taken")]
        )
    row = await create_account(
        db,
        username=body.username,
        password=body.password,
        display_name=body.display_name,
        role=body.role,
        operator_id=body.affiliation_operator_id,
        region_ids=body.region_ids,
        locale=body.locale,
    )
    await write_audit(
        db,
        action=AuditAction.CREATE,
        entity=AUDIT_ENTITY,
        entity_id=row.id,
        actor_user_id=user.id,
        after=account_values(row),
        redact=AUDIT_REDACT,
    )
    await db.commit()
    return (await _shown(db, provider, [row]))[0]


@router.patch("/accounts/{account_id}", response_model=AdminAccount, summary="Edit an account")
async def update_admin_account(
    account_id: str,
    body: AccountUpdate,
    user: CurrentUser = Depends(require_permission(Module.ACCOUNTS, Action.EDIT)),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> AdminAccount:
    """Fields left out keep their value; the result is checked like a new account.

    A new role starts from its own defaults: the account's own permission settings go.
    """
    row = await get_account(db, account_id)
    before = account_values(row)
    try:
        merged = AccountDetails.model_validate(
            {
                **{field: before[field] for field in DETAIL_FIELDS},
                **body.model_dump(exclude_unset=True),
            }
        )
    except ValidationError as exc:  # same 422 field errors as a bad request body
        raise RequestValidationError(exc.errors()) from exc
    role_changed = merged.role != row.role
    if role_changed:
        await guard_admin_role(db, user, row)
    await _check_details(provider, merged)

    row.display_name = merged.display_name
    row.role = merged.role.value
    row.affiliation_operator_id = merged.affiliation_operator_id
    row.region_ids = merged.region_ids
    row.locale = merged.locale
    if merged.region_ids and row.default_region_id not in merged.region_ids:
        row.default_region_id = merged.region_ids[0]

    after = account_values(row)
    if role_changed:
        cleared = await clear_user_grants(db, row.id)
        if cleared:
            before["permissions"], after["permissions"] = cleared, {}
    if after != before:
        await write_audit(
            db,
            action=AuditAction.UPDATE,
            entity=AUDIT_ENTITY,
            entity_id=row.id,
            actor_user_id=user.id,
            before=before,
            after=after,
            redact=AUDIT_REDACT,
        )
    await db.commit()
    return (await _shown(db, provider, [row]))[0]


async def _set_active(
    db: AsyncSession, provider: DispatchProvider, user: CurrentUser, row: AdminUserRow, active: bool
) -> AdminAccount:
    """Activate or deactivate; audited as a status change only when it changes."""
    if row.is_active != active:
        row.is_active = active
        if not active:
            await end_user_sessions(db, row.id)  # also closes its live streams (next ping)
        await write_audit(
            db,
            action=AuditAction.STATUS_CHANGE,
            entity=AUDIT_ENTITY,
            entity_id=row.id,
            actor_user_id=user.id,
            before={"is_active": not active},
            after={"is_active": active},
        )
        await db.commit()
    return (await _shown(db, provider, [row]))[0]


@router.post(
    "/accounts/{account_id}/deactivate",
    response_model=AdminAccount,
    summary="Deactivate an account",
)
async def deactivate_admin_account(
    account_id: str,
    user: CurrentUser = Depends(require_permission(Module.ACCOUNTS, Action.EDIT)),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> AdminAccount:
    """The account can no longer log in, and its open sessions end at once."""
    row = await get_account(db, account_id)
    if row.is_active:
        await guard_admin_role(db, user, row)
    return await _set_active(db, provider, user, row, active=False)


@router.post(
    "/accounts/{account_id}/activate",
    response_model=AdminAccount,
    summary="Activate an account",
)
async def activate_admin_account(
    account_id: str,
    user: CurrentUser = Depends(require_permission(Module.ACCOUNTS, Action.EDIT)),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> AdminAccount:
    return await _set_active(db, provider, user, await get_account(db, account_id), active=True)


@router.post(
    "/accounts/{account_id}/reset-password",
    response_model=AdminAccount,
    summary="Reset an account's password",
)
async def reset_admin_account_password(
    account_id: str,
    body: PasswordResetIn,
    user: CurrentUser = Depends(require_permission(Module.ACCOUNTS, Action.EDIT)),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> AdminAccount:
    """A temporary password the user must change at the next login (FR-USER-02).

    Also lifts a lock from failed logins and ends the account's sessions. Not for your own
    account: that is POST /auth/me/password, which asks for the current password.
    """
    row = await get_account(db, account_id)
    if row.id == user.id:
        raise AccountConflictError("Change your own password under your user menu")
    row.password_hash = hash_password(body.password)
    row.must_change_password = True
    row.failed_login_count = 0
    row.first_failed_login_at = None
    row.locked_until = None
    await end_user_sessions(db, row.id)
    await write_audit(
        db,
        action=AuditAction.PASSWORD_RESET,
        entity=AUDIT_ENTITY,
        entity_id=row.id,
        actor_user_id=user.id,
        after={"must_change_password": True},
    )
    await db.commit()
    return (await _shown(db, provider, [row]))[0]
