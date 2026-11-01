import httpx
import pytest

from app.config import Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_health_is_public_and_returns_typed_response():
    app = create_app(Settings(_env_file=None, environment="test"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert response.headers["content-type"] == "application/json"
        schema = (await client.get("/openapi.json")).json()
        assert "/health" in schema["paths"]
        assert "/incidents" not in schema["paths"]


@pytest.mark.asyncio
async def test_unimplemented_incident_route_returns_not_found():
    app = create_app(Settings(_env_file=None, environment="test"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/incidents")
    assert response.status_code == 404


def test_app_factory_injects_settings():
    settings = Settings(_env_file=None, app_name="test-agent", environment="test")
    app = create_app(settings)
    assert app.title == "test-agent"
    assert app.state.settings is settings
