"""Run local qwen3.5:4b inference with mocked Kubernetes tools.

Run with: uv run python -m mock.ollama_demo
"""

import asyncio

from app.agent.investigator.llm import create_model
from app.agent.investigator.models import (
    Incident,
    InvestigationLimits,
)
from app.agent.investigator.runner import Investigator
from .mcp_client import mock_tools
from .llms import MockModel, MODEL_NAME


async def main():
    tools = mock_tools
    model = create_model(MODEL_NAME) if MODEL_NAME else MockModel()
    limits =  InvestigationLimits(timeout_seconds=300, operation_timeout_seconds=120)
    incident = Incident(namespace="aiops-lab", pod="web-123", summary="Repeated container restarts")
    result = await Investigator(model, tools, {"aiops-lab"}, limits).investigate(incident)
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(main())

