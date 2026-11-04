"""Application assembly and dependency injection boundary."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.agent.investigator.graph import build_investigation_graph
from app.agent.investigator.runner import Investigator
from app.api.health import router as health_router
from app.api.incidents import router as incidents_router
from app.config import Settings
from app.core.logging import configure_logging


def create_app(settings: Settings) -> FastAPI:
    """Assemble the HTTP application with explicitly supplied dependencies."""
    configure_logging(settings.log_level)
    application = FastAPI(
        title=settings.app_name, version="0.1.0", lifespan=create_lifespan(settings)
    )
    application.state.settings = settings
    application.include_router(health_router)
    application.include_router(incidents_router)
    return application


def create_lifespan(settings: Settings):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        limits = settings.investigation_limits.model_copy(deep=True)
        graph = await build_investigation_graph(
            model_name=settings.model_name,
            mcp_server_url=settings.mcp_server_url,
            max_model_calls=limits.max_model_calls,
        )
        app.state.investigator = Investigator(
            graph=graph,
            allowed_namespaces=settings.allowed_namespaces,
            limits=limits,
        )
        yield

    return lifespan


def main() -> FastAPI:
    """Load configuration and construct dependencies for the Uvicorn factory."""
    settings = Settings()
    return create_app(settings)
