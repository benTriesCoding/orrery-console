"""Validation errors and unexpected crashes are reported safely (requirements 7.1, NFR-PRIV-03)."""

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI, Query

from app.core.errors import PROBLEM_JSON
from app.main import create_app


@pytest.fixture
async def app_with_test_routes(database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    app: FastAPI = create_app()

    @app.get("/test/validate")
    async def validate(page: int = Query(ge=1), name: str = Query(min_length=3)) -> dict[str, str]:
        return {}

    @app.get("/test/crash")
    async def crash() -> None:
        raise RuntimeError("internal detail that must not leak")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


async def test_validation_error_lists_fields_without_input(
    app_with_test_routes: httpx.AsyncClient,
) -> None:
    response = await app_with_test_routes.get("/test/validate?page=0&name=010-1234-5678x")

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM_JSON
    body = response.json()
    assert body["type"] == "urn:orrery:problem:validation"
    assert [error["field"] for error in body["errors"]] == ["page"]
    assert body["errors"][0]["code"] == "greater_than_equal"
    assert body["errors"][0]["params"] == {"ge": 1}
    assert "010-1234" not in response.text  # submitted values are never echoed


async def test_crash_returns_500_without_internals(
    app_with_test_routes: httpx.AsyncClient,
) -> None:
    response = await app_with_test_routes.get("/test/crash")

    assert response.status_code == 500
    assert response.headers["content-type"] == PROBLEM_JSON
    assert response.json()["title"] == "Internal Server Error"
    assert "internal detail" not in response.text
