"""Permission matrix (requirements 8.1), overrides, and region/operator scope (FR-AUTH-04/05)."""

from dataclasses import dataclass, field

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import new_id
from app.core.errors import ForbiddenError, RegionRequiredError
from app.core.permissions import (
    MODULE_ACTIONS,
    ROLE_DEFAULTS,
    CurrentUser,
    effective_permissions,
    listing_scope_for,
    load_permissions,
    region_scope_for,
)
from app.providers.errors import NotFoundError
from app.schemas.enums import PermissionAction, PermissionModule, Role
from app.store.models import AdminUserRow, PermissionGrantRow

# The requirements 8.1 matrix written out, so a change to the table is a visible test change.
EXPECTED: dict[Role, set[str]] = {
    Role.REGION: {
        "dashboard.view",
        "operations.view", "operations.export",
        "fleet.view", "fleet.export",
        "app_content.view",
        "map.view",
        "customer_center.view",
        "passengers.view",
        "statistics.view", "statistics.export",
        "administration.view",
    },
    Role.OPERATOR: {
        "dashboard.view",
        "operations.view", "operations.export",
        "fleet.view", "fleet.create", "fleet.edit", "fleet.delete", "fleet.export",
        "map.view",
        "statistics.view",
        "administration.view",
    },
    Role.COUNSELOR: {
        "dashboard.view",
        "operations.view",
        "fleet.view",
        "map.view",
        "customer_center.view", "customer_center.create",
        "customer_center.edit", "customer_center.delete",
        "passengers.view", "passengers.create", "passengers.edit", "passengers.delete",
    },
}  # fmt: skip


@pytest.mark.parametrize("role", list(EXPECTED))
def test_role_defaults_match_the_requirements_matrix(role: Role) -> None:
    assert effective_permissions(role) == EXPECTED[role]


def test_admin_has_everything_in_the_matrix() -> None:
    admin = effective_permissions(Role.ADMIN)

    assert len(admin) == 41
    assert {"accounts.edit", "fleet.export", "statistics.export", "pii.reveal"} <= admin
    assert "statistics.edit" not in admin  # statistics is V X only, even for admins


def test_only_admin_may_reveal_personal_data() -> None:
    for role in Role:
        assert ("pii.reveal" in effective_permissions(role)) == (role == Role.ADMIN)


def test_every_role_lists_every_module() -> None:
    for role in Role:
        assert set(ROLE_DEFAULTS[role]) == set(PermissionModule)


def test_the_editor_offers_the_actions_some_role_has_by_default() -> None:
    assert ROLE_DEFAULTS[Role.ADMIN] == MODULE_ACTIONS  # admins have every one of them
    assert MODULE_ACTIONS[PermissionModule.PII] == {PermissionAction.REVEAL}
    assert PermissionAction.CREATE not in MODULE_ACTIONS[PermissionModule.STATISTICS]


@dataclass
class Grant:
    module: str
    actions: list[str] = field(default_factory=list)
    role: str | None = None
    user_id: str | None = None


def test_overrides_replace_one_module_and_user_beats_role() -> None:
    grants = [
        Grant("fleet", ["view"], user_id="u1"),  # user row: applied last
        Grant("fleet", ["view", "export", "edit"], role="region"),
        Grant("statistics", [], role="region"),  # empty = no access to the module
    ]

    result = effective_permissions(Role.REGION, grants)

    assert {p for p in result if p.startswith("fleet.")} == {"fleet.view"}
    assert not any(p.startswith("statistics.") for p in result)
    assert "operations.export" in result  # untouched modules keep their defaults


def test_unknown_modules_and_actions_are_ignored() -> None:
    grants = [
        Grant("teleport", ["view"], role="admin"),
        Grant("map", ["view", "fly"], role="admin"),
    ]

    result = effective_permissions(Role.ADMIN, grants)

    assert not any(p.startswith("teleport.") for p in result)
    assert {p for p in result if p.startswith("map.")} == {"map.view"}


async def test_load_permissions_reads_grant_rows(db: AsyncSession) -> None:
    user = AdminUserRow(
        id=new_id(),
        username="grant.tester",
        display_name="Grant Tester",
        role="region",
        password_hash="unused",
    )
    other = AdminUserRow(
        id=new_id(), username="other", display_name="Other", role="region", password_hash="x"
    )
    db.add_all([user, other])
    await db.flush()
    db.add_all(
        [
            PermissionGrantRow(user_id=user.id, module="pii", actions=["reveal"]),
            PermissionGrantRow(role="region", module="statistics", actions=["view"]),
        ]
    )
    await db.flush()

    mine = await load_permissions(db, user)
    theirs = await load_permissions(db, other)

    assert "pii.reveal" in mine
    assert "pii.reveal" not in theirs
    assert "statistics.export" not in mine
    assert "statistics.export" not in theirs  # role rows apply to everyone with the role


# ---------------------------------------------------------------- scope


def make_user(
    role: Role,
    region_ids: tuple[str, ...] = ("r1",),
    operator_id: str | None = None,
    default_region_id: str | None = None,
) -> CurrentUser:
    return CurrentUser(
        id="u1",
        username="someone",
        display_name="Someone",
        role=role,
        region_ids=region_ids,
        operator_id=operator_id,
        default_region_id=default_region_id,
        locale="en",
        permissions=effective_permissions(role),
    )


def test_admin_may_use_any_region() -> None:
    scope = region_scope_for(make_user(Role.ADMIN, region_ids=()), "r9")

    assert scope.region_ids == {"r9"}
    assert scope.operator_id is None


def test_assigned_region_is_allowed_and_others_look_missing() -> None:
    user = make_user(Role.REGION, region_ids=("r1", "r2"))

    assert region_scope_for(user, "r2").region_ids == {"r2"}
    with pytest.raises(NotFoundError):
        region_scope_for(user, "r3")


def test_missing_region_id_falls_back_to_default_then_first() -> None:
    assert region_scope_for(
        make_user(Role.COUNSELOR, ("r1", "r2"), default_region_id="r2"), None
    ).region_ids == {"r2"}
    assert region_scope_for(make_user(Role.COUNSELOR, ("r1", "r2")), None).region_ids == {"r1"}
    # A stale default the user can no longer use is skipped.
    assert region_scope_for(
        make_user(Role.COUNSELOR, ("r1",), default_region_id="gone"), None
    ).region_ids == {"r1"}


def test_no_region_at_all_is_an_error() -> None:
    with pytest.raises(RegionRequiredError):
        region_scope_for(make_user(Role.ADMIN, region_ids=()), None)


def test_operator_scope_is_limited_to_its_own_operator() -> None:
    scope = region_scope_for(make_user(Role.OPERATOR, operator_id="op-a"), "r1")

    assert scope.operator_id == "op-a"
    assert scope.allows_operator("op-a")
    assert not scope.allows_operator("op-b")


def test_operator_account_without_affiliation_is_forbidden() -> None:
    with pytest.raises(ForbiddenError):
        region_scope_for(make_user(Role.OPERATOR, operator_id=None), "r1")


def test_listing_scope() -> None:
    assert listing_scope_for(make_user(Role.ADMIN)).all_regions
    scope = listing_scope_for(make_user(Role.REGION, ("r1", "r2")))
    assert not scope.all_regions
    assert scope.region_ids == {"r1", "r2"}


def test_current_user_helpers() -> None:
    user = make_user(Role.OPERATOR, operator_id="op-a")

    assert user.can(PermissionModule.FLEET, PermissionAction.EDIT)
    assert not user.can(PermissionModule.ACCOUNTS, PermissionAction.VIEW)
    assert user.actor.role == Role.OPERATOR
