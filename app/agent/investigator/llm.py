"""Injectable model boundary and LangChain structured-output integration."""

import json
from typing import Protocol

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from app.models.incident import Incident

from .models import Decision, Evidence
from .prompts import SYSTEM_PROMPT


class InvestigationModel(Protocol):
    async def decide(self, incident: Incident, evidence: list[Evidence]) -> Decision: ...


class LangChainInvestigationModel:
    """Accept any installed LangChain chat provider supporting structured output."""

    def __init__(self, model: BaseChatModel):
        self.structured = model.with_structured_output(Decision)

    async def decide(self, incident: Incident, evidence: list[Evidence]) -> Decision:
        payload = {
            "incident": incident.model_dump(mode="json"),
            "evidence": [item.model_dump(mode="json") for item in evidence],
        }
        response = await self.structured.ainvoke(
            [("system", SYSTEM_PROMPT), ("human", json.dumps(payload))]
        )
        return Decision.model_validate(response)


def create_model(model_name: str) -> LangChainInvestigationModel:
    """Use provider:model syntax; install that provider's LangChain package separately.

    Provider credentials come from its standard environment variables. Retries are
    disabled so calls remain bounded by the investigator's operation timeout.
    """
    return LangChainInvestigationModel(init_chat_model(model_name, max_retries=0))
