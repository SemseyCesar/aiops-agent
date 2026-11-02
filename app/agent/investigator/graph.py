"""Bounded investigation graph with explicit state and externally supplied dependencies."""

import asyncio
import json
import re
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agent.llm import InvestigationModel
from app.core.logging import redact
from app.mcp.tools import ToolInvoker

from .models import AgentInvestigatorState, Decision, Evidence, InvestigationLimits
from .utils import stop


def sanitize_evidence(value: Any) -> Any:
    """Redact structured credentials without changing JSON syntax."""
    if isinstance(value, dict):
        return {
            key: "[REDACTED]"
            if re.search(r"(?i)password|passwd|token|secret|authorization|api[_-]?key", key)
            else sanitize_evidence(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [sanitize_evidence(item) for item in value]
    return redact(value) if isinstance(value, str) else value


def build_investigation_graph(
    model: InvestigationModel,
    tools: ToolInvoker,
    allowed_namespaces: set[str],
    limits: InvestigationLimits,
) -> CompiledStateGraph:
    """Build independently of Investigator; configuration stays outside graph state.

    Nodes return updates and never mutate their input state. The wrapper below adds
    the overall wall-clock deadline and conversion to the public response model.
    """
    namespaces = frozenset(allowed_namespaces)
    limits = limits.model_copy(deep=True)

    async def prepare(state: AgentInvestigatorState):
        if state.incident.namespace not in namespaces:
            return stop("failed", "Incident namespace is not allowed")
        if state.counts.model >= limits.max_model_calls:
            return stop("limited", "Model call budget exhausted")
        return {"counts": state.counts.model_copy(update={"model": state.counts.model + 1})}

    async def decide(state: AgentInvestigatorState):
        try:
            async with asyncio.timeout(limits.operation_timeout_seconds):
                decision = Decision.model_validate(
                    await model.decide(
                        state.incident.model_copy(deep=True),
                        [item.model_copy(deep=True) for item in state.evidence],
                    )
                )
        except TimeoutError:
            return stop("timed_out", "Investigation or model operation timed out")
        except Exception:
            return stop("failed", "Investigation model failed or returned invalid output")
        if decision.diagnosis:
            valid_ids = {e.id for e in state.evidence if e.data is not None}
            if not decision.diagnosis.evidence_ids or not set(
                decision.diagnosis.evidence_ids
            ).issubset(valid_ids):
                return {
                    **stop("failed", "Diagnosis lacks valid evidence references"),
                    "decision": decision,
                }
            return {"decision": decision, "diagnosis": decision.diagnosis, "done": True}
        return {"decision": decision, "done": False}

    async def prepare_tool(state: AgentInvestigatorState):
        request = state.decision.tool
        if state.counts.tool >= limits.max_tool_calls:
            return stop("limited", "Tool call budget exhausted")
        if request.namespace != state.incident.namespace:
            return stop("failed", "Tool namespace differs from incident namespace")
        if request.name != "list_pods" and not request.name_argument:
            return stop("failed", "Tool requires a resource name")
        key = request.model_dump_json()
        if key in state.seen:
            return stop("limited", "Repeated tool request")
        return {
            "seen": state.seen | {key},
            "counts": state.counts.model_copy(update={"tool": state.counts.tool + 1}),
        }

    async def collect(state: AgentInvestigatorState):
        request = state.decision.tool
        item = Evidence(
            id=f"e{state.counts.tool}",
            tool=request.name,
            arguments=request.model_dump(mode="json"),
        )
        try:
            async with asyncio.timeout(limits.operation_timeout_seconds):
                data = await tools.call_tool(request.model_copy(deep=True))
            if not isinstance(data, dict):
                raise ValueError("Tool response must be a JSON object")
            encoded = json.dumps(data, allow_nan=False)
            if len(encoded.encode()) > limits.max_evidence_bytes:
                item.error = "Tool response exceeded evidence size limit"
            else:
                item.data = sanitize_evidence(json.loads(encoded))
        except TimeoutError:
            item.error = "Tool invocation timed out"
        except Exception:
            item.error = "Tool invocation failed"
        return {"evidence": [*state.evidence, item]}

    builder = StateGraph(AgentInvestigatorState)
    for name, node in (
        ("prepare", prepare),
        ("decide", decide),
        ("prepare_tool", prepare_tool),
        ("collect", collect),
    ):
        builder.add_node(name, node)
    builder.add_edge(START, "prepare")
    builder.add_conditional_edges("prepare", lambda s: END if s.done else "decide")
    builder.add_conditional_edges("decide", lambda s: END if s.done else "prepare_tool")
    builder.add_conditional_edges("prepare_tool", lambda s: END if s.done else "collect")
    builder.add_edge("collect", "prepare")
    return builder.compile()
