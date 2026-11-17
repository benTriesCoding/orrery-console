"""GET /api/v1/health and the shared error format (NFR-OBS-02, requirements 7.1)."""

import httpx

from app.core.errors import PROBLEM_JSON


async def test_health_ok_when_seeded(seeded_database: str, client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["provider"] == "mock"
    assert set(body["checks"]) == {"api", "database", "provider"}
    assert all(check["status"] == "ok" for check in body["checks"].values())


async def test_health_degraded_without_seed(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["checks"]["provider"]["status"] == "degraded"


async def test_unknown_path_is_problem_json_with_request_id(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "test-123"})

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM_JSON
    assert response.headers["x-request-id"] == "test-123"
    assert response.json() == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "request_id": "test-123",
    }
