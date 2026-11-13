from unittest.mock import Mock

import httpx
import pytest

from app.api.api import create_api


@pytest.mark.asyncio
async def test_health_is_public_and_returns_typed_response():
    app = create_api(investigator=Mock())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert response.headers["content-type"] == "application/json"
        schema = (await client.get("/openapi.json")).json()
        assert "/health" in schema["paths"]
        assert "post" in schema["paths"]["/incidents"]


@pytest.mark.asyncio
async def test_incidents_does_not_support_get():
    app = create_api(investigator=Mock())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/incidents")
    assert response.status_code == 405

