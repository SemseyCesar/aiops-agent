from dataclasses import dataclass

from app.agent.investigator.runner import Investigator
from app.agent.investigator.graph import build_investigation_graph, get_tools, init_diagnosis_model, init_investigation_model
from app.config import Settings


@dataclass
class AppContainer:
    investigator: Investigator


async def bootstrap(settings: Settings) -> AppContainer:
    graph = build_investigation_graph(
        investigator_model=init_investigation_model(settings.investigator.model_name),
        diagnosis_model=init_diagnosis_model(settings.investigator.model_name),
        tools= await get_tools(settings.investigator.mcp_server_url),
        max_model_calls=settings.investigator.limits.max_model_calls
    )

    investigator = Investigator(
        graph=graph,
        allowed_namespaces=settings.investigator.allowed_namespaces,
        limits=settings.investigator.limits,
    )

    return AppContainer(
        investigator=investigator,
    )
