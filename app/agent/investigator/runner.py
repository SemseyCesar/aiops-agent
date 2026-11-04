import asyncio
import logging
from app.models.incident import Incident
from typing import Any
from .models import (
    AgentInvestigatorState,
    Counts,
    Diagnosis,
    InvestigationLimits,
    InvestigationOutcome,
    InvestigationResult,
)
from .utils import stop

logger = logging.getLogger(__name__)


def state_to_result(state: AgentInvestigatorState) -> InvestigationResult:
    """Convert graph state into the public result without mutating the state."""
    outcome = state.get("outcome", InvestigationOutcome(status="completed"))
    counts = state.get("counts", Counts())
    diagnosis = state.get("diagnosis") or Diagnosis(
        probable_cause="Insufficient evidence to determine a cause",
        confidence="low",
        evidence_ids=[],
        uncertainty=[outcome.message or "No supported diagnosis available"],
    )
    return InvestigationResult(
        incident=state["incident"],
        outcome=outcome,
        diagnosis=diagnosis,
        evidence=state.get("evidence", []),
        tool_calls=counts["tool"],
        model_calls=counts["model"],
    ).model_copy(deep=True)


class Investigator:
    def __init__(
        self,
        graph,
        allowed_namespaces: set[str],
        limits: InvestigationLimits | None = None,
    ):
        self.allowed_namespaces = frozenset(allowed_namespaces)
        self.limits = (limits or InvestigationLimits()).model_copy(deep=True)
        self.graph = graph

    async def investigate(self, incident: Incident) -> Any:
        if incident.namespace not in self.allowed_namespaces:
            raise ValueError("Incident namespace is not allowed")

        state = AgentInvestigatorState(
            incident=incident,
            messages=[],
            evidence=[],
            decision=None,
            done=False,
            counts=Counts(model=0, tool=6),
            outcome=InvestigationOutcome(status="completed"),
            diagnosis=None,
            seen=set(),
        )
        try:
            async with asyncio.timeout(self.limits.timeout_seconds):
                async for snapshot in self.graph.astream(
                    state,
                    {"recursion_limit": 4 * self.limits.max_model_calls + 4},
                    stream_mode="values",
                ):
                    state = snapshot
            result = state_to_result(state)
        except TimeoutError:
            logger.warning("Investigation or model operation timed out")
            result = result.model_copy(
                update=stop("timed_out", "Investigation or model operation timed out")
            )
        except Exception as error:
            logger.error("Investigation failed (%s)", type(error).__name__)
            result = result.model_copy(
                update=stop("failed", "Investigation model failed or returned invalid output")
            )
        return result
