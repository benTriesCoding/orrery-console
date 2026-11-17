"""The provider contract for stop writes (Phase 11.3, FR-MAP-07; requirements 6.2).

Every provider reads one stop and stores new and edited stops of a region: the code is
unique in the region whatever its case (code_taken), the service area must be one of the
region's (unknown_area). A stop of another region, or a region outside the scope, is not
found. Operator scopes see the whole network.
"""

import pytest

from app.providers.errors import NotFoundError, ProviderValidationError
from app.schemas.enums import StopCallType, StopCategory, StopStatus
from app.schemas.network import StopIn
from app.schemas.query import Query
from tests.contract.conftest import ContractWorld


def _new_stop(lat: float, lng: float) -> StopIn:
    return StopIn(
        code="CT1",
        name={"en": "Contract Stop"},
        lat=lat,
        lng=lng,
        call_type=StopCallType.BOTH,
        category=StopCategory.NEW,
        status=StopStatus.TEMPORARY,
    )


async def test_stops_are_read_created_moved_and_edited(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    first = (await provider.list_stops(scope, Query())).items[0]
    data = _new_stop(first.lat, first.lng)

    created = await provider.upsert_stop(scope, data)
    read = await provider.get_stop(world.scope(operator=True), created.id)
    moved = await provider.upsert_stop(
        scope,
        data.model_copy(update={"lat": first.lat + 0.001, "status": StopStatus.INACTIVE}),
        read.id,
    )
    found = await provider.list_stops(scope, Query(q="contract stop"))

    assert created.region_id == world.region_id
    assert read.model_dump(include=set(StopIn.model_fields)) == data.model_dump()
    assert (moved.id, moved.lat, moved.status) == (created.id, first.lat + 0.001, "inactive")
    assert [stop.id for stop in found.items] == [created.id]


async def test_stop_codes_are_unique_and_areas_belong_to_the_region(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    first = (await provider.list_stops(scope, Query())).items[0]
    data = _new_stop(first.lat, first.lng)

    for bad in (
        data.model_copy(update={"code": first.code.lower()}),
        data.model_copy(update={"service_area_id": "no-such-area"}),
    ):
        with pytest.raises(ProviderValidationError) as caught:
            await provider.upsert_stop(scope, bad)
        assert caught.value.errors[0].code in ("code_taken", "unknown_area")


async def test_stops_respect_the_scope(world: ContractWorld) -> None:
    provider = world.provider
    first = (await provider.list_stops(world.scope(), Query())).items[0]
    data = StopIn.model_validate(first.model_dump(include=set(StopIn.model_fields)))
    elsewhere = world.scope(region_id="no-such-region")

    attempts = [
        provider.get_stop(world.scope(), "no-such-stop"),
        provider.get_stop(elsewhere, first.id),
        provider.upsert_stop(world.scope(), data, "no-such-stop"),
        provider.upsert_stop(elsewhere, data, first.id),
    ]

    for attempt in attempts:
        with pytest.raises(NotFoundError):
            await attempt
