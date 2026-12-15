import logging
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from app.agent.investigator.models import Diagnosis
from app.api.api import create_api
from app.models.investigation import InvestigationResult
from app.services.investigation import InvestigationTimedOut

ALERT = {
    "status": "firing",
    "labels": {"alertname": "KubePodCrashLooping", "namespace": "allowed", "pod": "web-123"},
    "annotations": {"summary": "Pod is restarting"},
    "startsAt": "2026-01-01T00:00:00Z",
    "endsAt": "2026-01-01T01:00:00Z",
    "generatorURL": "https://prometheus.example/alert",
    "fingerprint": "abc123",
}
NOTIFICATION = {
    "version": "4",
    "groupKey": "group-1",
    "truncatedAlerts": 0,
    "status": "firing",
    "receiver": "webhook",
    "groupLabels": {},
    "commonLabels": {},
    "commonAnnotations": {},
    "externalURL": "https://alertmanager.example",
    "alerts": [ALERT],
}


async def post_notification(investigator, payload=NOTIFICATION):
    app = create_api(investigator, allowed_namespaces={"allowed"})
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post("/webhooks/alertmanager", json=payload)


@pytest.mark.asyncio
async def test_firing_alert_starts_investigation_and_returns_result():
    async def investigate(incident):
        return InvestigationResult(
            incident=incident,
            diagnosis=Diagnosis(
                probable_cause="The pod is restarting",
                confidence="medium",
                evidence=[],
                uncertainty=["Cause is unknown"],
            ),
            tool_calls=1,
            model_calls=2,
        )

    investigator = Mock(investigate=AsyncMock(side_effect=investigate))
    response = await post_notification(investigator)

    assert response.status_code == 202
    incident = investigator.investigate.await_args.args[0]
    investigator.investigate.assert_awaited_once()
    assert incident.affected_resources[0].name == "web-123"
    assert incident.affected_resources[0].namespace == "allowed"
    assert response.json()["incident"] == incident.model_dump(mode="json")
    assert response.json()["diagnosis"]["probable_cause"] == "The pod is restarting"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "alert",
    [
        pytest.param({**ALERT, "status": "resolved"}, id="resolved"),
        pytest.param({**ALERT, "labels": {"alertname": "HighLoad"}}, id="no-affected-resources"),
    ],
)
async def test_notification_without_investigable_alerts_returns_no_investigation_response(alert):
    investigator = Mock(investigate=AsyncMock())
    payload = {**NOTIFICATION, "status": alert["status"], "alerts": [alert]}

    response = await post_notification(investigator, payload)

    assert response.status_code == 200
    assert response.json() == {
        "message": "No investigation started: no firing alerts or identifiable affected resources."
    }
    investigator.investigate.assert_not_awaited()


@pytest.mark.asyncio
async def test_disallowed_namespace_is_rejected():
    investigator = Mock(investigate=AsyncMock())
    alert = {**ALERT, "labels": {**ALERT["labels"], "namespace": "other"}}

    response = await post_notification(investigator, {**NOTIFICATION, "alerts": [alert]})

    assert response.status_code == 403
    assert response.json() == {"detail": "Incident namespace is not allowed"}
    investigator.investigate.assert_not_awaited()


@pytest.mark.asyncio
async def test_investigation_timeout_returns_gateway_timeout():
    investigator = Mock(investigate=AsyncMock(side_effect=InvestigationTimedOut()))

    response = await post_notification(investigator)

    assert response.status_code == 504
    assert response.json() == {"detail": "Gateway Timeout"}
    investigator.investigate.assert_awaited_once()


@pytest.mark.asyncio
async def test_invalid_notification_is_rejected_before_investigation():
    investigator = Mock(investigate=AsyncMock())

    response = await post_notification(investigator, {**NOTIFICATION, "version": "3"})

    assert response.status_code == 422
    investigator.investigate.assert_not_awaited()


@pytest.mark.asyncio
async def test_truncated_notification_is_logged_and_processed(caplog):
    investigator = Mock(investigate=AsyncMock(side_effect=InvestigationTimedOut()))

    with caplog.at_level(logging.WARNING, logger="app.api.routes.alertmanager"):
        response = await post_notification(investigator, {**NOTIFICATION, "truncatedAlerts": 2})

    assert response.status_code == 504
    assert "notification is truncated" in caplog.text
    investigator.investigate.assert_awaited_once()
