"""Static Kubernetes resource resolution using only the alert's own labels."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from pydantic import ValidationError

from app.models.incident import AffectedResource, ClusterScopedResourceRef, NamespacedResourceRef

if TYPE_CHECKING:
    from app.adapters.alertmanager.models import AlertmanagerAlert

logger = logging.getLogger(__name__)

RESOURCE_TYPES = {
    "pod": ("v1", "Pod"),
    "deployment": ("apps/v1", "Deployment"),
    "statefulset": ("apps/v1", "StatefulSet"),
    "daemonset": ("apps/v1", "DaemonSet"),
    "job_name": ("batch/v1", "Job"),
    "node": ("v1", "Node"),
    "horizontalpodautoscaler": ("autoscaling/v2", "HorizontalPodAutoscaler"),
}
FAMILY_LABELS = {
    "KubePod": "pod",
    "KubeContainerWaiting": "pod",
    "KubeDeployment": "deployment",
    "KubeStatefulSet": "statefulset",
    "KubeDaemonSet": "daemonset",
    "KubeJob": "job_name",
    "KubeNode": "node",
    "KubeHpa": "horizontalpodautoscaler",
}
UNSUPPORTED_PREFIXES = ("Prometheus", "Alertmanager", "etcd", "KubeAPI", "NodeFilesystem")
UNSUPPORTED_ALERTS = {"TargetDown", "Watchdog", "InfoInhibitor"}
_RESOURCE_NAME = re.compile(
    r"[a-z0-9](?:[-a-z0-9]*[a-z0-9])?(?:\.[a-z0-9](?:[-a-z0-9]*[a-z0-9])?)*"
)


class ResourceResolver:
    def resolve(self, alert: AlertmanagerAlert) -> AffectedResource | None:
        alert_name = alert.labels.get("alertname", "")
        if alert_name.startswith(UNSUPPORTED_PREFIXES) or alert_name in UNSUPPORTED_ALERTS:
            logger.info("Skipping Alertmanager resource: unsupported alert family")
            return None

        candidates = [label for label in RESOURCE_TYPES if alert.labels.get(label)]
        if len(candidates) == 1:
            label = candidates[0]
        else:
            label = next(
                (value for prefix, value in FAMILY_LABELS.items() if alert_name.startswith(prefix)),
                None,
            )
            if label not in candidates:
                logger.info("Skipping Alertmanager resource: missing or ambiguous resource labels")
                return None

        name = alert.labels[label]
        if len(name) > 253 or not _RESOURCE_NAME.fullmatch(name):
            logger.info("Skipping Alertmanager resource: invalid resource name")
            return None

        api_version, kind = RESOURCE_TYPES[label]
        if label == "node":
            return ClusterScopedResourceRef(
                api_version=api_version, kind=kind, name=name, scope="cluster"
            )
        try:
            return NamespacedResourceRef(
                api_version=api_version,
                kind=kind,
                name=name,
                namespace=alert.labels.get("namespace", ""),
            )
        except ValidationError:
            logger.info("Skipping Alertmanager resource: missing or invalid namespace")
            return None
