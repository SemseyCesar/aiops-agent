from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from app.agent.investigator.errors import InvestigationTimedOut
from app.agent.investigator.models import (
    Diagnosis,
    Evidence,
    InvestigationOutcome,
    InvestigationResult,
)
from app.api.api import create_api
from app.models.incident import Incident

INCIDENT_PAYLOAD = {"namespace": "aiops-lab", "pod": "web-123", "summary": "Repeated restarts"}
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


async def post_incident(app, payload=INCIDENT_PAYLOAD):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post("/incidents", json=payload)





@pytest.mark.asyncio
async def test_api_returns_structured_investigation_result():
    investigator = Mock(
        allowed_namespaces={"aiops-lab"}, investigate=AsyncMock(return_value=result())
    )
    api = create_api(investigator)
    response = await post_incident(api)

    assert response.status_code == 200
    body = response.json()
    assert body["incident"] == INCIDENT_PAYLOAD
    assert body["outcome"]["status"] == "completed"
    assert body["diagnosis"]["probable_cause"] == DIAGNOSIS.probable_cause
    assert body["tool_calls"] == 1
    assert body["model_calls"] == 2
    investigator.investigate.assert_awaited_once_with(INCIDENT)


@pytest.mark.asyncio
async def test_api_rejects_invalid_input_before_calling_investigator():
    investigator = Mock(allowed_namespaces={"aiops-lab"}, investigate=AsyncMock())
    api = create_api(investigator)
    response = await post_incident(api, {**INCIDENT_PAYLOAD, "pod": ""})

    assert response.status_code == 422
    investigator.investigate.assert_not_awaited()


@pytest.mark.asyncio
async def test_api_returns_forbidden_for_disallowed_namespace():
    investigator = Mock(allowed_namespaces={"aiops-lab"}, investigate=AsyncMock())
    api = create_api(investigator)
    response = await post_incident(
        api, {**INCIDENT_PAYLOAD, "namespace": "default"}
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Incident namespace is not allowed"}
    investigator.investigate.assert_not_awaited()


@pytest.mark.asyncio
async def test_api_maps_investigation_timeout_to_gateway_timeout():
    investigator = Mock(
        allowed_namespaces={"aiops-lab"},
        investigate=AsyncMock(side_effect=InvestigationTimedOut()),
    )
    api = create_api(investigator)
    response = await post_incident(api)

    assert response.status_code == 504
    assert response.json() == {"detail": "Gateway Timeout"}
