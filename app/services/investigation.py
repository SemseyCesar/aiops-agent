import asyncio
import logging
from collections.abc import Sequence
from typing import Any, Protocol

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langgraph.graph.state import CompiledStateGraph
from pydantic import Field

from app.agent.investigator.models import AgentInvestigatorState, Counts, MIN_MODEL_CALLS
from app.models.base import StrictModel
from app.models.incident import Incident
from app.models.investigation import InvestigationResult

logger = logging.getLogger(__name__)


class InvestigationError(Exception):
    default_message = "Investigation failed"

    def __init__(self, message: str | None = None):
        super().__init__(self.default_message if message is None else message)


class InvestigationTimedOut(InvestigationError):
    default_message = "Investigation or model operation timed out"


class InvestigationFailed(InvestigationError):
    default_message = "Investigation failed due to an internal error"


class IInvestigationService(Protocol):
    async def investigate(
        self, incident: Incident, *, debug_trace: bool = False
    ) -> InvestigationResult: ...


def _message_history(messages: Sequence[BaseMessage]) -> list[dict[str, Any]]:
    history = []
    for message in messages:
        entry: dict[str, Any] = {"type": message.type, "content": message.content}
        if isinstance(message, AIMessage):
            entry["tool_calls"] = [
                {"id": call["id"], "name": call["name"]} for call in message.tool_calls
            ]
        elif isinstance(message, ToolMessage):
            entry["tool_call_id"] = message.tool_call_id
            entry["status"] = message.status
            if message.status == "error":
                entry["content"] = "[redacted]"
        history.append(entry)
    return history


def state_to_result(
    state: AgentInvestigatorState[Incident], *, debug_trace: bool = False
) -> InvestigationResult:
    """Convert graph state into the public result without mutating the state."""
    return InvestigationResult(
        incident=state["incident"],
        diagnosis=state["diagnosis"],
        tool_calls=state["counts"]["tool"],
        model_calls=state["counts"]["model"],
        trace=_message_history(state["messages"]) if debug_trace else None,
    ).model_copy(deep=True)

class InvestigationLimits(StrictModel):
    max_model_calls: int = Field(
        default=6, ge=MIN_MODEL_CALLS, le=30, description="Includes the diagnosis call"
    )
    timeout_seconds: float = Field(default=60, gt=0, le=300)


class GraphInvestigation(IInvestigationService):
    def __init__(
        self,
        graph: CompiledStateGraph,
        limits: InvestigationLimits | None = None,
    ):
        self.limits = (limits or InvestigationLimits()).model_copy(deep=True)
        self.graph = graph

    async def investigate(
        self, incident: Incident, *, debug_trace: bool = False
    ) -> InvestigationResult:
        state: AgentInvestigatorState[Incident] = AgentInvestigatorState(
            incident=incident,
            messages=[],
            counts=Counts(model=0, tool=0),
            diagnosis=None,
            seen=set(),
        )
        try:
            async with asyncio.timeout(self.limits.timeout_seconds):
                state = await self.graph.ainvoke(
                    state,
                    {"recursion_limit": 4 * self.limits.max_model_calls + 4},
                )
            return state_to_result(state, debug_trace=debug_trace)
        except TimeoutError as error:
            logger.error("Investigation or model operation timed out")
            raise InvestigationTimedOut() from error
        except Exception as error:
            logger.exception("Investigation failed (%s)", type(error).__name__)
            raise InvestigationFailed() from error

