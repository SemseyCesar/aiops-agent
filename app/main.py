"""Application assembly and dependency injection boundary."""

from fastapi import FastAPI

from app.agent.investigator.llm import create_model
from app.agent.investigator.runner import Investigator
from app.api.health import router as health_router
from app.api.incidents import router as incidents_router
from app.config import Settings
from app.core.logging import configure_logging
from mock.llms import MockModel
from mock.mcp_client import MockMCPClient, mock_tools


def create_app(settings: Settings, *, investigator: Investigator) -> FastAPI:
    """Assemble the HTTP application with explicitly supplied dependencies."""
    configure_logging(settings.log_level)
    application = FastAPI(title=settings.app_name, version="0.1.0")
    application.state.settings = settings
    application.state.investigator = investigator
    application.include_router(health_router)
    application.include_router(incidents_router)
    return application


def main() -> FastAPI:
    """Load configuration and construct dependencies for the Uvicorn factory."""
    settings = Settings()
    investigator = Investigator(
        model=create_model(settings.model_name) if settings.model_name else MockModel(),
        tools=MockMCPClient(mock_tools.responses),
        allowed_namespaces=settings.allowed_namespaces,
    )
    return create_app(settings, investigator=investigator)
