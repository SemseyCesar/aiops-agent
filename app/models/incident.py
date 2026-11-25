"""Incident input shared by HTTP clients and the investigation agent."""

from collections.abc import Set
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field

from app.models.base import StrictModel


class KubernetesResourceRef(StrictModel):
    api_version: str = Field(min_length=1)
    kind: str = Field(min_length=1)
    name: str = Field(min_length=1)

    def deduplication_key(self) -> tuple[str, str, str, str | None]:
        """Identify a resource, including its namespace when it has one."""
        return self.api_version, self.kind, self.name, getattr(self, "namespace", None)


class NamespacedResourceRef(KubernetesResourceRef):
    scope: Literal["namespaced"] = "namespaced"
    namespace: str = Field(pattern=r"^[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?$")


class ClusterScopedResourceRef(KubernetesResourceRef):
    scope: Literal["cluster"]


def default_resource_scope(value: object) -> object:
    if isinstance(value, dict) and "scope" not in value:
        return {**value, "scope": "namespaced"}
    return value


AffectedResource = Annotated[
    NamespacedResourceRef | ClusterScopedResourceRef,
    Field(discriminator="scope"),
    BeforeValidator(default_resource_scope),
]


class Incident(StrictModel):
    summary: str = Field(min_length=1, max_length=4000)
    affected_resources: list[AffectedResource] = Field(min_length=1)

    def has_disallowed_namespaces(self, allowed_namespaces: Set[str]) -> bool:
        """Check namespaced resources against the allowlist; cluster resources are exempt."""
        return any(
            isinstance(resource, NamespacedResourceRef)
            and resource.namespace not in allowed_namespaces
            for resource in self.affected_resources
        )
