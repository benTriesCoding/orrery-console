"""The provider contract for service areas (Phase 11.1, FR-MAP-01..03; requirements 6.2).

Every provider lists a region's areas as pages (filter kind, search in name and
description, sort kind or created_at), reads one, and stores new and edited areas. An area
of another region, or a region outside the scope, is not found. The network is shared by
every operator, so operator scopes see every area.
"""

import pytest

from app.providers.errors import NotFoundError
from app.schemas.enums import AreaKind, SortDirection
from app.schemas.network import ServiceAreaIn
from app.schemas.query import Query, SortSpec
from tests.contract.conftest import ContractWorld


async def test_areas_are_listed_as_pages(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()

    every = await provider.list_service_areas(scope, Query(page_size=100))
    own = await provider.list_service_areas(world.scope(operator=True), Query(page_size=100))
    first = await provider.list_service_areas(scope, Query(page=1, page_size=10))
    beyond = await provider.list_service_areas(scope, Query(page=1000, page_size=10))
    kind = every.items[0].kind
    one_kind = await provider.list_service_areas(scope, Query(filters={"kind": kind.value}))
    newest = await provider.list_service_areas(
        scope, Query(sort=[SortSpec(field="created_at", direction=SortDirection.DESC)])
    )
    word = next(iter(every.items[0].name.values())).split()[0]
    found = await provider.list_service_areas(scope, Query(q=word.upper(), q_field="name"))

    assert every.total == len(every.items) > 0
    assert {area.region_id for area in every.items} == {world.region_id}
    assert [area.id for area in own.items] == [area.id for area in every.items]
    assert (first.page, first.page_size, first.total) == (1, 10, every.total)
    assert beyond.items == [] and beyond.total == every.total
    assert one_kind.items and {area.kind for area in one_kind.items} == {kind}
    created = [area.created_at for area in newest.items]
    assert created == sorted(created, reverse=True)
    assert every.items[0].id in {area.id for area in found.items}


async def test_areas_are_read_created_and_edited(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    template = (await provider.list_service_areas(scope, Query())).items[0]
    new = ServiceAreaIn(
        name={"en": "Contract test area"},
        kind=AreaKind.OTHER,
        description="Created by the contract tests",
        geometry=template.geometry,
        visible_on_map=False,
    )

    created = await provider.upsert_service_area(scope, new)
    read = await provider.get_service_area(scope, created.id)
    edited = await provider.upsert_service_area(
        scope, new.model_copy(update={"visible_on_map": True, "kind": AreaKind.RESTRICTED}), read.id
    )
    listed = await provider.list_service_areas(scope, Query(page_size=100))

    assert created.region_id == world.region_id
    assert read.model_dump(include=set(ServiceAreaIn.model_fields)) == new.model_dump()
    assert (edited.id, edited.visible_on_map, edited.kind) == (
        created.id,
        True,
        AreaKind.RESTRICTED,
    )
    assert edited.geometry == template.geometry
    assert edited in listed.items


async def test_areas_respect_the_scope(world: ContractWorld) -> None:
    provider = world.provider
    area = (await provider.list_service_areas(world.scope(), Query())).items[0]
    data = ServiceAreaIn.model_validate(area.model_dump(include=set(ServiceAreaIn.model_fields)))
    elsewhere = world.scope(region_id="no-such-region")

    attempts = [
        provider.get_service_area(world.scope(), "no-such-area"),
        provider.get_service_area(elsewhere, area.id),
        provider.upsert_service_area(world.scope(), data, "no-such-area"),
        provider.upsert_service_area(elsewhere, data, area.id),
        provider.list_service_areas(elsewhere, Query()),
    ]

    for attempt in attempts:
        with pytest.raises(NotFoundError):
            await attempt
