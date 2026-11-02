"""Run a deterministic offline demonstration: python -m mock.demo."""

import argparse
import asyncio

from app.agent.investigator.models import Decision, Diagnosis, Incident, ToolRequest
from app.agent.investigator.runner import Investigator
from app.agent.llm import create_model
from mock.mock_client import MockMCPClient


class DemoModel:
    """Scripted demonstration model; performs no LLM inference."""

    async def decide(self, incident, evidence):
        if not evidence:
            return Decision(
                tool=ToolRequest(
                    name="get_pod", namespace=incident.namespace, name_argument=incident.pod
                )
            )
        return Decision(
            diagnosis=Diagnosis(
                probable_cause="Container repeatedly exits; application failure is a hypothesis",
                confidence="low",
                evidence_ids=["e1"],
                uncertainty=["Logs and termination details are needed to establish the cause"],
                recommendations=["Inspect container logs and recent configuration changes"],
            )
        )


async def main(model_name: str | None = None):
    tools = MockMCPClient(
        {
            "get_pod": {
                "phase": "Running",
                "containers": [
                    {
                        "name": "web",
                        "ready": False,
                        "restart_count": 7,
                        "waiting_reason": "CrashLoopBackOff",
                    }
                ],
            }
        }
    )
    model = create_model(model_name) if model_name else DemoModel()
    result = await Investigator(model, tools, {"aiops-lab"}).investigate(
        Incident(namespace="aiops-lab", pod="web-123", summary="Repeated container restarts")
    )
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Optional provider:model identifier for a real LLM")
    asyncio.run(main(parser.parse_args().model))
