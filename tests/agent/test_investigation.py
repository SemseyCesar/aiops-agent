import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from app.agent.investigator.graph import InvestigationLimits
from app.agent.investigator.llm import LangChainInvestigationModel
from app.agent.investigator.models import (
    AgentInvestigatorState,
    Counts,
    Decision,
    Diagnosis,
    InvestigationOutcome,
    ToolRequest,
)
from app.agent.investigator.runner import Investigator
from app.models.incident import Incident
from mock.mcp_client import MockMCPClient

pytestmark = pytest.mark.asyncio
INCIDENT = Incident(namespace="aiops-lab", pod="web-123", summary="Restart alert")


def request(namespace="aiops-lab", name="get_pod"):
    return Decision(tool=ToolRequest(name=name, namespace=namespace, name_argument="web-123"))


def conclusion(ids=None):
    return Decision(
        diagnosis=Diagnosis(
            probable_cause="Application crash suspected",
            confidence="low",
            evidence_ids=["e1"] if ids is None else ids,
            uncertainty=["Logs needed to confirm the hypothesis"],
        )
    )


def model(*decisions):
    return Mock(decide=AsyncMock(side_effect=decisions))


async def test_graph_collects_evidence_and_returns_structured_diagnosis():
    tools = MockMCPClient({"get_pod": {"phase": "Running", "token": "secret-value"}})
    result = await Investigator(model(request(), conclusion()), tools, {"aiops-lab"}).investigate(
        INCIDENT
    )
    assert result.outcome.status == "completed"
    assert result.tool_calls == 1 and result.model_calls == 2
    assert result.diagnosis.evidence_ids == ["e1"]
    # assert result.evidence[0].source == "mock"
    assert "secret-value" not in result.model_dump_json()
    assert result.evidence[0].data["phase"] == "Running"
    assert tools.calls[0].name_argument == "web-123"
    assert "mocked" in result.diagnosis.uncertainty[-1]


async def test_disallowed_incident_never_calls_model():
    llm = model()
    with pytest.raises(ValueError, match="namespace"):
        await Investigator(llm, MockMCPClient({}), set()).investigate(INCIDENT)
    llm.decide.assert_not_called()


async def test_cross_namespace_tool_is_rejected_before_invocation():
    tools = MockMCPClient({})
    result = await Investigator(model(request("default")), tools, {"aiops-lab"}).investigate(
        INCIDENT
    )
    assert result.outcome.status == "failed"
    assert not tools.calls


async def test_repeated_call_stops_loop():
    result = await Investigator(
        model(request(), request()), MockMCPClient({"get_pod": {}}), {"aiops-lab"}
    ).investigate(INCIDENT)
    assert result.outcome.status == "limited" and result.tool_calls == 1


async def test_tool_budget_is_enforced():
    result = await Investigator(
        model(request(), request(name="get_pod_logs")),
        MockMCPClient({"get_pod": {}}),
        {"aiops-lab"},
        InvestigationLimits(max_tool_calls=1),
    ).investigate(INCIDENT)
    assert result.outcome.status == "limited" and result.tool_calls == 1


async def test_model_budget_is_enforced():
    llm = model(request())
    result = await Investigator(
        llm, MockMCPClient({"get_pod": {}}), {"aiops-lab"}, InvestigationLimits(max_model_calls=1)
    ).investigate(INCIDENT)
    assert result.outcome.status == "limited" and llm.decide.await_count == 1


@pytest.mark.parametrize("ids", [[], ["nonexistent"]])
async def test_unsupported_diagnosis_becomes_uncertain(ids):
    result = await Investigator(
        model(conclusion(ids)), MockMCPClient({}), {"aiops-lab"}
    ).investigate(INCIDENT)
    assert result.outcome.status == "failed"
    assert result.diagnosis.confidence == "low"


async def test_tool_error_is_evidence_and_cannot_support_diagnosis():
    result = await Investigator(
        model(request(), conclusion()), MockMCPClient({}), {"aiops-lab"}
    ).investigate(INCIDENT)
    assert result.evidence[0].error == "Tool invocation failed"
    assert result.outcome.status == "failed"


@pytest.mark.parametrize("total,operation", [(0.01, 1), (1, 0.01)])
async def test_model_timeout_returns_partial_result(total, operation):
    async def slow(*args):
        await asyncio.sleep(10)

    result = await Investigator(
        Mock(decide=slow),
        MockMCPClient({}),
        {"aiops-lab"},
        InvestigationLimits(timeout_seconds=total, operation_timeout_seconds=operation),
    ).investigate(INCIDENT)
    assert result.outcome.status == "timed_out"
    assert result.diagnosis.confidence == "low"


async def test_tool_timeout_is_recorded():
    async def slow(*args):
        await asyncio.sleep(10)

    result = await Investigator(
        model(request(), conclusion()),
        Mock(call_tool=slow),
        {"aiops-lab"},
        InvestigationLimits(operation_timeout_seconds=0.01),
    ).investigate(INCIDENT)
    assert result.evidence[0].error == "Tool invocation timed out"


async def test_oversized_evidence_is_not_sent_to_model():
    llm = model(request(), conclusion())
    result = await Investigator(
        llm,
        MockMCPClient({"get_pod": {"logs": "x" * 200}}),
        {"aiops-lab"},
        InvestigationLimits(max_evidence_bytes=100),
    ).investigate(INCIDENT)
    assert result.evidence[0].data is None
    assert "size limit" in result.evidence[0].error


async def test_invalid_model_output_fails_without_exposing_exception():
    result = await Investigator(
        model({"secret": "sensitive"}), MockMCPClient({}), {"aiops-lab"}
    ).investigate(INCIDENT)
    assert result.outcome.status == "failed"
    assert "sensitive" not in result.model_dump_json()


async def test_langchain_adapter_uses_schema_and_evidence():
    structured = Mock(ainvoke=AsyncMock(return_value=conclusion()))
    chat = Mock()
    chat.with_structured_output.return_value = structured
    adapter = LangChainInvestigationModel(chat)
    decision = await adapter.decide(INCIDENT, [])
    chat.with_structured_output.assert_called_once_with(Decision)
    assert decision.diagnosis.confidence == "low"
    messages = structured.ainvoke.call_args.args[0]
    assert messages[0][0] == "system"
    assert '"namespace": "aiops-lab"' in messages[1][1]


@pytest.mark.parametrize(
    "tool_name", ["list_pods", "get_pod", "get_pod_logs", "get_pod_events", "get_deployment"]
)
async def test_supported_tool_names_use_mock_invoker(tool_name):
    tools = MockMCPClient({tool_name: {"items": []}})
    result = await Investigator(
        model(request(name=tool_name), conclusion()), tools, {"aiops-lab"}
    ).investigate(INCIDENT)
    assert result.outcome.status == "completed"
    assert tools.calls[0].name == tool_name


async def test_model_failure_preserves_collected_evidence():
    result = await Investigator(
        model(request(), RuntimeError("private-provider-error")),
        MockMCPClient({"get_pod": {"phase": "Running"}}),
        {"aiops-lab"},
    ).investigate(INCIDENT)
    assert result.outcome.status == "failed"
    assert len(result.evidence) == 1
    assert "private-provider-error" not in result.model_dump_json()


async def test_standalone_graph_and_converter():
    from app.agent.investigator.graph import build_investigation_graph
    from app.agent.investigator.runner import state_to_result

    graph = build_investigation_graph(
        model(request(), conclusion()),
        MockMCPClient({"get_pod": {"phase": "Running"}}),
        {"aiops-lab"},
        InvestigationLimits(),
    )
    initial = AgentInvestigatorState(incident=INCIDENT)
    state = AgentInvestigatorState.model_validate(await graph.ainvoke(initial))
    result = state_to_result(state)
    assert result.outcome.status == state.outcome.status == "completed"
    assert state.diagnosis.evidence_ids == ["e1"]
    assert state.counts == Counts(tool=1, model=2)
    assert len(state.seen) == 1
    assert initial.counts == Counts()
    assert initial.evidence == []
    assert initial.seen == set()
    assert len(state.diagnosis.uncertainty) == 1
    assert state_to_result(state) == result
    result.evidence.clear()
    assert len(state.evidence) == 1


async def test_converter_maps_outcome_and_initial_state_is_independent():
    from app.agent.investigator.runner import state_to_result

    state = AgentInvestigatorState(incident=INCIDENT)
    state.outcome = InvestigationOutcome(status="limited", message="Budget exhausted")
    state.seen.add("example")
    result = state_to_result(state)
    assert result.outcome.status == "limited"
    assert result.outcome.message == "Budget exhausted"
    assert result.diagnosis.confidence == "low"
    assert state.diagnosis is None
    assert AgentInvestigatorState(incident=INCIDENT).seen == set()


async def test_overall_timeout_preserves_evidence_and_inflight_attempt_count():
    async def decide(incident, evidence):
        if evidence:
            await asyncio.sleep(10)
        return request()

    result = await Investigator(
        Mock(decide=decide),
        MockMCPClient({"get_pod": {"phase": "Running"}}),
        {"aiops-lab"},
        InvestigationLimits(timeout_seconds=0.05),
    ).investigate(INCIDENT)
    assert result.outcome.status == "timed_out"
    assert len(result.evidence) == 1
    assert result.tool_calls == 1
    assert result.model_calls == 2


async def test_one_graph_can_run_concurrent_investigations_without_shared_state():
    async def decide(incident, evidence):
        await asyncio.sleep(0)
        return conclusion() if evidence else request()

    investigator = Investigator(Mock(decide=decide), MockMCPClient({"get_pod": {}}), {"aiops-lab"})
    first, second = await asyncio.gather(
        investigator.investigate(INCIDENT), investigator.investigate(INCIDENT)
    )
    assert first.outcome.status == second.outcome.status == "completed"
    assert first.model_calls == second.model_calls == 2
    first.evidence.clear()
    assert len(second.evidence) == 1


async def test_state_constructor_defaults_are_independent_and_validated():
    from pydantic import ValidationError

    first = AgentInvestigatorState(incident=INCIDENT)
    second = AgentInvestigatorState(incident=INCIDENT)
    assert first.counts == Counts(tool=0, model=0)
    assert first.decision is first.diagnosis is None
    assert first.done is False
    assert first.outcome.status == "completed"
    first.counts.tool = 1
    first.outcome.message = "changed"
    first.seen.add("request")
    first.evidence.append(Mock())
    assert second.counts.tool == 0
    assert second.outcome.message is None
    assert second.seen == set()
    assert second.evidence == []
    with pytest.raises(ValidationError):
        AgentInvestigatorState(incident=INCIDENT, counts={"tool": -1})
