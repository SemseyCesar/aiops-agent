"""Incident input shared by HTTP clients and the investigation agent."""

from typing import Annotated, Literal

from pydantic import BeforeValidator, Field

from app.models.base import StrictModel


class KubernetesResourceRef(StrictModel):
    api_version: str = Field(min_length=1)
    kind: str = Field(min_length=1)
    name: str = Field(min_length=1)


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
