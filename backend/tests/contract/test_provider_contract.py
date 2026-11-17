"""The provider contract (requirements 6.1, 6.2): what every provider must do, whatever it runs on.

Covers what Milestone 1 uses: meta, regions, scope (P-1), paging (P-2), the live
snapshot and stream, KPIs, and (Phase 5) operators and vehicles: lists, reads, writes
with their validation (P-3), and vehicles leaving and joining the live data (FR-FLEET-04);
(Phase 6) operator and driver reads and writes, the trip replay of one vehicle, and an
operator's schedule versions and the schedule in effect on a day.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Any

import pytest

from app.providers.errors import NotFoundError, ProviderValidationError
from app.schemas.enums import CallOutcome, CallStatus, EventType, SortDirection, VehicleStatus
from app.schemas.fleet import DriverIn
from app.schemas.live import (
    CallUpdateMessage,
    EventMessage,
    PositionsMessage,
    SnapshotMessage,
)
from app.schemas.provider import ProviderCapabilities, ProviderHealth
from app.schemas.query import Page, Query, RegionScope, SortSpec
from tests.contract.conftest import ContractWorld

OPEN = {CallStatus.REQUESTED, CallStatus.ASSIGNED, CallStatus.WAITING_PICKUP, CallStatus.ON_BOARD}
UNKNOWN = "no-such-region"


async def test_meta_and_regions(world: ContractWorld) -> None:
    provider = world.provider

    capabilities = await provider.capabilities()
    health = await provider.health()
    one = await provider.list_regions(world.scope())
    every = await provider.list_regions(RegionScope(region_ids=frozenset(), all_regions=True))
    none = await provider.list_regions(world.scope(region_id=UNKNOWN))

    assert isinstance(capabilities, ProviderCapabilities) and capabilities.live_stream
    assert isinstance(health, ProviderHealth) and health.provider == provider.name
    assert [region.id for region in one] == [world.region_id]
    assert world.region_id in {region.id for region in every}
    assert none == []


async def test_an_unknown_region_is_not_found_everywhere(world: ContractWorld) -> None:
    provider = world.provider
    start, end = world.period
    reads: dict[str, Any] = {
        "list_stops": lambda scope: provider.list_stops(scope, Query()),
        "list_service_areas": lambda scope: provider.list_service_areas(scope, Query()),
        "get_live_snapshot": provider.get_live_snapshot,
        "list_calls": lambda scope: provider.list_calls(scope, Query()),
        "list_trips": lambda scope: provider.list_trips(scope, Query()),
        "get_kpis": lambda scope: provider.get_kpis(scope, start, end),
        "get_charts": lambda scope: provider.get_charts(scope, start, end),
        "stream_events": lambda scope: anext(provider.stream_events(scope)),
        "list_operators": lambda scope: provider.list_operators(scope, Query()),
        "list_vehicles": lambda scope: provider.list_vehicles(scope, Query()),
        "get_vehicle": lambda scope: provider.get_vehicle(scope, world.foreign_vehicle_id),
        "get_trip_replay": lambda scope: provider.get_trip_replay(
            scope, world.foreign_vehicle_id, start, end
        ),
        "list_schedules": lambda scope: provider.list_schedules(scope, world.operator_id),
        "get_schedule": lambda scope: provider.get_schedule(scope, world.operator_id, start.date()),
    }

    for operator in (False, True):
        scope = world.scope(operator=operator, region_id=UNKNOWN)
        for name, read in reads.items():
            try:
                await read(scope)
            except NotFoundError:
                continue
            pytest.fail(f"{name} did not raise NotFoundError (operator scope: {operator})")


async def _check_paging(read: Any, filters: dict[str, Any] | None = None) -> Page[Any]:
    """Pages of 10 echo their parameters, do not overlap and agree on the total."""
    first = await read(Query(page=1, page_size=10, filters=filters or {}))
    second = await read(Query(page=2, page_size=10, filters=filters or {}))
    beyond = await read(Query(page=1000, page_size=10, filters=filters or {}))

    assert (first.page, first.page_size, second.page) == (1, 10, 2)
    assert first.total == second.total == beyond.total
    assert len(first.items) == min(10, first.total)
    assert not {item.id for item in first.items} & {item.id for item in second.items}
    assert beyond.items == []
    return first


async def test_lists_page_filter_and_respect_the_period(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    start, end = world.period

    stops = await _check_paging(lambda q: provider.list_stops(scope, q))
    calls = await _check_paging(lambda q: provider.list_calls(scope, q))
    trips = await _check_paging(lambda q: provider.list_trips(scope, q))
    reservation = await provider.list_stops(
        scope, Query(page_size=100, filters={"call_type": "reservation"})
    )

    new_stops = await provider.list_stops(scope, Query(page_size=100, filters={"category": "new"}))
    found = await provider.list_stops(scope, Query(q=stops.items[0].code))
    in_period = await provider.list_calls(
        scope, Query(page_size=100, period_start=start, period_end=end)
    )
    trips_in_period = await provider.list_trips(
        scope, Query(page_size=100, period_start=start, period_end=end)
    )

    assert stops.total > 0 and calls.total > 0 and trips.total > 0
    assert all(stop.call_type == "reservation" for stop in reservation.items)
    assert all(stop.category == "new" for stop in new_stops.items)
    assert stops.items[0].id in {stop.id for stop in found.items}
    assert in_period.items and all(start <= c.requested_at < end for c in in_period.items)
    assert trips_in_period.items and all(start <= t.started_at < end for t in trips_in_period.items)
    newest_first = [call.requested_at for call in in_period.items]
    assert newest_first == sorted(newest_first, reverse=True)
    assert any(trip.call_ids for trip in trips_in_period.items)  # empty legs carry none


async def test_live_snapshot_is_consistent_and_scoped(world: ContractWorld) -> None:
    everything = await world.provider.get_live_snapshot(world.scope())
    own = await world.provider.get_live_snapshot(world.scope(operator=True))

    for snapshot in (everything, own):
        vehicle_ids = {vehicle.id for vehicle in snapshot.vehicles}
        assert snapshot.region_id == world.region_id
        assert {state.vehicle_id for state in snapshot.live_states} <= vehicle_ids
        drivers = {driver.id for driver in snapshot.drivers}
        assert {s.driver_id for s in snapshot.live_states if s.driver_id} <= drivers
        assert all(call.status in OPEN for call in snapshot.active_calls)
        times = [event.ts for event in snapshot.recent_events]
        assert len(times) <= 50 and times == sorted(times, reverse=True)

    assert world.foreign_vehicle_id in {vehicle.id for vehicle in everything.vehicles}
    own_ids = {vehicle.id for vehicle in own.vehicles}
    assert own_ids and all(vehicle.operator_id == world.operator_id for vehicle in own.vehicles)
    assert all(call.vehicle_id in own_ids for call in own.active_calls)
    assert all(event.vehicle_id in own_ids for event in own.recent_events)


async def test_operators_only_see_their_own_fleet(world: ContractWorld) -> None:
    provider = world.provider
    start, end = world.period
    own_snapshot = await provider.get_live_snapshot(world.scope(operator=True))
    own_ids = {vehicle.id for vehicle in own_snapshot.vehicles}
    everything = Query(page_size=100, period_start=start, period_end=end)

    calls = await provider.list_calls(world.scope(operator=True), everything)
    trips = await provider.list_trips(world.scope(operator=True), everything)
    all_trips = await provider.list_trips(world.scope(), everything)

    assert calls.items and all(call.vehicle_id in own_ids for call in calls.items)
    assert trips.items and all(trip.operator_id == world.operator_id for trip in trips.items)
    assert any(trip.vehicle_id == world.foreign_vehicle_id for trip in all_trips.items)
    assert all(trip.vehicle_id != world.foreign_vehicle_id for trip in trips.items)


async def test_kpis_are_consistent(world: ContractWorld) -> None:
    provider = world.provider
    start, end = world.period

    kpis = await provider.get_kpis(world.scope(), start, end)
    own = await provider.get_kpis(world.scope(operator=True), start, end)
    later = start + timedelta(days=3650)
    empty = await provider.get_kpis(world.scope(), later, later + timedelta(days=1))

    assert (kpis.region_id, kpis.period_start, kpis.period_end) == (world.region_id, start, end)
    assert kpis.calls > 0 and kpis.completed_trips > 0 and kpis.distance_m > 0
    assert kpis.completed_trips + kpis.cancellations + kpis.no_shows <= kpis.calls
    assert kpis.riders_served >= kpis.completed_trips
    assert kpis.pooling_ratio is not None and 0 <= kpis.pooling_ratio <= 1
    assert own.calls <= kpis.calls and own.distance_m <= kpis.distance_m
    assert (empty.calls, empty.completed_trips, empty.distance_m) == (0, 0, 0)
    assert empty.avg_wait_s is None and empty.pooling_ratio is None


async def test_charts_count_the_same_calls_as_the_kpis(world: ContractWorld) -> None:
    provider = world.provider
    start, end = world.period

    kpis = await provider.get_kpis(world.scope(), start, end)
    charts = await provider.get_charts(world.scope(), start, end)
    own = await provider.get_charts(world.scope(operator=True), start, end)

    outcomes = {item.outcome: item.calls for item in charts.outcomes}
    assert (charts.region_id, charts.period_start, charts.period_end) == (
        world.region_id,
        start,
        end,
    )
    assert list(outcomes) == list(CallOutcome)
    assert sum(outcomes.values()) == kpis.calls
    assert outcomes[CallOutcome.COMPLETED] == kpis.completed_trips
    assert outcomes[CallOutcome.NO_SHOW] == kpis.no_shows
    assert (
        outcomes[CallOutcome.CANCELLED_RIDER] + outcomes[CallOutcome.CANCELLED_SYSTEM]
        == kpis.cancellations
    )
    assert charts.pooled + charts.solo == kpis.completed_trips
    assert kpis.pooling_ratio == pytest.approx(charts.pooled / kpis.completed_trips, abs=1e-4)
    assert [item.hour for item in charts.by_hour] == list(range(24))
    assert sum(item.calls for item in charts.by_hour) == kpis.calls
    assert sum(item.calls for item in charts.daily) == kpis.calls
    assert sum(item.completed for item in charts.daily) == kpis.completed_trips
    assert sum(item.calls for item in own.outcomes) <= kpis.calls


async def _drain(stream: Any, seconds: float = 1.0) -> list[Any]:
    """Every message the stream has ready, until it is quiet for `seconds`.

    The timeout cancels the waiting anext(), which also ends the stream; drain once.
    """
    messages = []
    while True:
        try:
            messages.append(await asyncio.wait_for(anext(stream), seconds))
        except TimeoutError:
            return messages


async def test_the_stream_starts_with_a_snapshot_then_sends_changes(
    world: ContractWorld,
) -> None:
    everything = world.provider.stream_events(world.scope())
    own = world.provider.stream_events(world.scope(operator=True))
    try:
        first = await anext(everything)
        own_first = await anext(own)
        await world.advance(30)
        messages = await _drain(everything)
        own_messages = await _drain(own)
    finally:
        await everything.aclose()  # type: ignore[attr-defined]
        await own.aclose()  # type: ignore[attr-defined]

    assert isinstance(first, SnapshotMessage) and first.data.region_id == world.region_id
    assert isinstance(own_first, SnapshotMessage)
    kinds = (PositionsMessage, EventMessage, CallUpdateMessage)
    assert messages and all(isinstance(message, kinds) for message in messages)
    assert any(isinstance(message, PositionsMessage) for message in messages)
    own_ids = {vehicle.id for vehicle in own_first.data.vehicles}
    for message in own_messages:
        if isinstance(message, PositionsMessage):
            assert {state.vehicle_id for state in message.data} <= own_ids
        else:
            assert message.data.vehicle_id in own_ids
    stamps: list[datetime] = [message.ts for message in messages]
    assert stamps == sorted(stamps)


# ---------------------------------------------------------------- fleet (Phase 5)


async def test_fleet_lists_page_filter_search_and_scope(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    own_scope = world.scope(operator=True)

    every = await provider.list_vehicles(scope, Query(page_size=100))
    own = await provider.list_vehicles(own_scope, Query(page_size=100))
    first = every.items[0]
    by_plate = await provider.list_vehicles(
        scope, Query(q=first.plate_number.lower(), q_field="plate_number")
    )
    by_capacity = await provider.list_vehicles(
        scope, Query(page_size=100, sort=[SortSpec(field="capacity", direction=SortDirection.DESC)])
    )
    of_operator = await provider.list_vehicles(
        scope, Query(page_size=100, filters={"operator_id": world.operator_id})
    )
    active = await provider.list_vehicles(scope, Query(page_size=100, filters={"status": "active"}))
    operators = await provider.list_operators(scope, Query(page_size=100))
    own_operators = await provider.list_operators(own_scope, Query(page_size=100))
    await _check_paging(lambda q: provider.list_vehicles(scope, q))

    assert world.foreign_vehicle_id in {vehicle.id for vehicle in every.items}
    assert own.items and all(vehicle.operator_id == world.operator_id for vehicle in own.items)
    assert own.total == of_operator.total < every.total
    assert first.id in {vehicle.id for vehicle in by_plate.items}
    capacities = [vehicle.capacity for vehicle in by_capacity.items]
    assert capacities == sorted(capacities, reverse=True)
    assert all(vehicle.status == "active" for vehicle in active.items)
    assert world.operator_id in {operator.id for operator in operators.items}
    assert operators.total >= 2  # the vehicle of "another operator" has an operator too
    assert [operator.id for operator in own_operators.items] == [world.operator_id]


async def test_vehicle_reads_respect_operator_scope(world: ContractWorld) -> None:
    provider = world.provider

    foreign = await provider.get_vehicle(world.scope(), world.foreign_vehicle_id)
    with pytest.raises(NotFoundError):
        await provider.get_vehicle(world.scope(operator=True), world.foreign_vehicle_id)
    with pytest.raises(NotFoundError):
        await provider.get_vehicle(world.scope(), "no-such-vehicle")

    assert foreign.id == world.foreign_vehicle_id
    assert foreign.operator_id != world.operator_id


async def test_vehicle_writes_store_and_validate(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope(operator=True)
    data = world.new_vehicle

    created = await provider.upsert_vehicle(scope, data)
    edited = await provider.upsert_vehicle(
        scope, data.model_copy(update={"capacity": 9}), created.id
    )
    read = await provider.get_vehicle(scope, created.id)

    assert created.status == VehicleStatus.ACTIVE and created.region_id == world.region_id
    assert (created.display_name, created.plate_number) == (data.display_name, data.plate_number)
    assert read.capacity == edited.capacity == 9 and read.id == created.id

    taken = data.model_copy(update={"display_name": "Another name"})
    renamed = data.model_copy(update={"plate_number": "00바2091"})
    foreign_operator = (
        await provider.get_vehicle(world.scope(), world.foreign_vehicle_id)
    ).operator_id
    cases: list[tuple[Any, str, str]] = [
        (taken, "plate_number", "plate_taken"),
        (renamed, "display_name", "name_taken"),
        (
            data.model_copy(update={"operator_id": "no-such-operator"}),
            "operator_id",
            "unknown_operator",
        ),
        (
            data.model_copy(update={"operator_id": foreign_operator}),
            "operator_id",
            "unknown_operator",
        ),
    ]
    if world.invalid_plate is not None:
        bad_plate = data.model_copy(
            update={"plate_number": world.invalid_plate, "display_name": "X1"}
        )
        cases.append((bad_plate, "plate_number", "plate_pattern"))
    for payload, field, code in cases:
        with pytest.raises(ProviderValidationError) as caught:
            await provider.upsert_vehicle(scope, payload)
        assert (field, code) in {(e.field, e.code) for e in caught.value.errors}, (field, code)

    with pytest.raises(NotFoundError):  # another operator's vehicle cannot be edited
        await provider.upsert_vehicle(scope, data, world.foreign_vehicle_id)
    with pytest.raises(NotFoundError):
        await provider.set_vehicle_status(scope, world.foreign_vehicle_id, VehicleStatus.INACTIVE)


async def test_operator_reads_and_writes_respect_scope(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    own_scope = world.scope(operator=True)
    foreign = (await provider.get_vehicle(scope, world.foreign_vehicle_id)).operator_id
    data = world.new_operator

    created = await provider.upsert_operator(scope, data)
    edited = await provider.upsert_operator(
        scope, data.model_copy(update={"address": "4 Test-ro (fictional)"}), created.id
    )
    read = await provider.get_operator(scope, created.id)
    listed = await provider.list_operators(scope, Query(q=data.name.lower(), q_field="name"))
    own = await provider.get_operator(own_scope, world.operator_id)

    assert created.region_id == world.region_id and created.is_active
    assert created.license_file_url is None
    assert read.address == edited.address == "4 Test-ro (fictional)" and read.name == data.name
    assert [operator.id for operator in listed.items] == [created.id]
    assert own.id == world.operator_id
    with pytest.raises(ProviderValidationError) as caught:  # names are unique in a region
        await provider.upsert_operator(scope, data.model_copy(update={"address": "elsewhere"}))
    assert ("name", "name_taken") in {(e.field, e.code) for e in caught.value.errors}
    # Operator accounts: their own operator only, and no new operators.
    for attempt in (
        provider.get_operator(own_scope, foreign),
        provider.upsert_operator(own_scope, data, foreign),
        provider.upsert_operator(own_scope, data.model_copy(update={"name": "Another"})),
        provider.get_operator(scope, "no-such-operator"),
    ):
        with pytest.raises(NotFoundError):
            await attempt


async def test_driver_reads_and_writes_respect_scope(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    own_scope = world.scope(operator=True)
    own_vehicles = await provider.list_vehicles(own_scope, Query(page_size=100))
    vehicle = own_vehicles.items[0].id
    foreign_operator = (await provider.get_vehicle(scope, world.foreign_vehicle_id)).operator_id
    data = world.new_driver

    created = await provider.upsert_driver(own_scope, data)
    edited = await provider.upsert_driver(
        own_scope, data.model_copy(update={"default_vehicle_id": vehicle}), created.id
    )
    stopped = await provider.upsert_driver(
        own_scope, edited_in(edited, is_active=False), created.id
    )
    read = await provider.get_driver(own_scope, created.id)
    by_name = await provider.list_drivers(scope, Query(q=data.name.lower(), q_field="name"))
    inactive = await provider.list_drivers(scope, Query(filters={"is_active": False}))
    foreign = await provider.upsert_driver(
        scope, data.model_copy(update={"operator_id": foreign_operator, "name": "Other"})
    )
    own_list = await provider.list_drivers(own_scope, Query(page_size=100))
    await _check_paging(lambda q: provider.list_drivers(scope, q))

    assert created.region_id == world.region_id and created.is_active
    assert edited.default_vehicle_id == vehicle
    assert stopped.is_active is False and read.is_active is False
    assert [driver.id for driver in by_name.items] == [created.id]
    assert created.id in {driver.id for driver in inactive.items}
    assert all(driver.operator_id == world.operator_id for driver in own_list.items)
    assert foreign.id not in {driver.id for driver in own_list.items}
    cases: list[tuple[Any, str, str]] = [
        (
            data.model_copy(update={"operator_id": foreign_operator}),
            "operator_id",
            "unknown_operator",
        ),
        (
            data.model_copy(update={"default_vehicle_id": world.foreign_vehicle_id}),
            "default_vehicle_id",
            "unknown_vehicle",
        ),
    ]
    for payload, field, code in cases:
        with pytest.raises(ProviderValidationError) as caught:
            await provider.upsert_driver(own_scope, payload)
        assert (field, code) in {(e.field, e.code) for e in caught.value.errors}, (field, code)
    for attempt in (
        provider.get_driver(own_scope, foreign.id),
        provider.upsert_driver(own_scope, data, foreign.id),
        provider.get_driver(scope, "no-such-driver"),
    ):
        with pytest.raises(NotFoundError):
            await attempt


def edited_in(driver: Any, **changes: Any) -> DriverIn:
    """The stored driver as input for the next write, with changes."""
    return DriverIn.model_validate(
        {**driver.model_dump(include=set(DriverIn.model_fields)), **changes}
    )


async def test_a_vehicle_out_of_service_leaves_the_live_data(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    before = await provider.get_live_snapshot(scope)
    vehicle_id = next(v.id for v in before.vehicles if v.operator_id == world.operator_id)
    stream = provider.stream_events(scope)
    try:
        await anext(stream)
        stopped = await provider.set_vehicle_status(scope, vehicle_id, VehicleStatus.MAINTENANCE)
        await world.advance(10)
        after_stop = await _drain(stream)
    finally:
        await stream.aclose()  # type: ignore[attr-defined]
    without = await provider.get_live_snapshot(scope)
    back = await provider.set_vehicle_status(scope, vehicle_id, VehicleStatus.ACTIVE)
    await world.advance(10)
    again = await provider.get_live_snapshot(scope)

    assert stopped.status == VehicleStatus.MAINTENANCE and back.status == VehicleStatus.ACTIVE
    assert vehicle_id not in {vehicle.id for vehicle in without.vehicles}
    assert vehicle_id not in {state.vehicle_id for state in without.live_states}
    assert all(call.vehicle_id != vehicle_id for call in without.active_calls)
    snapshots = [message for message in after_stop if isinstance(message, SnapshotMessage)]
    assert snapshots and vehicle_id not in {v.id for v in snapshots[-1].data.vehicles}
    assert vehicle_id in {vehicle.id for vehicle in again.vehicles}
    assert vehicle_id in {state.vehicle_id for state in again.live_states}


async def test_a_new_vehicle_joins_the_live_data(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()

    created = await provider.upsert_vehicle(scope, world.new_vehicle)
    await world.advance(10)
    snapshot = await provider.get_live_snapshot(scope)

    assert created.id in {vehicle.id for vehicle in snapshot.vehicles}
    assert created.id in {state.vehicle_id for state in snapshot.live_states}


async def test_a_deactivated_driver_leaves_the_live_data(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    before = await provider.get_live_snapshot(scope)
    state = next(state for state in before.live_states if state.driver_id is not None)
    driver = await provider.get_driver(scope, state.driver_id or "")

    await provider.upsert_driver(scope, edited_in(driver, is_active=False), driver.id)
    await world.advance(10)
    after = await provider.get_live_snapshot(scope)

    now = next(item for item in after.live_states if item.vehicle_id == state.vehicle_id)
    assert now.driver_id != driver.id
    assert driver.id not in {item.id for item in after.drivers}


# ---------------------------------------------------------------- trip history (Phase 5)


async def test_trips_carry_labels_and_can_be_searched(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    start, end = world.period

    def window(**changes: Any) -> Query:
        return Query(page_size=100, period_start=start, period_end=end, **changes)

    trips = (await provider.list_trips(scope, window())).items
    stops = {stop.id: stop.code for stop in (await provider.list_stops(scope, window())).items}
    carrying = next(trip for trip in trips if trip.passenger_ids)
    rider = carrying.passenger_ids[0]
    driver = next(trip.driver_name for trip in trips if trip.driver_name)
    code = stops[trips[0].from_stop_id]

    by_rider = await provider.list_trips(scope, window(q=rider.lower(), q_field="passenger"))
    by_driver = await provider.list_trips(scope, window(q=driver, q_field="driver"))
    by_stop = await provider.list_trips(scope, window(q=code, q_field="stop"))
    shortest_first = await provider.list_trips(
        scope, window(sort=[SortSpec(field="distance_m", direction=SortDirection.ASC)])
    )

    assert all(trip.vehicle_name and trip.operator_name for trip in trips)
    assert all(len(trip.passenger_ids) <= len(trip.call_ids) for trip in trips)
    assert carrying.id in {trip.id for trip in by_rider.items}
    assert all(any(rider in p for p in trip.passenger_ids) for trip in by_rider.items)
    assert by_driver.items
    assert all(driver.lower() in (trip.driver_name or "").lower() for trip in by_driver.items)
    assert trips[0].id in {trip.id for trip in by_stop.items}
    assert all(
        code in stops[trip.from_stop_id] or code in stops[trip.to_stop_id] for trip in by_stop.items
    )
    distances = [trip.distance_m for trip in shortest_first.items]
    assert distances == sorted(distances)


# ---------------------------------------------------------------- trip replay (Phase 6)

REPLAY_TYPES = {
    EventType.VEHICLE_ARRIVED,
    EventType.PASSENGER_BOARDED,
    EventType.PASSENGER_ALIGHTED,
    EventType.VEHICLE_DEPARTED,
}


async def test_trip_replay_follows_one_vehicle_in_a_window(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    start, end = world.period
    own_trips = await provider.list_trips(
        world.scope(operator=True), Query(period_start=start, period_end=end)
    )
    vehicle_id = own_trips.items[0].vehicle_id  # the operator account's own vehicle
    # Half an hour around one of its trips, so the window is never empty by chance.
    window_start = own_trips.items[0].started_at - timedelta(minutes=10)
    window_end = window_start + timedelta(minutes=30)

    replay = await provider.get_trip_replay(scope, vehicle_id, window_start, window_end)
    own = await provider.get_trip_replay(
        world.scope(operator=True), vehicle_id, window_start, window_end
    )
    later = start + timedelta(days=3650)
    empty = await provider.get_trip_replay(scope, vehicle_id, later, later + timedelta(hours=1))

    assert (replay.vehicle_id, replay.start, replay.end) == (vehicle_id, window_start, window_end)
    assert replay.trips and all(trip.vehicle_id == vehicle_id for trip in replay.trips)
    assert all(t.started_at < window_end and t.ended_at > window_start for t in replay.trips)
    starts = [trip.started_at for trip in replay.trips]
    assert starts == sorted(starts)
    assert all(trip.vehicle_name and trip.operator_name for trip in replay.trips)
    assert replay.distance_m == sum(trip.distance_m for trip in replay.trips)
    drivers = [trip.driver_id for trip in replay.trips if trip.driver_id]
    assert replay.driver_ids == list(dict.fromkeys(drivers))
    assert replay.events and {event.type for event in replay.events} <= REPLAY_TYPES
    assert all(event.vehicle_id == vehicle_id for event in replay.events)
    assert all(window_start <= event.ts < window_end for event in replay.events)
    assert [event.ts for event in replay.events] == sorted(event.ts for event in replay.events)
    times = [point.ts for point in replay.path]
    assert len(times) >= 2 * len(replay.trips) and times == sorted(times)
    assert own.trips == replay.trips
    assert (empty.trips, empty.events, empty.path, empty.distance_m) == ([], [], [], 0)
    with pytest.raises(NotFoundError):  # another operator's vehicle
        await provider.get_trip_replay(
            world.scope(operator=True), world.foreign_vehicle_id, window_start, window_end
        )
    with pytest.raises(NotFoundError):
        await provider.get_trip_replay(scope, "no-such-vehicle", window_start, window_end)


async def test_schedules_give_the_versions_and_the_one_in_effect(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    own_scope = world.scope(operator=True)
    foreign = (await provider.get_vehicle(scope, world.foreign_vehicle_id)).operator_id
    own_vehicles = await provider.list_vehicles(own_scope, Query(page_size=100))

    versions = await provider.list_schedules(scope, world.operator_id)
    newest = versions[0]
    current = await provider.get_schedule(scope, world.operator_id, newest.effective_from)
    later = await provider.get_schedule(
        own_scope, world.operator_id, newest.effective_from + timedelta(days=400)
    )

    assert all(version.operator_id == world.operator_id for version in versions)
    effective = [version.effective_from for version in versions]
    assert effective == sorted(effective, reverse=True)
    assert all(version.status != "draft" for version in versions)
    assert current.id == later.id == newest.id and current.blocks
    assert all(block.schedule_id == current.id for block in current.blocks)
    assert all(block.start_time < block.end_time for block in current.blocks)
    assert {block.vehicle_id for block in current.blocks} <= {v.id for v in own_vehicles.items}
    order = [(block.weekday, block.start_time) for block in current.blocks]
    assert order == sorted(order)
    with pytest.raises(NotFoundError):  # before the first version
        await provider.get_schedule(
            scope, world.operator_id, versions[-1].effective_from - timedelta(days=1)
        )
    for attempt in (  # another operator's schedules, from an operator account; no such operator
        provider.list_schedules(own_scope, foreign),
        provider.get_schedule(own_scope, foreign, newest.effective_from),
        provider.list_schedules(scope, "no-such-operator"),
    ):
        with pytest.raises(NotFoundError):
            await attempt
