"""Tool-calling investigation graph with accumulated evidence."""

import json
import logging
from collections.abc import Sequence

from langchain.chat_models import init_chat_model, BaseChatModel
from langchain.mcp import MCPAdapter
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from pydantic import ValidationError

from .errors import InvalidAgentOutput
from .models import AgentInvestigatorState, Diagnosis
from .prompts import DIAGNOSE_SYSTEM_PROMPT, SYSTEM_PROMPT

logger = logging.getLogger(__name__)

async def get_tools(mcp_server_url: str | None) -> list[BaseTool]:
    async with MCPAdapter(mcp_server_url) as adapter:
        return await adapter.list_tools()

def init_investigation_model(model_name: str):
    return init_chat_model(model_name)

def init_diagnosis_model(model_name: str):
    diagnosis_options = {"temperature": 0}
    if model_name is not None and model_name.startswith("ollama:"):
        diagnosis_options["reasoning"] = False
    return init_chat_model(model_name, **diagnosis_options)

def normalize_tool_content(content) -> dict:
    """Preserve any tool output using Evidence.data's dict format."""
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except json.JSONDecodeError:
            pass

    if isinstance(content, dict):
        return content
    return {"output": content}


def build_investigation_graph(
    investigator_model: BaseChatModel,
    diagnosis_model: BaseChatModel,
    tools: Sequence[BaseTool],
    max_model_calls: int = 5
) -> CompiledStateGraph:
    """Wire the graph using injected models and tools."""
    investigator = investigator_model.bind_tools(tools)
    diagnostician = diagnosis_model.with_structured_output(
        Diagnosis, include_raw=True
    )
    tool_node = ToolNode(tools, handle_tool_errors=True)


    async def investigate(state: AgentInvestigatorState):
        response = await investigator.ainvoke(
            [
                ("system", SYSTEM_PROMPT),
                ("system", f"Incident: {state['incident']}"),
                *state["messages"],
            ]
        )
        if getattr(response, "invalid_tool_calls", []):
            raise InvalidAgentOutput()
        state["counts"]["model"] += 1
        return {"messages": [response]}

    async def diagnose(state: AgentInvestigatorState):
        investigation_history = [
            {
                "role": message.type,
                "content": message.content,
                "tool_calls": getattr(message, "tool_calls", []),
                "tool_call_id": getattr(message, "tool_call_id", None),
            }
            for message in state["messages"]
        ]
        result = await diagnostician.ainvoke(
            [
                (
                    "system", DIAGNOSE_SYSTEM_PROMPT
                ),
                (
                    "user",
                    json.dumps({
                        "incident": state["incident"].model_dump(mode="json"),
                        "investigation_history": investigation_history,
                    }),
                ),
            ]
        )
        if not isinstance(result, dict):
            raise InvalidAgentOutput()
        if result.get("parsing_error") is not None or result.get("parsed") is None:
            raw = result.get("raw")
            logger.warning(
                "Diagnosis output could not be parsed (content_length=%d, tool_calls=%d, "
                "finish_reason=%s)",
                len(getattr(raw, "content", "") or ""),
                len(getattr(raw, "tool_calls", []) or []),
                (getattr(raw, "response_metadata", {}) or {}).get("done_reason")
                or (getattr(raw, "response_metadata", {}) or {}).get("finish_reason"),
            )
            raise InvalidAgentOutput()
        try:
            diagnosis = Diagnosis.model_validate(result["parsed"])
        except ValidationError as error:
            raise InvalidAgentOutput() from error
        state["counts"]["model"] += 1
        return {"diagnosis": diagnosis}
    
    def should_continue(state: AgentInvestigatorState):
        messages = state["messages"]
        last_message = messages[-1]
        if not last_message.tool_calls or state["counts"]["model"] + 1 >= max_model_calls:
            return "diagnose"
        else:
            return "tools"
        
    graph = StateGraph(AgentInvestigatorState)

    graph.add_node("investigate", investigate)
    graph.add_node("tools", tool_node)
    graph.add_node("diagnose", diagnose)

    graph.add_edge(START, "investigate")

    graph.add_conditional_edges(
        "investigate",
        should_continue,
        {
            "tools": "tools",
            "diagnose": "diagnose",
        },
    )

    graph.add_edge("tools", "investigate")
    graph.add_edge("diagnose", END)

    return graph.compile()
