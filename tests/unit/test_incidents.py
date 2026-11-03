from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from app.agent.investigator.models import InvestigationLimits
from app.agent.investigator.runner import Investigator
from app.config import Settings
from app.main import create_app, main
from app.models.incident import Incident
from mock.llms import MockModel
from mock.mcp_client import MockMCPClient

pytestmark = pytest.mark.asyncio
INCIDENT = {"namespace": "aiops-lab", "pod": "web-123", "summary": "Repeated restarts"}


async def post_incident(app, payload):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post("/incidents", json=payload)


async def test_default_endpoint_runs_offline_investigation(monkeypatch):
    monkeypatch.setattr("app.main.Settings", lambda: Settings(_env_file=None))
    app = main()
    response = await post_incident(app, INCIDENT)
    assert response.status_code == 200
    result = response.json()
    assert result["incident"] == INCIDENT
    assert result["outcome"]["status"] == "completed"
    assert result["tool_calls"] == 1
    assert result["model_calls"] == 2
    assert result["evidence"][0]["data"]["phase"] == "Running"
    assert result["diagnosis"]["evidence_ids"] == ["e1"]
    assert "mocked" in result["diagnosis"]["uncertainty"][-1]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {**INCIDENT, "summary": ""},
        {**INCIDENT, "namespace": "Bad Namespace"},
        {**INCIDENT, "pod": ""},
        {**INCIDENT, "unexpected": True},
    ],
)
async def test_invalid_incidents_do_not_call_agent(payload):
    investigator = Mock(allowed_namespaces={"aiops-lab"}, investigate=AsyncMock())
    app = create_app(Settings(_env_file=None), investigator=investigator)
    response = await post_incident(app, payload)
    assert response.status_code == 422
    investigator.investigate.assert_not_awaited()


async def test_disallowed_namespace_does_not_call_agent():
    investigator = Mock(allowed_namespaces={"aiops-lab"}, investigate=AsyncMock())
    app = create_app(Settings(_env_file=None), investigator=investigator)
    response = await post_incident(app, {**INCIDENT, "namespace": "default"})
    assert response.status_code == 403
    assert response.json() == {"detail": "Incident namespace is not allowed"}
    investigator.investigate.assert_not_awaited()


async def test_injected_agent_receives_shared_incident_and_returns_partial_result():
    model = Mock(decide=AsyncMock(side_effect=RuntimeError("private-provider-error")))
    investigator = Investigator(model, MockMCPClient({}), {"aiops-lab"})
    app = create_app(Settings(_env_file=None), investigator=investigator)
    response = await post_incident(app, INCIDENT)
    assert response.status_code == 200
    assert response.json()["outcome"]["status"] == "failed"
    assert "private-provider-error" not in response.text
    assert model.decide.call_args.args[0] == Incident(**INCIDENT)


async def test_limited_investigation_keeps_evidence_in_response():
    investigator = Investigator(
        MockModel(),
        MockMCPClient({"get_pod": {"phase": "Running"}}),
        {"aiops-lab"},
        InvestigationLimits(max_model_calls=1),
    )
    app = create_app(Settings(_env_file=None), investigator=investigator)
    response = await post_incident(app, INCIDENT)
    assert response.status_code == 200
    assert response.json()["outcome"]["status"] == "limited"
    assert response.json()["evidence"][0]["data"] == {"phase": "Running"}


async def test_selected_model_and_namespaces_are_used(monkeypatch):
    create_model = Mock(return_value=MockModel())
    monkeypatch.setattr("app.main.create_model", create_model)
    settings = Settings(_env_file=None, model_name="ollama:example", allowed_namespaces={"sandbox"})
    monkeypatch.setattr("app.main.Settings", lambda: settings)
    app = main()
    response = await post_incident(app, {**INCIDENT, "namespace": "sandbox"})
    assert response.status_code == 200
    create_model.assert_called_once_with("ollama:example")
