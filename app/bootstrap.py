from dataclasses import dataclass

from app.agent.investigator.graph import build_investigation_graph
from app.agent.investigator.runner import Investigator
from app.config import Settings

@dataclass
class AppContainer:
    investigator: Investigator


async def bootstrap(settings: Settings) -> AppContainer:
    limits = settings.investigator.limits.model_copy(deep=True)
    graph = await build_investigation_graph(
        model_name=settings.investigator.model_name,
        mcp_server_url=settings.investigator.mcp_server_url,
        max_model_calls=limits.max_model_calls,
    )

    investigator = Investigator(
        graph=graph,
        allowed_namespaces=settings.investigator.allowed_namespaces,
        limits=limits,
    )

    return AppContainer(
        investigator=investigator,
    )