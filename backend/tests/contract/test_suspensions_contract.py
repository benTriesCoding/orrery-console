"""The provider contract for service suspensions (Phase 11.6, FR-ADM-02/03; requirements 6.2).

Every provider stores suspensions of a region and derives their status from the region's
today; lists them by status, inactive type and scope type; says which are in effect now;
checks the targets (unknown_target) and the dates and times; and refuses staff calls at a
suspended stop (service_suspended). Dates are chosen far enough around the present that
they hold whatever "today" the provider runs on.
"""

from datetime import date

import pytest

from app.providers.errors import NotFoundError, ProviderValidationError
from app.schemas.admin import SuspensionIn
from app.schemas.enums import (
    BookingType,
    Role,
    SuspensionInactiveType,
    SuspensionScopeType,
    SuspensionStatus,
)
from app.schemas.operations import CallIn
from app.schemas.query import Actor, Query
from tests.contract.conftest import ContractWorld

ACTOR = Actor(user_id="contract-admin", role=Role.ADMIN)
PAST = (date(2020, 1, 1), date(2020, 1, 31))
NOW = (date(2026, 1, 1), date(2030, 12, 31))  # covers both the simulated and the real today
LATER = (date(2099, 1, 1), date(2099, 1, 31))


def _suspension(
    title: str,
    dates: tuple[date, date],
    scope_type: SuspensionScopeType = SuspensionScopeType.REGION,
    target_ids: list[str] | None = None,
    inactive_type: SuspensionInactiveType = SuspensionInactiveType.ALL_SERVICE,
    **times: object,
) -> SuspensionIn:
    return SuspensionIn.model_validate(
        {
            "title": title,
            "scope_type": scope_type,
            "target_ids": target_ids or [],
            "inactive_type": inactive_type,
            "date_from": dates[0],
            "date_to": dates[1],
            **times,
        }
    )


async def test_suspensions_are_stored_listed_by_status_and_edited(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    stop = (await provider.list_stops(scope, Query())).items[0]
    ended = await provider.upsert_suspension(scope, _suspension("Old works", PAST), ACTOR)
    active = await provider.upsert_suspension(
        scope,
        _suspension(
            "Market day",
            NOW,
            SuspensionScopeType.STOP,
            [stop.id],
            SuspensionInactiveType.RESERVATION,
        ),
        ACTOR,
    )
    planned = await provider.upsert_suspension(scope, _suspension("Far future", LATER), ACTOR)

    async def ids(**filters: str) -> list[str]:
        page = await provider.list_suspensions(world.scope(operator=True), Query(filters=filters))
        return [item.id for item in page.items]

    assert (ended.status, active.status, planned.status) == (
        SuspensionStatus.ENDED,
        SuspensionStatus.ACTIVE,
        SuspensionStatus.PLANNED,
    )
    assert active.created_by == ACTOR.user_id and active.target_ids == [stop.id]
    assert await ids() == [planned.id, active.id, ended.id]  # latest period first
    assert await ids(status="active") == [active.id]
    assert await ids(status="planned") == [planned.id]
    assert await ids(scope_type="stop") == [active.id]
    assert await ids(inactive_type="all_service") == [planned.id, ended.id]
    page = await provider.list_suspensions(scope, Query(q="market"))
    assert [item.id for item in page.items] == [active.id]

    edited = await provider.upsert_suspension(
        scope,
        _suspension("Market day (moved)", NOW, SuspensionScopeType.STOP, [stop.id]),
        ACTOR,
        active.id,
    )
    read = await provider.get_suspension(scope, active.id)
    assert (edited.id, read.title, read.inactive_type) == (
        active.id,
        "Market day (moved)",
        SuspensionInactiveType.ALL_SERVICE,
    )
    assert read.created_by == ACTOR.user_id
    with pytest.raises(NotFoundError):
        await provider.get_suspension(scope, "no-such-suspension")
    with pytest.raises(NotFoundError):
        await provider.get_suspension(world.scope(region_id="no-such-region"), active.id)


async def test_targets_dates_and_times_are_checked(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    stop = (await provider.list_stops(scope, Query())).items[0]

    with pytest.raises(ProviderValidationError) as unknown:
        await provider.upsert_suspension(
            scope,
            _suspension(
                "Bad", NOW, SuspensionScopeType.VEHICLE, [world.foreign_vehicle_id, stop.id]
            ),
            ACTOR,
        )
    with pytest.raises(ProviderValidationError) as order:
        await provider.upsert_suspension(
            scope,
            _suspension("Bad", (NOW[1], NOW[0]), time_from="10:00", time_to="09:00"),
            ACTOR,
        )

    assert [(e.field, e.code) for e in unknown.value.errors] == [("target_ids.1", "unknown_target")]
    assert [(e.field, e.code) for e in order.value.errors] == [
        ("date_to", "date_order"),
        ("time_to", "time_order"),
    ]
    assert (await provider.list_suspensions(scope, Query())).total == 0


async def test_in_effect_now_and_no_staff_call_at_a_suspended_stop(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    stops = [
        stop
        for stop in (await provider.list_stops(scope, Query(page_size=100))).items
        if stop.call_type in ("on_demand", "both") and stop.status != "inactive"
    ]
    closed = await provider.upsert_suspension(
        scope, _suspension("Closed stop", NOW, SuspensionScopeType.STOP, [stops[0].id]), ACTOR
    )
    await provider.upsert_suspension(scope, _suspension("Later", LATER), ACTOR)
    rider = (await provider.list_passengers(scope, Query(filters={"status": "active"}))).items[0]

    in_effect = await provider.suspensions_in_effect(world.scope(operator=True))
    with pytest.raises(ProviderValidationError) as refused:
        await provider.create_call(
            scope,
            CallIn(
                passenger_id=rider.id,
                booking_type=BookingType.ON_DEMAND,
                pickup_stop_id=stops[0].id,
                dropoff_stop_id=stops[3].id,
            ),
            ACTOR,
        )

    assert [item.id for item in in_effect] == [closed.id]
    (error,) = refused.value.errors
    assert (error.field, error.code, error.params) == (
        "pickup_stop_id",
        "service_suspended",
        {"title": "Closed stop"},
    )
