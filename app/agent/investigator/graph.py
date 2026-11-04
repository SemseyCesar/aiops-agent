"""Tool-calling investigation graph with accumulated evidence."""

import json
import logging

from langchain.mcp import MCPAdapter
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langchain.chat_models import init_chat_model

from .models import Diagnosis, InvestigationLimits, AgentInvestigatorState
from .prompts import SYSTEM_PROMPT, DIAGNOSE_SYSTEM_PROMPT

logger = logging.getLogger(__name__)

async def get_tools(mcp_server_url) -> list[BaseTool]:
    async with MCPAdapter(mcp_server_url) as adapter:
        return await adapter.list_tools()
    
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


async def build_investigation_graph(
    model_name: str,
    mcp_server_url: str,
    allowed_namespaces: set[str],
    limits: InvestigationLimits,
) -> CompiledStateGraph:


    tools = await get_tools(mcp_server_url)
    investigator = init_chat_model(model_name).bind_tools(tools)
    diagnosis_options = {"temperature": 0}
    if model_name.startswith("ollama:"):
        diagnosis_options["reasoning"] = False
    diagnosis_model = init_chat_model(model_name, **diagnosis_options)
    diagnostician = diagnosis_model.with_structured_output(Diagnosis, include_raw=True)
    tool_node = ToolNode(tools, handle_tool_errors=True)


    async def investigate(state: AgentInvestigatorState):
        response = await investigator.ainvoke(
            [
                ("system", SYSTEM_PROMPT),
                ("system", f"Incident: {state['incident']}"),
                *state["messages"],
            ]
        )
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
        if result["parsing_error"] is not None or result["parsed"] is None:
            raw = result["raw"]
            logger.warning(
                "Diagnosis output could not be parsed (content_length=%d, tool_calls=%d, "
                "finish_reason=%s)",
                len(raw.content),
                len(getattr(raw, "tool_calls", [])),
                raw.response_metadata.get("done_reason")
                or raw.response_metadata.get("finish_reason"),
            )
            raise ValueError("Diagnosis model returned empty or invalid structured output")
        return {"diagnosis": result["parsed"]}
    
    def should_continue(state: AgentInvestigatorState):
        messages = state["messages"]
        last_message = messages[-1]
        if not last_message.tool_calls or state["counts"]["tool"] > limits.max_tool_calls:
            return "diagnose"
        else:
            state["counts"]["tool"] += 1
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
