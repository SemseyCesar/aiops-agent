"""HTTP boundary for bounded incident investigations."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from app.agent.investigator.errors import InvestigationTimedOut
from app.agent.investigator.models import InvestigationResult
from app.agent.investigator.runner import Investigator
from app.models.incident import Incident, NamespacedResourceRef

router = APIRouter(prefix="/incidents", tags=["incidents"])


def get_investigator(request: Request) -> Investigator:
    return request.app.state.investigator


@router.post(
    "",
    response_model=InvestigationResult,
)
async def investigate_incident(
    incident: Incident,
    request: Request,
    investigator: Annotated[Investigator, Depends(get_investigator)],
    debug_trace: Annotated[
        bool, Header(alias="X-Debug-Trace", description="Include the investigation tool trace")
    ] = False,
) -> InvestigationResult:
    """Wait for an investigation and return its diagnosis, evidence, and outcome."""
    if any(
        isinstance(resource, NamespacedResourceRef)
        and resource.namespace not in request.app.state.allowed_namespaces
        for resource in incident.affected_resources
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Incident namespace is not allowed",
        )
    try:
        return await investigator.investigate(incident, debug_trace=debug_trace)
    except InvestigationTimedOut as error:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT) from error
