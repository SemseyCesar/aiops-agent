import json
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from pydantic import BaseModel

from app.agent.investigator.errors import InvalidAgentOutput
from app.agent.investigator.graph import (
    AgentInvestigatorGraph,
    get_tools,
    init_diagnosis_model,
    init_investigation_model,
)
from app.agent.investigator.models import Diagnosis, Evidence
from app.agent.investigator.prompts import DIAGNOSE_SYSTEM_PROMPT
from app.models.incident import Incident

INCIDENT = Incident(
    summary="Repeated restarts",
    affected_resources=[
        {"api_version": "v1", "kind": "Pod", "name": "web-123", "namespace": "aiops-lab"},
    ],
)


@pytest.mark.parametrize("initializer", [init_investigation_model, init_diagnosis_model])
@pytest.mark.parametrize("provider", ["ollama", "openai"])
def test_model_initializers_forward_provider_and_endpoint(monkeypatch, initializer, provider):
    factory = Mock()
    monkeypatch.setattr("app.agent.investigator.graph.init_chat_model", factory)

    result = initializer(
        "custom-model", model_provider=provider, base_url="http://model-server:8000"
    )

    expected_options = {"model_provider": provider, "base_url": "http://model-server:8000"}
    if initializer is init_diagnosis_model:
        expected_options["temperature"] = 0
        if provider == "ollama":
            expected_options["reasoning"] = False
    factory.assert_called_once_with("custom-model", **expected_options)
    assert result is factory.return_value


@pytest.mark.parametrize("initializer", [init_investigation_model, init_diagnosis_model])
def test_model_initializers_keep_prefixed_names_and_default_endpoint(monkeypatch, initializer):
    factory = Mock()
    monkeypatch.setattr("app.agent.investigator.graph.init_chat_model", factory)

    initializer("ollama:qwen3.5:4b")

    expected_options = {"model_provider": None}
    if initializer is init_diagnosis_model:
        expected_options.update(temperature=0, reasoning=False)
    factory.assert_called_once_with("ollama:qwen3.5:4b", **expected_options)


def initial_state():
    return {
        "incident": INCIDENT,
        "messages": [],
        "counts": {"model": 0, "tool": 0},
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


def make_investigator_model(*, model_responses):
    investigator_model = Mock()
    investigator_model.ainvoke = AsyncMock(side_effect=model_responses)
    investigator_model.bind_tools.return_value = investigator_model
    return investigator_model


def make_diagnosis_model(*, diagnosis_result=None):
    if diagnosis_result is None:
        diagnosis_result = valid_diagnosis()
    diagnosis_model = Mock()
    diagnosis_model.with_structured_output.return_value = diagnosis_model
    diagnosis_model.ainvoke = AsyncMock(
        return_value={
            "raw": AIMessage(content="structured diagnosis"),
            "parsed": diagnosis_result,
        }
    )
    return diagnosis_model


@pytest.mark.asyncio
async def test_investigate_executes_selected_tool_and_returns_structured_diagnosis():
    calls = []

    @tool
    def read_pod(pod: str) -> str:
        """Return the requested pod status."""
        calls.append(pod)
        return '{"phase": "Running"}'

    first_response = AIMessage(
        content="",
        tool_calls=[
            {"name": "read_pod", "args": {"pod": "web-123"}, "id": "call-1", "type": "tool_call"},
            {"name": "read_pod", "args": {"pod": "web-456"}, "id": "call-2", "type": "tool_call"},
        ],
    )
    final_response = AIMessage(content="The pod recovered after restarting.")
    investigator_model = make_investigator_model(model_responses=[first_response, final_response])
    diagnosis_model = make_diagnosis_model()
    graph = AgentInvestigatorGraph[Incident](
        investigator_model=investigator_model,
        diagnosis_model=diagnosis_model,
        tools=[read_pod],
        max_model_calls=3,
    ).build()

    state = await graph.ainvoke(initial_state())

    assert sorted(calls) == ["web-123", "web-456"]
    assert state["counts"] == {"model": 3, "tool": 2}
    assert isinstance(state["diagnosis"], Diagnosis)
    assert state["diagnosis"].probable_cause.startswith("The pod is restarting")  # ?
    assert any(
        isinstance(message, ToolMessage) and "Running" in message.content
        for message in state["messages"]
    )  # ?
    investigator_model.bind_tools.assert_called_once_with([read_pod])
    diagnosis_model.with_structured_output.assert_called_once_with(Diagnosis, include_raw=True)
    investigator_model.ainvoke.assert_awaited()
    diagnosis_model.ainvoke.assert_awaited_once()
    diagnosis_request = diagnosis_model.ainvoke.await_args.args[0]
    assert "Running" in diagnosis_request[1][1]


@pytest.mark.asyncio
async def test_graph_accepts_an_alternate_incident_with_the_agent_diagnosis_schema():
    class Alert(BaseModel):
        summary: str

    alert = Alert(summary="Restart")
    diagnosis = valid_diagnosis()
    investigator_model = make_investigator_model(model_responses=[AIMessage(content="Done")])
    diagnosis_model = make_diagnosis_model(diagnosis_result=diagnosis.model_dump())
    graph = AgentInvestigatorGraph[Alert](
        investigator_model=investigator_model,
        diagnosis_model=diagnosis_model,
        tools=[],
    ).build()

    state = await graph.ainvoke({**initial_state(), "incident": alert})

    assert state["incident"] == alert
    assert state["diagnosis"] == diagnosis
    diagnosis_model.with_structured_output.assert_called_once_with(Diagnosis, include_raw=True)
    diagnosis_request = diagnosis_model.ainvoke.await_args.args[0]
    assert diagnosis_request[0] == ("system", DIAGNOSE_SYSTEM_PROMPT)
    assert json.loads(diagnosis_request[1][1])["incident"] == alert.model_dump(mode="json")


@pytest.mark.parametrize("max_model_calls", [0, 1])
def test_graph_rejects_a_budget_below_two_model_calls(max_model_calls):
    with pytest.raises(ValueError, match="max_model_calls must be at least 2"):
        AgentInvestigatorGraph[Incident](
            investigator_model=Mock(),
            diagnosis_model=Mock(),
            tools=[],
            max_model_calls=max_model_calls,
        )


@pytest.mark.asyncio
async def test_model_call_limit_reserves_a_call_for_diagnosis():
    tool_calls = []

    @tool
    def read_pod(pod: str) -> str:
        """Return the requested pod status."""
        tool_calls.append(pod)
        return "Running"

    response = AIMessage(
        content="",
        tool_calls=[
            {"name": "read_pod", "args": {"pod": "web-123"}, "id": "call-1", "type": "tool_call"}
        ],
    )
    investigator_model = make_investigator_model(model_responses=[response])
    diagnosis_model = make_diagnosis_model()
    graph = AgentInvestigatorGraph[Incident](
        investigator_model=investigator_model,
        diagnosis_model=diagnosis_model,
        tools=[read_pod],
        max_model_calls=2,
    ).build()

    state = await graph.ainvoke(initial_state())

    assert tool_calls == []
    assert state["counts"] == {"model": 2, "tool": 0}
    investigator_model.ainvoke.assert_awaited_once()
    assert isinstance(state["diagnosis"], Diagnosis)
    diagnosis_model.ainvoke.assert_awaited_once()


@pytest.mark.asyncio
async def test_tool_failure_is_captured_by_tool_node_and_graph_continues():
    @tool
    def read_pod(pod: str) -> str:
        """Return the requested pod status."""
        raise RuntimeError("simulated tool failure")

    response = AIMessage(
        content="",
        tool_calls=[
            {"name": "read_pod", "args": {"pod": "web-123"}, "id": "call-1", "type": "tool_call"}
        ],
    )
    final_response = AIMessage(content="The pod status could not be retrieved.")
    investigator_model = make_investigator_model(model_responses=[response, final_response])
    diagnosis_model = make_diagnosis_model()
    graph = AgentInvestigatorGraph[Incident](
        investigator_model=investigator_model,
        diagnosis_model=diagnosis_model,
        tools=[read_pod],
        max_model_calls=3,
    ).build()

    state = await graph.ainvoke(initial_state())

    tool_messages = [message for message in state["messages"] if isinstance(message, ToolMessage)]
    assert len(tool_messages) == 1
    assert "simulated tool failure" in tool_messages[0].content
    assert state["counts"] == {"model": 3, "tool": 1}
    assert isinstance(state["diagnosis"], Diagnosis)


@pytest.mark.asyncio
async def test_invalid_tool_call_response_is_rejected():
    @tool
    def read_pod(pod: str) -> str:
        """Return the requested pod status."""
        return "Running"

    response = AIMessage(
        content="",
        invalid_tool_calls=[
            {"name": "read_pod", "args": "{", "id": "call-1", "error": "invalid JSON"}
        ],
    )
    investigator_model = make_investigator_model(model_responses=[response])
    diagnosis_model = make_diagnosis_model()
    graph = AgentInvestigatorGraph[Incident](
        investigator_model=investigator_model, diagnosis_model=diagnosis_model, tools=[read_pod]
    ).build()

    with pytest.raises(InvalidAgentOutput):
        await graph.ainvoke(initial_state())


@pytest.mark.asyncio
async def test_diagnose_rejects_unparseable_structured_output():
    @tool
    def read_pod(pod: str) -> str:
        """Return the requested pod status."""
        return "Running"

    investigator_model = make_investigator_model(
        model_responses=[AIMessage(content="No tool required")]
    )
    diagnosis_model = make_diagnosis_model()
    diagnosis_model.ainvoke = AsyncMock(
        return_value={
            "raw": AIMessage(content="not JSON"),
            "parsed": None,
            "parsing_error": ValueError("bad output"),
        }
    )
    graph = AgentInvestigatorGraph[Incident](
        investigator_model=investigator_model, diagnosis_model=diagnosis_model, tools=[read_pod]
    ).build()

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
async def test_empty_evidence_still_produces_a_diagnosis_without_real_llm():
    investigator_model = make_investigator_model(
        model_responses=[AIMessage(content="No tool is needed.")]
    )
    diagnosis_model = make_diagnosis_model()
    graph = AgentInvestigatorGraph[Incident](
        investigator_model=investigator_model, diagnosis_model=diagnosis_model, tools=[]
    ).build()

    state = await graph.ainvoke(initial_state())

    assert state["messages"][-1].content == "No tool is needed."
    assert isinstance(state["diagnosis"], Diagnosis)
    assert investigator_model.ainvoke.await_count == 1
    diagnosis_model.ainvoke.assert_awaited_once()
    diagnosis_request = diagnosis_model.ainvoke.await_args.args[0]
    assert '"investigation_history"' in diagnosis_request[1][1]


@pytest.mark.asyncio
async def test_repeated_tool_transitions_stop_at_model_call_limit():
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
                {
                    "name": "read_pod",
                    "args": {"pod": "web-123"},
                    "id": "call-1",
                    "type": "tool_call",
                }
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "read_pod",
                    "args": {"pod": "web-123"},
                    "id": "call-2",
                    "type": "tool_call",
                }
            ],
        ),
    ]
    investigator_model = make_investigator_model(model_responses=responses)
    diagnosis_model = make_diagnosis_model()
    graph = AgentInvestigatorGraph[Incident](
        investigator_model=investigator_model,
        diagnosis_model=diagnosis_model,
        tools=[read_pod],
        max_model_calls=3,
    ).build()

    state = await graph.ainvoke(initial_state())

    assert calls == ["web-123"]
    assert [m.tool_call_id for m in state["messages"] if isinstance(m, ToolMessage)] == ["call-1"]
    assert state["counts"] == {"model": 3, "tool": 1}
    assert isinstance(state["diagnosis"], Diagnosis)
    assert investigator_model.ainvoke.await_count == 2
    diagnosis_model.ainvoke.assert_awaited_once()
