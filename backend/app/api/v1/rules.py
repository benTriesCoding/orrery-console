"""Operations > Operating rules (FR-OPS-15).

Requirements 15 Q-5 default: administrators change them.

    GET /operating-rules                operations.view  every operator of the region
                                                         (operator accounts: their own) with
                                                         the rules that apply to it
    PUT /operating-rules/{operator_id}  operations.edit  set all four rules (ranges in
                                                         OperatingRulesIn)

An operator whose rules were never stored follows the requirements 9.1 defaults (is_default true);
its first save creates its rules. A save reaches the running simulation for new dispatch
decisions (new calls and calls still waiting for a vehicle); calls already assigned keep
their limits. Each real change is audited with the changed fields only; a save that
changes nothing writes no entry. "Last modified" shows the console user's display name
from the console store (requirements 4.1).
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_region_scope, require_permission
from app.core.db import get_session
from app.core.permissions import Action, CurrentUser, Module
from app.export.xlsx import collect_rows
from app.providers.base import DispatchProvider
from app.providers.factory import get_provider
from app.schemas.enums import AuditAction
from app.schemas.fleet import Operator
from app.schemas.operations import (
    DEFAULT_OPERATING_RULES,
    OperatingRules,
    OperatingRulesIn,
    OperatorRules,
)
from app.schemas.query import Actor, Query, RegionScope
from app.store.audit import write_audit
from app.store.users import display_names

router = APIRouter(tags=["operations"])

RULE_FIELDS = tuple(OperatingRulesIn.model_fields)


def _row(operator: Operator, rules: OperatingRules | None, names: dict[str, str]) -> OperatorRules:
    if rules is None:
        return OperatorRules(
            operator_id=operator.id,
            operator_name=operator.name,
            is_default=True,
            **DEFAULT_OPERATING_RULES.model_dump(),
        )
    return OperatorRules(
        operator_id=operator.id,
        operator_name=operator.name,
        is_default=False,
        **rules.model_dump(include=set(RULE_FIELDS)),
        updated_at=rules.updated_at,
        updated_by=rules.updated_by,
        updated_by_name=names.get(rules.updated_by or ""),
    )


@router.get("/operating-rules", response_model=list[OperatorRules], summary="Operating rules")
async def list_operating_rules(
    user: CurrentUser = Depends(require_permission(Module.OPERATIONS, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> list[OperatorRules]:
    """One row per operator, by name; operator accounts get only their own operator."""
    operators = await collect_rows(lambda q: provider.list_operators(scope, q), Query())
    stored = {rules.operator_id: rules for rules in await provider.get_operating_rules(scope)}
    names = await display_names(db, (rules.updated_by for rules in stored.values()))
    return [_row(operator, stored.get(operator.id), names) for operator in operators]


@router.put(
    "/operating-rules/{operator_id}",
    response_model=OperatorRules,
    summary="Set an operator's operating rules",
)
async def update_operating_rules(
    operator_id: str,
    body: OperatingRulesIn,
    user: CurrentUser = Depends(require_permission(Module.OPERATIONS, Action.EDIT)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
    db: AsyncSession = Depends(get_session),
) -> OperatorRules:
    """All four rules at once; 404 for an operator outside the region (or scope)."""
    operator = await provider.get_operator(scope, operator_id)
    before = next(
        (r for r in await provider.get_operating_rules(scope) if r.operator_id == operator.id),
        None,
    )
    after = await provider.update_operating_rules(
        scope, operator.id, body, Actor(user_id=user.id, role=user.role)
    )
    fields = set(RULE_FIELDS) | {"operator_id"}
    if before is None or before.model_dump(include=fields) != after.model_dump(include=fields):
        await write_audit(
            db,
            action=AuditAction.CREATE if before is None else AuditAction.UPDATE,
            entity="operating_rules",
            entity_id=after.id,
            actor_user_id=user.id,
            region_id=after.region_id,
            before=before.model_dump(include=fields) if before is not None else None,
            after=after.model_dump(include=fields),
        )
        await db.commit()
    names = await display_names(db, [after.updated_by])
    return _row(operator, after, names)
