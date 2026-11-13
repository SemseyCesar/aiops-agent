"""Public investigation result models."""

from typing import Any

from pydantic import Field

from app.agent.investigator.models import Diagnosis
from app.models.base import StrictModel
from app.models.incident import Incident


class InvestigationResult(StrictModel):
    incident: Incident
    diagnosis: Diagnosis
    tool_calls: int
    model_calls: int
    trace: list[dict[str, Any]] | None = Field(default=None, exclude_if=lambda trace: trace is None)
