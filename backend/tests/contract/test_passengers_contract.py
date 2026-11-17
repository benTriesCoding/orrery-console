"""The provider contract for passengers and call labels.

Phase 8.2, FR-PAX-01..03; requirements 6.2.

Every provider lists a region's riders with paging, filters and search, reads one rider,
lists a rider's calls, and labels calls with the rider and the vehicle.
"""

import pytest

from app.providers.errors import NotFoundError
from app.schemas.enums import SignupType
from app.schemas.query import Query
from tests.contract.conftest import ContractWorld


async def test_passengers_page_filter_search_and_read(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()

    first = await provider.list_passengers(scope, Query(page_size=10))
    second = await provider.list_passengers(scope, Query(page=2, page_size=10))
    staff = await provider.list_passengers(
        scope, Query(filters={"signup_type": SignupType.STAFF_REGISTERED.value})
    )
    rider = first.items[0]
    by_id = await provider.list_passengers(scope, Query(q=rider.public_id, q_field="public_id"))
    one = await provider.get_passenger(scope, rider.id)

    assert first.total == second.total > 10 and len(first.items) == 10
    assert not {p.id for p in first.items} & {p.id for p in second.items}
    assert all(p.signup_type == SignupType.STAFF_REGISTERED for p in staff.items)
    assert [p.id for p in by_id.items] == [rider.id]
    assert one == rider
    with pytest.raises(NotFoundError):
        await provider.get_passenger(scope, "no-such-passenger")
    with pytest.raises(NotFoundError):
        await provider.get_passenger(world.scope(region_id="no-such-region"), rider.id)


async def test_calls_carry_labels_and_filter_by_passenger(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    start, end = world.period

    calls = await provider.list_calls(
        scope, Query(page_size=50, period_start=start, period_end=end)
    )
    rider_id = calls.items[0].passenger_id
    own = await provider.list_calls(scope, Query(filters={"passenger_id": rider_id}))
    rider = await provider.get_passenger(scope, rider_id)

    assert calls.items and all(call.passenger_public_id for call in calls.items)
    assigned = [call for call in calls.items if call.vehicle_id]
    assert assigned and all(call.vehicle_name and call.vehicle_plate for call in assigned)
    assert own.items and {call.passenger_id for call in own.items} == {rider_id}
    assert {call.passenger_public_id for call in own.items} == {rider.public_id}
    assert {call.passenger_nickname for call in own.items} == {rider.nickname}
