from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from langchain_core.messages import AIMessage, ToolMessage

from app.agent.investigator.errors import InvestigationTimedOut
from app.agent.investigator.models import (
    Diagnosis,
    Evidence,
    InvestigationOutcome,
    InvestigationResult,
)
from app.agent.investigator.runner import Investigator
from app.api.api import create_api
from app.models.incident import Incident

INCIDENT_PAYLOAD = {
    "summary": "Repeated restarts",
    "affected_resources": [
        {"api_version": "v1", "kind": "Pod", "name": "web-123", "namespace": "aiops-lab"},
        {"api_version": "v1", "kind": "Node", "name": "worker-03", "scope": "cluster"},
        {
            "api_version": "apps/v1",
            "kind": "Deployment",
            "name": "web",
            "namespace": "frontend",
        },
    ],
}
INCIDENT = Incident(**INCIDENT_PAYLOAD)
DIAGNOSIS = Diagnosis(
    probable_cause="The application process is restarting.",
    confidence="medium",
    evidence=[
        Evidence(
            tool_call_id="call-1",
            action="Read pod status",
            finding="The pod has restarted.",
            relevance="The restart matches the alert.",
        )
    ],
    uncertainty=["The previous container logs are unavailable."],
)


def result() -> InvestigationResult:
    return InvestigationResult(
        incident=INCIDENT,
        diagnosis=DIAGNOSIS,
        tool_calls=1,
        model_calls=2,
        outcome=InvestigationOutcome(status="completed"),
    )


async def post_incident(app, payload=INCIDENT_PAYLOAD, *, headers=None):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post("/incidents", json=payload, headers=headers)


@pytest.mark.asyncio
async def test_api_returns_structured_investigation_result():
    async def complete(state, config):
        return {**state, "diagnosis": DIAGNOSIS, "counts": {"tool": 1, "model": 2}}

    graph = Mock(ainvoke=AsyncMock(side_effect=complete))
    api = create_api(Investigator(graph), allowed_namespaces={"aiops-lab", "frontend"})
    response = await post_incident(api)

    assert response.status_code == 200
    body = response.json()
    assert body["incident"] == INCIDENT.model_dump(mode="json")
    assert body["incident"]["affected_resources"][0]["scope"] == "namespaced"
    assert body["outcome"]["status"] == "completed"
    assert body["diagnosis"]["probable_cause"] == DIAGNOSIS.probable_cause
    assert body["tool_calls"] == 1
    assert body["model_calls"] == 2
    graph.ainvoke.assert_awaited_once()
    assert graph.ainvoke.await_args.args[0]["incident"] == INCIDENT


@pytest.mark.asyncio
async def test_api_returns_tool_trace_only_when_requested():
    messages = [
        AIMessage(
            content="",
            tool_calls=[
                {"id": "call-1", "name": "read_pod", "args": {"pod": "web-123"}},
                {"id": "call-2", "name": "read_logs", "args": {"pod": "web-123"}},
            ],
        ),
        ToolMessage(content="Running", tool_call_id="call-1"),
        ToolMessage(content="Tool error details", tool_call_id="call-2", status="error"),
    ]

    trace = [
        {
            "type": "ai",
            "content": "",
            "tool_calls": [
                {"id": "call-1", "name": "read_pod"},
                {"id": "call-2", "name": "read_logs"},
            ],
        },
        {"type": "tool", "content": "Running", "tool_call_id": "call-1", "status": "success"},
        {"type": "tool", "content": "[redacted]", "tool_call_id": "call-2", "status": "error"},
    ]

    async def complete(state, config):
        return {
            **state,
            "diagnosis": DIAGNOSIS,
            "messages": messages,
            "counts": {"tool": 2, "model": 2},
        }

    api = create_api(Investigator(Mock(ainvoke=complete), {"aiops-lab"}))

    baseline = await post_incident(api)
    assert baseline.status_code == 200
    assert "trace" not in baseline.json()
    disabled = await post_incident(api, headers={"X-Debug-Trace": "false"})
    assert disabled.status_code == 200
    assert disabled.json() == baseline.json()

    enabled = await post_incident(api, headers={"X-Debug-Trace": "true"})
    assert enabled.status_code == 200
    assert enabled.json() == {
        **baseline.json(),
        "trace": trace,
    }


@pytest.mark.asyncio
async def test_api_rejects_an_invalid_debug_trace_header():
    investigator = Mock(allowed_namespaces={"aiops-lab"}, investigate=AsyncMock())
    response = await post_incident(create_api(investigator), headers={"X-Debug-Trace": "invalid"})

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["header", "X-Debug-Trace"]
    investigator.investigate.assert_not_awaited()


@pytest.mark.asyncio
async def test_api_rejects_invalid_input_before_calling_investigator():
    investigator = Mock(investigate=AsyncMock())
    api = create_api(investigator, allowed_namespaces={"aiops-lab"})
    response = await post_incident(api, {**INCIDENT_PAYLOAD, "affected_resources": []})

    assert response.status_code == 422
    investigator.investigate.assert_not_awaited()


@pytest.mark.asyncio
async def test_api_returns_forbidden_for_disallowed_namespace():
    investigator = Mock(investigate=AsyncMock())
    api = create_api(investigator, allowed_namespaces={"aiops-lab"})
    response = await post_incident(api)

    assert response.status_code == 403
    assert response.json() == {"detail": "Incident namespace is not allowed"}
    investigator.investigate.assert_not_awaited()


@pytest.mark.asyncio
async def test_api_maps_investigation_timeout_to_gateway_timeout():
    investigator = Mock(investigate=AsyncMock(side_effect=InvestigationTimedOut()))
    api = create_api(investigator, allowed_namespaces={"aiops-lab", "frontend"})
    response = await post_incident(api)

    assert response.status_code == 504
    assert response.json() == {"detail": "Gateway Timeout"}
