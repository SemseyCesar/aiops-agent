from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from app.agent.investigator.errors import InvalidAgentOutput, InvestigationTimedOut
from app.agent.investigator.graph import build_investigation_graph, get_tools
from app.agent.investigator.models import (
    Diagnosis,
    Evidence,
    InvestigationLimits,
    InvestigationOutcome,
)
# from app.agent.investigator.runner import Investigator
from app.models.incident import Incident

INCIDENT = Incident(namespace="aiops-lab", pod="web-123", summary="Repeated restarts")


def initial_state():
    return {
        "incident": INCIDENT,
        "messages": [],
        "counts": {"model": 0, "tool": 0},
        "outcome": InvestigationOutcome(status="completed"),
        "diagnosis": None,
        "seen": set(),
    }


def valid_diagnosis() -> Diagnosis:
    return Diagnosis(
        probable_cause="The pod is restarting after an application error.",
        confidence="medium",
        evidence=[
            Evidence(
                tool_call_id="call-1",
                action="Read pod status",
                finding="The pod is running after a restart.",
                relevance="A recent restart is consistent with the reported alert.",
            )
        ],
        uncertainty=["The application logs do not identify the original crash."],
        recommendations=["Inspect the previous container logs."],
    )


def make_graph_mocks(monkeypatch, *, tool_fn, model_responses, diagnosis_result=None):
    registered_tool = tool_fn
    investigator = Mock()
    investigator.ainvoke = AsyncMock(side_effect=model_responses)
    investigator.bind_tools = Mock(return_value=investigator)

    diagnostician = Mock()
    diagnostician.ainvoke = AsyncMock(
        return_value={
            "raw": AIMessage(content="structured diagnosis"),
            "parsed": diagnosis_result or valid_diagnosis(),
        }
    )
    diagnosis_model = Mock()
    diagnosis_model.with_structured_output.return_value = diagnostician

    models = iter([investigator, diagnosis_model])
    init_model = Mock(side_effect=lambda *args, **kwargs: next(models))
    monkeypatch.setattr("app.agent.investigator.graph.get_tools", AsyncMock(return_value=[registered_tool]))
    monkeypatch.setattr("app.agent.investigator.graph.init_chat_model", init_model)
    return investigator, diagnostician


@pytest.mark.asyncio
async def test_investigate_executes_selected_tool_and_returns_structured_diagnosis(monkeypatch):
    calls = []

    @tool
    def read_pod(pod: str) -> str:
        """Return the requested pod status."""
        calls.append(pod)
        return "{\"phase\": \"Running\"}"

    first_response = AIMessage(
        content="",
        tool_calls=[{"name": "read_pod", "args": {"pod": "web-123"}, "id": "call-1", "type": "tool_call"}],
    )
    final_response = AIMessage(content="The pod recovered after restarting.")
    investigator, diagnostician = make_graph_mocks(
        monkeypatch, tool_fn=read_pod, model_responses=[first_response, final_response]
    )
    graph = await build_investigation_graph("fake:model", "mock://mcp", max_model_calls=3)

    state = await graph.ainvoke(initial_state())

    assert calls == ["web-123"]
    assert state["counts"]["model"] == 3  # two investigation calls plus diagnosis
    assert isinstance(state["diagnosis"], Diagnosis)
    assert state["diagnosis"].probable_cause.startswith("The pod is restarting")
    assert any(
        isinstance(message, ToolMessage) and "Running" in message.content
        for message in state["messages"]
    )
    investigator.ainvoke.assert_awaited()
    diagnostician.ainvoke.assert_awaited_once()
    diagnosis_request = diagnostician.ainvoke.await_args.args[0]
    assert "Running" in diagnosis_request[1][1]


@pytest.mark.asyncio
async def test_model_call_limit_routes_to_diagnosis_before_running_tool(monkeypatch):
    tool_calls = []

    @tool
    def read_pod(pod: str) -> str:
        """Return the requested pod status."""
        tool_calls.append(pod)
        return "Running"

    response = AIMessage(
        content="",
        tool_calls=[{"name": "read_pod", "args": {"pod": "web-123"}, "id": "call-1", "type": "tool_call"}],
    )
    _, diagnostician = make_graph_mocks(monkeypatch, tool_fn=read_pod, model_responses=[response])
    graph = await build_investigation_graph("fake:model", "mock://mcp", max_model_calls=1)

    state = await graph.ainvoke(initial_state())

    assert tool_calls == []
    assert state["counts"]["model"] == 2  # one investigation call plus the diagnosis call
    assert isinstance(state["diagnosis"], Diagnosis)
    diagnostician.ainvoke.assert_awaited_once()


@pytest.mark.asyncio
async def test_tool_failure_is_captured_by_tool_node_and_graph_continues(monkeypatch):
    @tool
    def read_pod(pod: str) -> str:
        """Return the requested pod status."""
        raise RuntimeError("simulated tool failure")

    response = AIMessage(
        content="",
        tool_calls=[{"name": "read_pod", "args": {"pod": "web-123"}, "id": "call-1", "type": "tool_call"}],
    )
    final_response = AIMessage(content="The pod status could not be retrieved.")
    make_graph_mocks(monkeypatch, tool_fn=read_pod, model_responses=[response, final_response])
    graph = await build_investigation_graph("fake:model", "mock://mcp", max_model_calls=3)

    state = await graph.ainvoke(initial_state())

    tool_messages = [message for message in state["messages"] if isinstance(message, ToolMessage)]
    assert len(tool_messages) == 1
    assert "simulated tool failure" in tool_messages[0].content
    assert isinstance(state["diagnosis"], Diagnosis)


@pytest.mark.asyncio
async def test_invalid_tool_call_response_is_rejected(monkeypatch):
    @tool
    def read_pod(pod: str) -> str:
        """Return the requested pod status."""
        return "Running"

    response = AIMessage(
        content="",
        invalid_tool_calls=[{"name": "read_pod", "args": "{", "id": "call-1", "error": "invalid JSON"}],
    )
    make_graph_mocks(monkeypatch, tool_fn=read_pod, model_responses=[response])
    graph = await build_investigation_graph("fake:model", "mock://mcp")

    with pytest.raises(InvalidAgentOutput):
        await graph.ainvoke(initial_state())


@pytest.mark.asyncio
async def test_diagnose_rejects_unparseable_structured_output(monkeypatch):
    @tool
    def read_pod(pod: str) -> str:
        """Return the requested pod status."""
        return "Running"

    investigator = Mock()
    investigator.ainvoke = AsyncMock(return_value=AIMessage(content="No tool required"))
    investigator.bind_tools.return_value = investigator
    diagnostician = Mock()
    diagnostician.ainvoke = AsyncMock(
        return_value={
            "raw": AIMessage(content="not JSON"),
            "parsed": None,
            "parsing_error": ValueError("bad output"),
        }
    )
    diagnosis_model = Mock()
    diagnosis_model.with_structured_output.return_value = diagnostician
    models = iter([investigator, diagnosis_model])
    monkeypatch.setattr("app.agent.investigator.graph.get_tools", AsyncMock(return_value=[read_pod]))
    monkeypatch.setattr(
        "app.agent.investigator.graph.init_chat_model",
        Mock(side_effect=lambda *a, **kw: next(models)),
    )
    graph = await build_investigation_graph("fake:model", "mock://mcp")

    with pytest.raises(InvalidAgentOutput):
        await graph.ainvoke(initial_state())


@pytest.mark.asyncio
async def test_mcp_adapter_lists_tools_inside_async_context(monkeypatch):
    expected_tools = [Mock()]
    adapter = MagicMock()
    adapter.__aenter__ = AsyncMock(return_value=adapter)
    adapter.__aexit__ = AsyncMock(return_value=False)
    adapter.list_tools = AsyncMock(return_value=expected_tools)
    adapter_factory = Mock(return_value=adapter)
    monkeypatch.setattr("app.agent.investigator.graph.MCPAdapter", adapter_factory)

    result = await get_tools("http://mcp-test")

    adapter_factory.assert_called_once_with("http://mcp-test")
    adapter.list_tools.assert_awaited_once_with()
    adapter.__aexit__.assert_awaited_once()
    assert result == expected_tools


@pytest.mark.asyncio
async def test_empty_evidence_still_produces_a_diagnosis_without_real_llm(monkeypatch):
    investigator, diagnostician = make_graph_mocks(
        monkeypatch, tool_fn=None, model_responses=[AIMessage(content="No tool is needed.")]
    )
    monkeypatch.setattr("app.agent.investigator.graph.get_tools", AsyncMock(return_value=[]))
    graph = await build_investigation_graph("fake:model", "mock://mcp")

    state = await graph.ainvoke(initial_state())

    assert state["messages"][-1].content == "No tool is needed."
    assert isinstance(state["diagnosis"], Diagnosis)
    assert investigator.ainvoke.await_count == 1
    diagnostician.ainvoke.assert_awaited_once()
    diagnosis_request = diagnostician.ainvoke.await_args.args[0]
    assert '"investigation_history"' in diagnosis_request[1][1]


@pytest.mark.asyncio
async def test_repeated_tool_transitions_stop_at_model_call_limit(monkeypatch):
    calls = []

    @tool
    def read_pod(pod: str) -> str:
        """Return the requested pod status."""
        calls.append(pod)
        return "Running"

    responses = [
        AIMessage(
            content="",
            tool_calls=[
                {"name": "read_pod", "args": {"pod": "web-123"}, "id": "call-1", "type": "tool_call"}
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[
                {"name": "read_pod", "args": {"pod": "web-123"}, "id": "call-2", "type": "tool_call"}
            ],
        ),
    ]
    investigator, diagnostician = make_graph_mocks(
        monkeypatch, tool_fn=read_pod, model_responses=responses
    )
    graph = await build_investigation_graph("fake:model", "mock://mcp", max_model_calls=3)

    state = await graph.ainvoke(initial_state())

    assert calls == ["web-123"]
    assert [m.tool_call_id for m in state["messages"] if isinstance(m, ToolMessage)] == ["call-1"]
    assert isinstance(state["diagnosis"], Diagnosis)
    assert investigator.ainvoke.await_count == 2
    diagnostician.ainvoke.assert_awaited_once()


# @pytest.mark.asyncio
# async def test_investigator_converts_graph_timeout_to_timed_out_error():
#     class SlowGraph:
#         async def ainvoke(self, state, config):
#             import asyncio

#             await asyncio.sleep(0.05)

#     with pytest.raises(InvestigationTimedOut):
#         await Investigator(
#             SlowGraph(),
#             allowed_namespaces={INCIDENT.namespace},
#             limits=InvestigationLimits(timeout_seconds=0.001),
#         ).investigate(INCIDENT)
