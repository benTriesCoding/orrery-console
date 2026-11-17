"""The live event bus: one publisher, many subscribers, in the API process (R-4, FR-SIM-08).

The provider publishes what changed (MockProvider: one RegionUpdate per region and
tick); every open live stream subscribes and gets its own queue. Publishing never
waits: a subscriber whose queue is full (it fell too far behind) is dropped, and its
next get() raises SubscriberOverflow, so memory stays bounded however slow a client is.
The WebSocket then closes and the client reconnects with a fresh snapshot.
"""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

DEFAULT_QUEUE_SIZE = 300  # updates; at one tick per second, five minutes of backlog


class SubscriberOverflow(Exception):
    """The subscriber fell too far behind and was dropped."""


class Subscription[T]:
    def __init__(self, maxsize: int) -> None:
        self._queue: asyncio.Queue[T] = asyncio.Queue(maxsize=maxsize)
        self.overflowed = False

    def offer(self, item: T) -> bool:
        """Queue an item without waiting. False (and marked overflowed) if the queue is full."""
        try:
            self._queue.put_nowait(item)
        except asyncio.QueueFull:
            self.overflowed = True
            return False
        return True

    async def get(self) -> T:
        if self.overflowed:
            raise SubscriberOverflow
        return await self._queue.get()


class EventBus[T]:
    def __init__(self, queue_size: int = DEFAULT_QUEUE_SIZE) -> None:
        self._queue_size = queue_size
        self._subscribers: list[Subscription[T]] = []

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def publish(self, item: T) -> None:
        """Hand the item to every subscriber (never waits)."""
        for subscription in list(self._subscribers):
            if not subscription.offer(item):
                self._subscribers.remove(subscription)

    @contextmanager
    def subscribe(self) -> Iterator[Subscription[T]]:
        """Receive everything published from now on, until the with-block ends."""
        subscription: Subscription[T] = Subscription(self._queue_size)
        self._subscribers.append(subscription)
        try:
            yield subscription
        finally:
            if subscription in self._subscribers:
                self._subscribers.remove(subscription)
