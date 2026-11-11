import asyncio
import logging
from collections.abc import Sequence
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from pydantic import ValidationError

from app.models.incident import Incident

from .errors import (
    InvestigationError,
    InvestigationFailed,
    InvestigationTimedOut,
    NamespaceNotAllowed,
)
from .models import (
    AgentInvestigatorState,
    Counts,
    InvestigationLimits,
    InvestigationOutcome,
    InvestigationResult,
)

logger = logging.getLogger(__name__)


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
    state: AgentInvestigatorState, *, debug_trace: bool = False
) -> InvestigationResult:
    """Convert graph state into the public result without mutating the state."""
    return InvestigationResult(
        incident=state["incident"],
        outcome=state["outcome"],
        diagnosis=state["diagnosis"],
        tool_calls=state["counts"]["tool"],
        model_calls=state["counts"]["model"],
        trace=_message_history(state["messages"]) if debug_trace else None,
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

    async def investigate(
        self, incident: Incident, *, debug_trace: bool = False
    ) -> InvestigationResult:
        if incident.namespace not in self.allowed_namespaces:
            raise NamespaceNotAllowed()

        state = AgentInvestigatorState(
            incident=incident,
            messages=[],
            counts=Counts(model=0, tool=0),
            outcome=InvestigationOutcome(status="completed"),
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
        except ValidationError as error:
            logger.exception("Investigation result validation failed: %s", error)
            raise InvestigationError() from error
        except InvestigationError as error:
            logger.warning("Investigation rejected: %s", type(error).__name__)
            raise
        except Exception as error:
            logger.exception("Investigation failed (%s)", type(error).__name__)
            raise InvestigationFailed() from error

