from collections.abc import Set

from fastapi import FastAPI

from app.services.investigation import IInvestigationService

from .routes.alertmanager import router as alertmanager_router
from .routes.health import router as health_router
from .routes.incidents import router as incidents_router


def create_api(
    investigator: IInvestigationService, *, allowed_namespaces: Set[str] = frozenset()
) -> FastAPI:
    app = FastAPI()
    app.state.investigator = investigator
    app.state.allowed_namespaces = frozenset(allowed_namespaces)

    app.include_router(health_router)
    app.include_router(incidents_router)
    app.include_router(alertmanager_router)

    return app
