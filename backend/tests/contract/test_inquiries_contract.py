"""The provider contract for riders' inquiries (Phase 8.4, FR-CS-04; requirements 6.2).

Every provider lists a region's inquiries newest first with the rider's public ID, filters
them, reads one, and stores staff's answer with who answered and when. The mock's riders
write a few a day, so the world runs a simulated day first.
"""

import pytest

from app.providers.errors import NotFoundError
from app.schemas.enums import InquiryStatus, Role
from app.schemas.query import Actor, Query
from tests.contract.conftest import ContractWorld

ACTOR = Actor(user_id="contract-counselor", role=Role.COUNSELOR)


async def test_inquiries_are_listed_read_and_answered(world: ContractWorld) -> None:
    provider = world.provider
    scope = world.scope()
    await world.advance(24 * 60)

    every = await provider.list_inquiries(scope, Query(page_size=100))
    first = every.items[0]
    one = await provider.get_inquiry(scope, first.id)
    answered = await provider.answer_inquiry(scope, first.id, "Thank you, done.", ACTOR)
    done = await provider.list_inquiries(scope, Query(filters={"status": "answered"}))
    own = await provider.list_inquiries(scope, Query(filters={"passenger_id": first.passenger_id}))

    assert every.total == len(every.items) > 0
    created = [inquiry.created_at for inquiry in every.items]
    assert created == sorted(created, reverse=True)
    assert all(inquiry.passenger_public_id and inquiry.title for inquiry in every.items)
    assert one.id == first.id and one.body == first.body
    assert (answered.status, answered.answer, answered.answered_by) == (
        InquiryStatus.ANSWERED,
        "Thank you, done.",
        ACTOR.user_id,
    )
    assert answered.answered_at is not None
    assert [inquiry.id for inquiry in done.items] == [first.id]
    assert {inquiry.passenger_id for inquiry in own.items} == {first.passenger_id}
    for attempt in (
        provider.get_inquiry(scope, "no-such-inquiry"),
        provider.answer_inquiry(scope, "no-such-inquiry", "x", ACTOR),
        provider.list_inquiries(world.scope(region_id="no-such-region"), Query()),
    ):
        with pytest.raises(NotFoundError):
            await attempt
