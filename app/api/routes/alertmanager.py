"""HTTP boundary for Alertmanager webhook notifications."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.adapters.alertmanager.adapter import notification_to_incident
from app.adapters.alertmanager.models import AlertmanagerNotification
from app.api.dependencies import get_investigator
from app.api.exceptions import IncidentNamespaceNotAllowed
from app.models.investigation import InvestigationResult
from app.services.investigation import IInvestigationService, InvestigationTimedOut

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


NO_INVESTIGATION_STARTED_RESPONSE = JSONResponse(
    status_code=status.HTTP_200_OK,
    content={
        "message": (
            "No investigation started: no firing alerts or identifiable affected resources."
        )
    },
)


@router.post(
    "/alertmanager",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=InvestigationResult,
    responses={200: {"description": "Notification received; no investigation was needed"}},
)
async def receive_alertmanager(
    notification: AlertmanagerNotification,
    request: Request,
    investigator: Annotated[IInvestigationService, Depends(get_investigator)],
) -> InvestigationResult | JSONResponse:
    if notification.truncated_alerts:
        logger.warning("Alertmanager notification is truncated; only supplied alerts are processed")
    incident = notification_to_incident(notification)
    if incident is None:
        return NO_INVESTIGATION_STARTED_RESPONSE
    if incident.has_disallowed_namespaces(request.app.state.allowed_namespaces):
        raise IncidentNamespaceNotAllowed()
    try:
        return await investigator.investigate(incident)
    except InvestigationTimedOut as error:
        raise HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT) from error
