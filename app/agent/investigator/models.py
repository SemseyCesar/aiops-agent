from typing import Any, Literal, TypedDict

from pydantic import Field, model_validator

from app.mcp.models import ToolRequest
from app.models.base import StrictModel
from app.models.incident import Incident
from langgraph.graph import MessagesState

class Evidence(StrictModel):
    id: str
    tool: str
    arguments: dict[str, Any]
    data: dict[str, Any] | None = None
    error: str | None = None
    source: str = None


class Diagnosis(StrictModel):
    probable_cause: str = Field(min_length=1, max_length=4000)
    confidence: Literal["low", "medium", "high"]
    evidence_ids: list[str] = Field(max_length=20)
    uncertainty: list[str] = Field(min_length=1, max_length=20)
    recommendations: list[str] = Field(default_factory=list, max_length=20)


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


class Counts(TypedDict):
    tool: int
    model: int

class AgentInvestigatorState(MessagesState):
    incident: Incident
    evidence: list[Evidence]
    diagnosis: Diagnosis | None 
    done: bool
    counts: Counts
    outcome: InvestigationOutcome
    seen: set[str]
