import asyncio

from app.mcp.tools import ToolInvoker
from app.models.incident import Incident

from .graph import build_investigation_graph
from .llm import InvestigationModel
from .models import (
    AgentInvestigatorState,
    Diagnosis,
    InvestigationLimits,
    InvestigationResult,
)
from .utils import stop


def state_to_result(state: AgentInvestigatorState) -> InvestigationResult:
    """Convert graph state into the public result without mutating the state."""
    state = AgentInvestigatorState.model_validate(state)
    diagnosis = state.diagnosis or Diagnosis(
        probable_cause="Insufficient evidence to determine a cause",
        confidence="low",
        evidence_ids=[],
        uncertainty=[state.outcome.message or "No supported diagnosis available"],
    )
    qualification = "Evidence comes from mocked MCP responses, not a live cluster."
    uncertainty = [text for text in diagnosis.uncertainty if text != qualification]
    diagnosis = diagnosis.model_copy(
        deep=True, update={"uncertainty": [*uncertainty[:19], qualification]}
    )
    return InvestigationResult(
        incident=state.incident,
        outcome=state.outcome,
        diagnosis=diagnosis,
        evidence=state.evidence,
        tool_calls=state.counts.tool,
        model_calls=state.counts.model,
    ).model_copy(deep=True)


class Investigator:
    def __init__(
        self,
        model: InvestigationModel,
        tools: ToolInvoker,
        allowed_namespaces: set[str],
        limits: InvestigationLimits | None = None,
    ):
        self.allowed_namespaces = frozenset(allowed_namespaces)
        self.limits = (limits or InvestigationLimits()).model_copy(deep=True)
        self.graph = build_investigation_graph(model, tools, allowed_namespaces, self.limits)

    async def investigate(self, incident: Incident) -> InvestigationResult:
        if incident.namespace not in self.allowed_namespaces:
            raise ValueError("Incident namespace is not allowed")

        state = AgentInvestigatorState(incident=incident)
        try:
            async with asyncio.timeout(self.limits.timeout_seconds):
                # Retain the last committed state if a later node times out or fails.
                async for snapshot in self.graph.astream(
                    state,
                    {"recursion_limit": 4 * self.limits.max_model_calls + 4},
                    stream_mode="values",
                ):
                    state = AgentInvestigatorState.model_validate(snapshot)
        except TimeoutError:
            state = state.model_copy(
                update=stop("timed_out", "Investigation or model operation timed out")
            )
        except Exception:
            state = state.model_copy(
                update=stop("failed", "Investigation model failed or returned invalid output")
            )
        return state_to_result(state)
