"""Tool-calling investigation graph with accumulated evidence."""

import json
import logging
from collections.abc import Sequence

from langchain.chat_models import BaseChatModel, init_chat_model
from langchain.mcp import MCPAdapter
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from pydantic import BaseModel, ValidationError

from .errors import InvalidAgentOutput
from .models import AgentInvestigatorState, Diagnosis, MIN_MODEL_CALLS
from .prompts import DIAGNOSE_SYSTEM_PROMPT, INVESTIGATION_SYSTEM_PROMPT

logger = logging.getLogger(__name__)

async def get_tools(mcp_server_url: str | None) -> list[BaseTool]:
    async with MCPAdapter(mcp_server_url) as adapter:
        return await adapter.list_tools()

def init_investigation_model(
    model_name: str | None,
    *,
    model_provider: str | None = None,
    base_url: str | None = None,
):
    options = {"base_url": base_url} if base_url is not None else {}
    return init_chat_model(model_name, model_provider=model_provider, **options)

def init_diagnosis_model(
    model_name: str | None,
    *,
    model_provider: str | None = None,
    base_url: str | None = None,
):
    diagnosis_options = {"temperature": 0}
    provider = model_provider or (model_name or "").partition(":")[0]
    if provider.lower() == "ollama":
        diagnosis_options["reasoning"] = False
    if base_url is not None:
        diagnosis_options["base_url"] = base_url
    return init_chat_model(model_name, model_provider=model_provider, **diagnosis_options)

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


class AgentInvestigatorGraph[TIncident: BaseModel]:
    def __init__(
        self,
        investigator_model: BaseChatModel,
        diagnosis_model: BaseChatModel,
        tools: Sequence[BaseTool],
        max_model_calls: int = 5,
    ) -> None:
        if max_model_calls < MIN_MODEL_CALLS:
            raise ValueError(f"max_model_calls must be at least {MIN_MODEL_CALLS}")
        self.max_model_calls = max_model_calls
        self.investigator = investigator_model.bind_tools(tools)
        self.diagnostician = diagnosis_model.with_structured_output(
            Diagnosis, include_raw=True
        )
        self.tool_node = ToolNode(tools, handle_tool_errors=True)

    async def investigate(self, state: AgentInvestigatorState[TIncident]):
        response = await self.investigator.ainvoke(
            [
                ("system", INVESTIGATION_SYSTEM_PROMPT),
                ("system", f"Incident: {state['incident']}"),
                *state["messages"],
            ]
        )
        if getattr(response, "invalid_tool_calls", []):
            raise InvalidAgentOutput()
        return {
            "messages": [response],
            "counts": {**state["counts"], "model": state["counts"]["model"] + 1},
        }

    async def diagnose(self, state: AgentInvestigatorState[TIncident]):
        investigation_history = [
            {
                "role": message.type,
                "content": message.content,
                "tool_calls": getattr(message, "tool_calls", []),
                "tool_call_id": getattr(message, "tool_call_id", None),
            }
            for message in state["messages"]
        ]
        result = await self.diagnostician.ainvoke(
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
        return {
            "diagnosis": diagnosis,
            "counts": {
                "model": state["counts"]["model"] + 1,
                "tool": sum(isinstance(message, ToolMessage) for message in state["messages"]),
            },
        }

    def should_continue(self, state: AgentInvestigatorState[TIncident]):
        messages = state["messages"]
        last_message = messages[-1]
        if not last_message.tool_calls or state["counts"]["model"] + 1 >= self.max_model_calls:
            return "diagnose"
        return "tools"

    def build(self) -> CompiledStateGraph:
        graph = StateGraph(AgentInvestigatorState)

        graph.add_node("investigate", self.investigate)
        graph.add_node("tools", self.tool_node)
        graph.add_node("diagnose", self.diagnose)

        graph.add_edge(START, "investigate")

        graph.add_conditional_edges(
            "investigate",
            self.should_continue,
            {
                "tools": "tools",
                "diagnose": "diagnose",
            },
        )

        graph.add_edge("tools", "investigate")
        graph.add_edge("diagnose", END)

        return graph.compile()
