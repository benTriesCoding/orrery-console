"""FastAPI application entry point.

Run from the backend/ folder:
    uvicorn app.main:app --reload --port 8000
"""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.routing import APIRoute
from pydantic import TypeAdapter

from app.admin.runner import ChangeRunner
from app.api.v1.router import api_router
from app.core.config import API_V1_PREFIX, APP_VERSION, get_settings
from app.core.db import dispose_engine, get_sessionmaker
from app.core.errors import register_exception_handlers
from app.core.headers import SecurityHeadersMiddleware
from app.core.logs import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.providers.factory import get_provider
from app.schemas.live import LiveMessage


def _operation_id(route: APIRoute) -> str:
    """Clean operation IDs (e.g. "get_health") for the generated frontend client (R-3)."""
    return route.name


def _with_live_messages(build: Callable[[], dict[str, Any]]) -> Callable[[], dict[str, Any]]:
    """Add the WebSocket messages (requirements 7.3) to the OpenAPI components as "LiveMessage".

    OpenAPI cannot describe a WebSocket, so without this the frontend would have to
    write the message types by hand (R-3). The schema is built once and cached.
    """
    added = False

    def openapi() -> dict[str, Any]:
        nonlocal added
        schema = build()  # FastAPI caches it; it is changed in place only once
        if not added:
            messages = TypeAdapter(LiveMessage).json_schema(
                ref_template="#/components/schemas/{model}", mode="serialization"
            )
            components = schema.setdefault("components", {}).setdefault("schemas", {})
            for name, definition in messages.pop("$defs", {}).items():
                components.setdefault(name, definition)
            components["LiveMessage"] = messages
            added = True
        return schema

    return openapi


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Code that runs once at startup (before yield) and once at shutdown (after)."""
    provider = get_provider()
    await provider.start()
    # Scheduled changes (FR-ADM-01): applied when due, checked every CHANGE_CHECK_SECONDS.
    changes = ChangeRunner(get_sessionmaker(), provider, get_settings().change_check_seconds)
    changes.start()
    yield
    await changes.stop()
    await provider.close()
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()  # fails fast here if .env is invalid
    configure_logging(settings.log_level)

    app = FastAPI(
        title=f"{settings.brand_name} API",
        version=APP_VERSION,
        openapi_url=f"{API_V1_PREFIX}/openapi.json",
        docs_url="/docs",
        redoc_url=None,
        generate_unique_id_function=_operation_id,
        lifespan=lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    # Added last = runs first and wraps everything, so even 500 responses get the headers.
    app.add_middleware(SecurityHeadersMiddleware, tile_url=settings.map_tile_url)
    register_exception_handlers(app)
    app.include_router(api_router, prefix=API_V1_PREFIX)
    app.openapi = _with_live_messages(app.openapi)  # type: ignore[method-assign]
    return app


app = create_app()
