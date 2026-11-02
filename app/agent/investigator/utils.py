from typing import Literal

from .models import InvestigationOutcome


def stop(status: Literal["limited", "timed_out", "failed"], message: str) -> dict:
    return {"done": True, "outcome": InvestigationOutcome(status=status, message=message)}
