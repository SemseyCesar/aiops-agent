from typing import Any, Literal

from pydantic import Field, model_validator

from app.mcp.models import ToolRequest
from app.models.base import StrictModel


class Incident(StrictModel):
    namespace: str = Field(pattern=r"^[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?$")
    pod: str = Field(min_length=1, max_length=253, pattern=r"^[a-z0-9][a-z0-9.-]*$")
    summary: str = Field(min_length=1, max_length=4000)


class Evidence(StrictModel):
    id: str
    tool: str
    arguments: dict[str, Any]
    data: dict[str, Any] | None = None
    error: str | None = None
    source: Literal["mock"] = "mock"


class Diagnosis(StrictModel):
    probable_cause: str = Field(min_length=1, max_length=4000)
    confidence: Literal["low", "medium", "high"]
    evidence_ids: list[str] = Field(max_length=20)
    uncertainty: list[str] = Field(min_length=1, max_length=20)
    recommendations: list[str] = Field(default_factory=list, max_length=20)


class Decision(StrictModel):
    tool: ToolRequest | None = None
    diagnosis: Diagnosis | None = None

    @model_validator(mode="after")
    def exactly_one_action(self):
        if (self.tool is None) == (self.diagnosis is None):
            raise ValueError("Provide exactly one tool request or diagnosis")
        return self


class InvestigationOutcome(StrictModel):
    status: Literal["completed", "limited", "timed_out", "failed"]
    message: str | None = None


class InvestigationResult(StrictModel):
    incident: Incident
    diagnosis: Diagnosis
    evidence: list[Evidence]
    tool_calls: int
    model_calls: int
    outcome: InvestigationOutcome


class InvestigationLimits(StrictModel):
    max_tool_calls: int = Field(default=5, ge=1, le=20)
    max_model_calls: int = Field(default=6, ge=1, le=30)
    timeout_seconds: float = Field(default=60, gt=0, le=300)
    operation_timeout_seconds: float = Field(default=15, gt=0, le=120)
    max_evidence_bytes: int = Field(default=16000, ge=100, le=100000)


class Counts(StrictModel):
    tool: int = Field(default=0, ge=0)
    model: int = Field(default=0, ge=0)


class AgentInvestigatorState(StrictModel):
    incident: Incident
    evidence: list[Evidence] = Field(default_factory=list)
    decision: Decision | None = Field(default=None)
    done: bool = Field(default=False)
    counts: Counts = Field(default_factory=Counts)
    outcome: InvestigationOutcome = Field(
        default_factory=lambda: InvestigationOutcome(status="completed")
    )
    diagnosis: Diagnosis | None = Field(default=None)
    seen: set[str] = Field(default_factory=set)
