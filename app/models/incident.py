"""Incident input shared by HTTP clients and the investigation agent."""

from pydantic import Field

from app.models.base import StrictModel


class Incident(StrictModel):
    namespace: str = Field(pattern=r"^[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?$")
    pod: str = Field(min_length=1, max_length=253, pattern=r"^[a-z0-9][a-z0-9.-]*$")
    summary: str = Field(min_length=1, max_length=4000)
