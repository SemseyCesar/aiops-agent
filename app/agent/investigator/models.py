from typing import Any, Literal, TypedDict

from langgraph.graph import MessagesState
from pydantic import Field

from app.models.base import StrictModel
from app.models.incident import Incident


class Evidence(StrictModel):
    tool_call_id: str = Field(min_length=1, description="ID of the executed source tool call")
    action: str = Field(min_length=1, description="Plain-language description of what was checked")
    finding: str = Field(min_length=1, description="Relevant facts observed in the tool result")
    relevance: str = Field(min_length=1, description="How the finding supports the probable cause")


class Diagnosis(StrictModel):
    probable_cause: str = Field(min_length=1, max_length=4000)
    confidence: Literal["low", "medium", "high"]
    evidence: list[Evidence] = Field(max_length=20)
    uncertainty: list[str] = Field(min_length=1, max_length=20)
    recommendations: list[str] = Field(default_factory=list, max_length=20)


class InvestigationOutcome(StrictModel):
    status: Literal["completed", "limited", "timed_out", "failed"]
    message: str | None = None


class InvestigationResult(StrictModel):
    incident: Incident
    diagnosis: Diagnosis
    tool_calls: int
    model_calls: int
    outcome: InvestigationOutcome
    trace: list[dict[str, Any]] | None = Field(default=None, exclude_if=lambda trace: trace is None)


class InvestigationLimits(StrictModel):
    max_model_calls: int = Field(default=6, ge=1, le=30)
    timeout_seconds: float = Field(default=60, gt=0, le=300)

class Counts(TypedDict):
    tool: int
    model: int

class AgentInvestigatorState(MessagesState):
    incident: Incident
    diagnosis: Diagnosis | None 
    counts: Counts
    outcome: InvestigationOutcome
    seen: set[str]
