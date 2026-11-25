"""HTTP boundary for bounded incident investigations."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from app.api.dependencies import get_investigator
from app.api.exceptions import IncidentNamespaceNotAllowed
from app.models.incident import Incident
from app.models.investigation import InvestigationResult
from app.services.investigation import IInvestigationService, InvestigationTimedOut

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.post(
    "",
    response_model=InvestigationResult,
)
async def investigate_incident(
    incident: Incident,
    request: Request,
    investigator: Annotated[IInvestigationService, Depends(get_investigator)],
    debug_trace: Annotated[
        bool, Header(alias="X-Debug-Trace", description="Include the investigation tool trace")
    ] = False,
) -> InvestigationResult:
    """Wait for an investigation and return its diagnosis and supporting evidence."""
    if incident.has_disallowed_namespaces(request.app.state.allowed_namespaces):
        raise IncidentNamespaceNotAllowed()
    try:
        return await investigator.investigate(incident, debug_trace=debug_trace)
    except InvestigationTimedOut as error:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT) from error
