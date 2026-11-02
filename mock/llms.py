"""Run a deterministic offline demonstration: python -m mock.demo."""

from app.agent.investigator.llm import create_model
from app.agent.investigator.models import (
    Decision,
    Diagnosis,
    ToolRequest,
)

# MODEL_NAME = "ollama:qwen3.5:4b"
MODEL_NAME = "google_genai:gemini-3.5-flash-lite"

class MockModel:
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
