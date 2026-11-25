"""Shared HTTP errors for API routes."""

from fastapi import HTTPException, status


class IncidentNamespaceNotAllowed(HTTPException):
    def __init__(self) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Incident namespace is not allowed",
        )
