"""The ONLY place that decides which provider runs (R-1), from ORRERY_PROVIDER.

Every call to an async provider method is logged with its duration
(NFR-OBS-01): {"msg": "provider_call", "method": "list_vehicles", "ms": 3.2, "ok": true}.
"""

import functools
import inspect
import logging
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Any, cast

from app.core.config import get_settings
from app.providers.base import DispatchProvider
from app.providers.external.provider import ExternalProvider
from app.providers.mock.provider import MockProvider

logger = logging.getLogger("orrery.provider")

PROVIDERS: dict[str, Callable[[], DispatchProvider]] = {
    "mock": MockProvider,
    "external": ExternalProvider,
}


class _TimedProvider:
    """Wraps a provider and logs how long each async method call takes."""

    def __init__(self, inner: DispatchProvider) -> None:
        self._inner = inner

    def __getattr__(self, attribute: str) -> Any:
        value = getattr(self._inner, attribute)
        if not inspect.iscoroutinefunction(value):
            return value  # plain attributes (name) and stream_events pass through

        @functools.wraps(value)
        async def timed(*args: Any, **kwargs: Any) -> Any:
            started = time.perf_counter()
            ok = False
            try:
                result = await value(*args, **kwargs)
                ok = True
                return result
            finally:
                logger.info(
                    "provider_call",
                    extra={
                        "provider": self._inner.name,
                        "method": attribute,
                        "ms": round((time.perf_counter() - started) * 1000, 2),
                        "ok": ok,
                    },
                )

        return timed


def build_provider(kind: str) -> DispatchProvider:
    """Create a provider by name, wrapped with call timing."""
    try:
        factory = PROVIDERS[kind]
    except KeyError as exc:
        raise ValueError(f"unknown provider {kind!r}; expected one of {sorted(PROVIDERS)}") from exc
    return cast(DispatchProvider, _TimedProvider(factory()))


@lru_cache
def get_provider() -> DispatchProvider:
    """The app's provider. Also a FastAPI dependency: Depends(get_provider)."""
    return build_provider(get_settings().orrery_provider)
