"""The provider contract for staff calls (Phase 8.3, FR-CS-01..03; requirements 6.2).

Every provider registers riders and calls for phone-in riders, estimates a call before it
is registered, cancels open calls with a reason, checks staff calls per field, and splits
the calls into the three tabs (in progress, reserved, completed).
"""

import pytest

from app.providers.errors import NotFoundError, ProviderValidationError
from app.schemas.enums import BookingType, CallStatus, Role, SignupType
from app.schemas.operations import CallIn
from app.schemas.query import Actor, Query
from app.schemas.riders import PassengerIn
from tests.contract.conftest import ContractWorld

ACTOR = Actor(user_id="contract-counselor", role=Role.COUNSELOR)


async def _on_demand_stops(world: ContractWorld) -> list[str]:
    stops = await world.provider.list_stops(world.scope(), Query(page_size=100))
    return [
        stop.id
        for stop in stops.items
        if stop.call_type in ("on_demand", "both") and stop.status != "inactive"
    ]


async def test_staff_register_a_rider_and_a_call_then_cancel_it(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    stops = await _on_demand_stops(world)
    rider = await provider.create_passenger(
        scope, PassengerIn(nickname="Contract caller", phone="010-0000-9777"), ACTOR
    )
    call_in = CallIn(
        passenger_id=rider.id,
        booking_type=BookingType.ON_DEMAND,
        pickup_stop_id=stops[0],
        dropoff_stop_id=stops[3],
    )

    estimate = await provider.estimate_call(scope, call_in)
    call = await provider.create_call(scope, call_in, ACTOR)
    listed = await provider.list_calls(scope, Query(filters={"passenger_id": rider.id}))
    cancelled = await provider.cancel_call(scope, call.id, "rider_request", ACTOR)

    assert rider.signup_type == SignupType.STAFF_REGISTERED and rider.public_id
    assert estimate.available in (True, False)
    assert (call.status, call.created_by_user_id) == (CallStatus.REQUESTED, ACTOR.user_id)
    assert call.passenger_public_id == rider.public_id
    assert [item.id for item in listed.items] == [call.id]
    assert (cancelled.status, cancelled.cancel_reason) == (
        CallStatus.CANCELLED_RIDER,
        "rider_request",
    )
    with pytest.raises(ProviderValidationError) as again:
        await provider.cancel_call(scope, call.id, "rider_request", ACTOR)
    assert again.value.errors[0].code == "not_cancellable"
    with pytest.raises(NotFoundError):
        await provider.cancel_call(scope, "no-such-call", "rider_request", ACTOR)
    with pytest.raises(ProviderValidationError) as taken:
        await provider.create_passenger(
            scope, PassengerIn(nickname="Same phone", phone="01000009777"), ACTOR
        )
    assert taken.value.errors[0].code == "phone_taken"


async def test_staff_calls_are_checked_per_field(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    stops = await _on_demand_stops(world)
    rider = (await provider.list_passengers(scope, Query(filters={"status": "active"}))).items[0]

    with pytest.raises(ProviderValidationError) as same:
        await provider.create_call(
            scope,
            CallIn(
                passenger_id=rider.id,
                booking_type=BookingType.ON_DEMAND,
                pickup_stop_id=stops[0],
                dropoff_stop_id=stops[0],
            ),
            ACTOR,
        )
    with pytest.raises(ProviderValidationError) as no_time:
        await provider.estimate_call(
            scope,
            CallIn(
                passenger_id=rider.id,
                booking_type=BookingType.RESERVATION,
                pickup_stop_id=stops[0],
                dropoff_stop_id=stops[1],
            ),
        )

    assert ("dropoff_stop_id", "same_stop") in {(e.field, e.code) for e in same.value.errors}
    assert ("reserved_for", "missing") in {(e.field, e.code) for e in no_time.value.errors}


async def test_the_tabs_split_the_calls(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    start, end = world.period

    def query(stage: str | None) -> Query:
        filters = {"stage": stage} if stage else {}
        return Query(page_size=100, period_start=start, period_end=end, filters=filters)

    every = await provider.list_calls(scope, query(None))
    tabs = {
        stage: await provider.list_calls(scope, query(stage))
        for stage in ("in_progress", "reserved", "completed")
    }

    assert sum(page.total for page in tabs.values()) == every.total > 0
    finished = {"completed", "cancelled_rider", "cancelled_system", "no_show"}
    assert all(call.status in finished for call in tabs["completed"].items)
    assert all(
        call.booking_type == BookingType.RESERVATION and call.status in ("requested", "assigned")
        for call in tabs["reserved"].items
    )
    assert all(call.status not in finished for call in tabs["in_progress"].items)
