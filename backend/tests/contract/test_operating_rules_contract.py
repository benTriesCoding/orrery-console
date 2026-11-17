"""The provider contract for operating rules (Phase 8.1, FR-OPS-15; requirements 6.2).

Every provider reads and saves the rules per operator within the caller's scope: an
operator account sees and changes only its own operator, anything else is not found.
"""

import pytest

from app.providers.errors import NotFoundError
from app.schemas.enums import Role
from app.schemas.operations import OperatingRulesIn
from app.schemas.query import Actor
from tests.contract.conftest import ContractWorld

RULES = OperatingRulesIn(
    max_wait_s=1500, max_detour_pct=40, arrival_notice_s=120, arrival_notice_m=300
)
ACTOR = Actor(user_id="contract-admin", role=Role.ADMIN)


async def test_operating_rules_are_read_and_saved_per_operator(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()

    saved = await provider.update_operating_rules(scope, world.operator_id, RULES, ACTOR)
    again = await provider.update_operating_rules(scope, world.operator_id, RULES, ACTOR)
    every = await provider.get_operating_rules(scope)
    own = await provider.get_operating_rules(world.scope(operator=True))

    assert saved.operator_id == world.operator_id and saved.region_id == world.region_id
    assert saved.model_dump(include=set(OperatingRulesIn.model_fields)) == RULES.model_dump()
    assert saved.updated_by == "contract-admin"
    assert again.id == saved.id and again.updated_at == saved.updated_at  # nothing changed
    assert saved in every and len({r.operator_id for r in every}) == len(every)
    assert [r.operator_id for r in own] == [world.operator_id]


async def test_operating_rules_respect_the_scope(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    own_scope = world.scope(operator=True)
    foreign = (await provider.get_vehicle(scope, world.foreign_vehicle_id)).operator_id
    unknown_region = world.scope(region_id="no-such-region")

    attempts = [  # another operator's rules from an operator account; no such operator/region
        provider.update_operating_rules(own_scope, foreign, RULES, ACTOR),
        provider.update_operating_rules(scope, "no-such-operator", RULES, ACTOR),
        provider.update_operating_rules(unknown_region, world.operator_id, RULES, ACTOR),
        provider.get_operating_rules(unknown_region),
    ]

    for attempt in attempts:
        with pytest.raises(NotFoundError):
            await attempt
    assert foreign not in {r.operator_id for r in await provider.get_operating_rules(own_scope)}
