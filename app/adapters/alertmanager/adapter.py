"""Convert an Alertmanager notification into an existing Incident."""

from __future__ import annotations

import logging

from app.adapters.alertmanager.models import AlertmanagerAlert, AlertmanagerNotification
from app.adapters.alertmanager.resources import RESOURCE_TYPES, ResourceResolver
from app.models.incident import AffectedResource, Incident

logger = logging.getLogger(__name__)

_SUMMARY_LABELS = ("cluster", "namespace", *RESOURCE_TYPES, "container", "severity")


def _symptom(alert: AlertmanagerAlert) -> str:
    name = alert.labels.get("alertname") or "Unnamed alert"
    annotations = (
        " ".join(alert.annotations.get(key, "").split()) for key in ("summary", "description")
    )
    description = "; ".join(value for value in annotations if value)
    labels = ", ".join(
        f"{key}={alert.labels[key]}" for key in _SUMMARY_LABELS if alert.labels.get(key)
    )
    return f"{name}{f' ({labels})' if labels else ''}{f': {description}' if description else ''}"


def _summary(alerts: list[AlertmanagerAlert]) -> str:
    """Combine a nonempty alert list within the Incident's 4,000-character limit."""
    # Bound every symptom so one long annotation cannot obscure all subsequent alerts.
    symptoms = [_symptom(alert) for alert in alerts]
    separator = " | "
    budget = max(1, (4000 - len(separator) * (len(symptoms) - 1)) // len(symptoms))
    summary = separator.join(symptom[:budget] for symptom in symptoms)
    if len(summary) > 4000:
        summary = summary[:3997] + "..."
    return summary


def _affected_resources(alerts: list[AlertmanagerAlert]) -> list[AffectedResource]:
    resolver = ResourceResolver()
    resources = {}
    for alert in alerts:
        resource = resolver.resolve(alert)
        if resource is not None:
            resources.setdefault(resource.deduplication_key(), resource)
    return list(resources.values())


def notification_to_incident(notification: AlertmanagerNotification) -> Incident | None:
    firing = [alert for alert in notification.alerts if alert.status == "firing"]
    if not firing:
        logger.info("Skipping Alertmanager investigation: no firing alerts")
        return None

    affected_resources = _affected_resources(firing)
    if not affected_resources:
        logger.info("Skipping Alertmanager investigation: no identifiable affected resources")
        return None
    
    summary = _summary(firing)

    return Incident(summary=summary, affected_resources=affected_resources)
