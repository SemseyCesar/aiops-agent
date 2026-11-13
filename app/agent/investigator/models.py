from typing import Literal, TypedDict

from langgraph.graph import MessagesState
from pydantic import BaseModel, Field

from app.models.base import StrictModel

MIN_MODEL_CALLS = 2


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


class Counts(TypedDict):
    tool: int
    model: int

class AgentInvestigatorState[TIncident: BaseModel](MessagesState):
    incident: TIncident
    diagnosis: Diagnosis | None
    counts: Counts
    seen: set[str]
