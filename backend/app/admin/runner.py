"""The background task that applies scheduled changes when they are due (FR-ADM-01).

Started and stopped with the app (main.py lifespan); it checks every CHECK_SECONDS, so a
change applies within that many seconds of its apply_at. It runs whichever provider is
active: the changes are console data, applied through the provider contract.
"""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin.apply import apply_due_changes
from app.providers.base import DispatchProvider

logger = logging.getLogger("orrery.changes")

CHECK_SECONDS = 15.0


class ChangeRunner:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        provider: DispatchProvider,
        interval: float = CHECK_SECONDS,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._provider = provider
        self._interval = interval
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="scheduled-changes")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run(self) -> None:
        while True:
            try:
                await apply_due_changes(self._sessionmaker, self._provider, datetime.now(UTC))
            except Exception:  # keep checking; the next round tries again
                logger.exception("scheduled_changes_check_failed")
            await asyncio.sleep(self._interval)
