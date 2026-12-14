"""Health endpoint tests."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_check_happy_path(client: AsyncClient) -> None:
    """Verify /api/v1/health returns HTTP 200 and expected payload."""
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "roshan-hms-backend"


@pytest.mark.asyncio
async def test_openapi_schema_available(client: AsyncClient) -> None:
    """Verify OpenAPI JSON schema is served under /api/v1/openapi.json."""
    response = await client.get("/api/v1/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert "/api/v1/health" in schema["paths"]
