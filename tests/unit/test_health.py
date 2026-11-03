from unittest.mock import Mock

import httpx
import pytest

from app.config import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_health_is_public_and_returns_typed_response():
    app = create_app(Settings(_env_file=None, environment="test"), investigator=Mock())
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
    app = create_app(Settings(_env_file=None, environment="test"), investigator=Mock())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/incidents")
    assert response.status_code == 405


def test_app_factory_injects_settings():
    settings = Settings(_env_file=None, app_name="test-agent", environment="test")
    investigator = Mock()
    app = create_app(settings, investigator=investigator)
    assert app.title == "test-agent"
    assert app.state.settings is settings
    assert app.state.investigator is investigator
