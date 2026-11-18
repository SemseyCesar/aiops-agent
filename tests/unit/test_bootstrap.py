from unittest.mock import AsyncMock, MagicMock, Mock

import pytest

from app.bootstrap import bootstrap
from app.config import Settings


@pytest.mark.asyncio
async def test_bootstrap_uses_model_settings_for_both_models(monkeypatch):
    settings = Settings.model_validate({
        "investigator": {
            "model": {
                "model_name": "custom-model",
                "model_provider": "openai",
                "base_url": "http://model-server:8000/v1",
            },
            "mcp_server_url": "http://mcp-server:8080/mcp",
        }
    })
    investigation_factory = Mock()
    diagnosis_factory = Mock()
    graph_factory = MagicMock()
    graph_factory.__getitem__.return_value = graph_factory
    get_tools = AsyncMock(return_value=[])
    monkeypatch.setattr("app.bootstrap.init_investigation_model", investigation_factory)
    monkeypatch.setattr("app.bootstrap.init_diagnosis_model", diagnosis_factory)
    monkeypatch.setattr("app.bootstrap.AgentInvestigatorGraph", graph_factory)
    monkeypatch.setattr("app.bootstrap.get_tools", get_tools)

    container = await bootstrap(settings)

    expected_options = settings.investigator.model.model_dump()
    investigation_factory.assert_called_once_with(**expected_options)
    diagnosis_factory.assert_called_once_with(**expected_options)
    get_tools.assert_awaited_once_with(settings.investigator.mcp_server_url)
    graph_factory.assert_called_once_with(
        investigator_model=investigation_factory.return_value,
        diagnosis_model=diagnosis_factory.return_value,
        tools=[],
        max_model_calls=settings.investigator.limits.max_model_calls,
    )
    assert container.investigator.limits == settings.investigator.limits
