"""Security headers on every response (NFR-SEC-07)."""

from collections.abc import AsyncIterator

import httpx
import pytest

from app.core.db import dispose_engine
from app.core.headers import app_policy, tile_source
from app.main import create_app

STATIC_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "same-origin",
}


def _directives(policy: str) -> dict[str, str]:
    return {part.split(" ", 1)[0]: part.split(" ", 1)[1] for part in policy.split("; ")}


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://tile.openstreetmap.org/{z}/{x}/{y}.png", "https://tile.openstreetmap.org"),
        ("https://{s}.tile.example.org/{z}/{x}/{y}.png", "https://*.tile.example.org"),
        ("http://localhost:8080/tiles/{z}/{x}/{y}.png", "http://localhost:8080"),
        ("https://{z}.bad.example/{x}.png", None),
        ("not a url", None),
    ],
)
def test_tile_source(url: str, expected: str | None) -> None:
    assert tile_source(url) == expected


def test_app_policy_allows_only_self_and_the_tile_host() -> None:
    policy = _directives(app_policy("https://tiles.example.net/{z}/{x}/{y}.png"))

    assert policy["default-src"] == "'self'"
    assert policy["script-src"] == "'self'"  # no inline scripts, no CDNs
    assert policy["img-src"] == "'self' data: https://tiles.example.net"
    assert policy["connect-src"] == "'self'"
    assert policy["frame-ancestors"] == "'none'"
    assert policy["object-src"] == "'none'"


async def test_api_responses_carry_every_header(client: httpx.AsyncClient) -> None:
    for path in ("/api/v1/health", "/api/v1/openapi.json", "/api/v1/does-not-exist"):
        response = await client.get(path)

        for name, value in STATIC_HEADERS.items():
            assert response.headers[name] == value, (path, name)
        policy = _directives(response.headers["content-security-policy"])
        assert policy["script-src"] == "'self'", path
        assert "https://tile.openstreetmap.org" in policy["img-src"], path
        assert policy["frame-ancestors"] == "'none'", path


async def test_docs_get_a_policy_that_lets_swagger_load(client: httpx.AsyncClient) -> None:
    response = await client.get("/docs")

    assert response.status_code == 200
    policy = _directives(response.headers["content-security-policy"])
    assert "https://cdn.jsdelivr.net" in policy["script-src"]
    assert "https://cdn.jsdelivr.net" in policy["style-src"]
    assert policy["frame-ancestors"] == "'none'"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.fixture
async def crashing_client(database_url: str) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()

    @app.get("/api/v1/crash")
    async def crash() -> None:
        raise RuntimeError("boom")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    await dispose_engine()


async def test_even_unexpected_errors_carry_the_headers(
    crashing_client: httpx.AsyncClient,
) -> None:
    response = await crashing_client.get("/api/v1/crash")

    assert response.status_code == 500
    for name, value in STATIC_HEADERS.items():
        assert response.headers[name] == value
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
