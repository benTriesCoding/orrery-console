"""The provider contract for new schedule versions (Phase 11.4, FR-OPS-04; requirements 6.2).

Every provider stores a new version for an operator of the region: from its effective date
it is the schedule in effect, with exactly its blocks. A vehicle that is not the operator's
is refused (unknown_vehicle); an operator outside the scope is not found.
"""

from datetime import timedelta

import pytest

from app.providers.errors import NotFoundError, ProviderValidationError
from app.schemas.enums import Role
from app.schemas.operations import ScheduleIn
from app.schemas.query import Actor, Query
from tests.contract.conftest import ContractWorld

ACTOR = Actor(user_id="contract-admin", role=Role.ADMIN)


async def _new_schedule(world: ContractWorld) -> ScheduleIn:
    vehicles = await world.provider.list_vehicles(
        world.scope(), Query(filters={"operator_id": world.operator_id})
    )
    start, _end = world.period
    return ScheduleIn.model_validate(
        {
            "operator_id": world.operator_id,
            "effective_from": start.date() + timedelta(days=1),
            "source_file_name": "contract.xlsx",
            "blocks": [
                {
                    "vehicle_id": vehicle.id,
                    "weekday": day,
                    "start_time": "08:00",
                    "end_time": "20:00",
                    "kind": "in_service",
                }
                for vehicle in vehicles.items[:2]
                for day in range(7)
            ],
        }
    )


async def test_a_new_version_is_the_schedule_from_its_effective_date(world: ContractWorld) -> None:
    provider = world.provider
    data = await _new_schedule(world)

    version = await provider.create_schedule(world.scope(), data, ACTOR)
    in_effect = await provider.get_schedule(world.scope(), world.operator_id, data.effective_from)
    before = await provider.get_schedule(
        world.scope(), world.operator_id, data.effective_from - timedelta(days=1)
    )
    versions = await provider.list_schedules(world.scope(), world.operator_id)

    assert (version.operator_id, version.effective_from, version.source_file_name) == (
        world.operator_id,
        data.effective_from,
        "contract.xlsx",
    )
    assert in_effect.id == version.id and len(in_effect.blocks) == 14
    assert before.id != version.id
    assert versions[0].id == version.id


async def test_new_versions_respect_the_fleet_and_the_scope(world: ContractWorld) -> None:
    provider = world.provider
    data = await _new_schedule(world)
    foreign = data.model_copy(
        update={
            "blocks": [data.blocks[0].model_copy(update={"vehicle_id": world.foreign_vehicle_id})]
        }
    )

    with pytest.raises(ProviderValidationError) as caught:
        await provider.create_schedule(world.scope(), foreign, ACTOR)
    assert caught.value.errors[0].code == "unknown_vehicle"
    with pytest.raises(NotFoundError):
        await provider.create_schedule(world.scope(region_id="no-such-region"), data, ACTOR)
