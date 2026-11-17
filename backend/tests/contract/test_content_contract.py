"""The provider contract for rider-app content (Phase 10.2, FR-APP-01; requirements 6.2).

App content is console data (D-145); only Publish reaches the dispatch system. Every
provider accepts a region's new list of one kind (an empty list too) and says when the
region is unknown or out of scope.
"""

from datetime import UTC, datetime

import pytest

from app.core.db import new_id
from app.providers.errors import NotFoundError
from app.schemas.content import ContentItem
from app.schemas.enums import ContentKind, ContentStatus
from tests.contract.conftest import ContractWorld


def _item(region_id: str, kind: ContentKind, title: str) -> ContentItem:
    now = datetime(2026, 10, 5, tzinfo=UTC)
    return ContentItem(
        id=new_id(),
        region_id=region_id,
        created_at=now,
        updated_at=now,
        kind=kind,
        locale="en",
        title=title,
        status=ContentStatus.ON,
        sort_order=1,
    )


async def test_publish_accepts_a_list_and_an_empty_one(world: ContractWorld) -> None:
    provider = world.provider
    items = [_item(world.region_id, ContentKind.BANNER, title) for title in ("One", "Two")]

    await provider.publish_content(world.scope(), ContentKind.BANNER, items)
    await provider.publish_content(world.scope(), ContentKind.SPOT_BUBBLE, [])

    assert (await provider.capabilities()).publish_content


async def test_publish_respects_the_scope(world: ContractWorld) -> None:
    with pytest.raises(NotFoundError):
        await world.provider.publish_content(
            world.scope(region_id="no-such-region"), ContentKind.POPUP, []
        )
