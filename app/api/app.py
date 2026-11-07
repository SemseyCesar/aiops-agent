"""HTTP endpoint adapters."""
from fastapi import FastAPI, Request

from app.agent.investigator.runner import Investigator

from .health import router as health_router
from .incidents import router as incidents_router


def create_api(investigator: Investigator) -> FastAPI:
    app = FastAPI()
    app.state.investigator = investigator

    app.include_router(health_router)
    app.include_router(incidents_router)

    return app


def get_graph(request: Request):
    return request.app.state.container.graph