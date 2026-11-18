from dataclasses import dataclass

from app.agent.investigator.graph import (
    AgentInvestigatorGraph,
    get_tools,
    init_diagnosis_model,
    init_investigation_model,
)
from app.config import Settings
from app.models.incident import Incident
from app.services.investigation import GraphInvestigation, IInvestigationService


@dataclass
class AppContainer:
    investigator: IInvestigationService


async def bootstrap(settings: Settings) -> AppContainer:
    model_options = settings.investigator.model.model_dump()
    graph = AgentInvestigatorGraph[Incident](
        investigator_model=init_investigation_model(**model_options),
        diagnosis_model=init_diagnosis_model(**model_options),
        tools=await get_tools(settings.investigator.mcp_server_url),
        max_model_calls=settings.investigator.limits.max_model_calls,
    ).build()

    investigator = GraphInvestigation(
        graph=graph,
        limits=settings.investigator.limits,
    )

    return AppContainer(
        investigator=investigator,
    )
