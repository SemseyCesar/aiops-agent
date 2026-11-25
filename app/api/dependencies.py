"""Shared FastAPI dependencies backed by application state."""

from fastapi import Request

from app.services.investigation import IInvestigationService


def get_investigator(request: Request) -> IInvestigationService:
    return request.app.state.investigator
